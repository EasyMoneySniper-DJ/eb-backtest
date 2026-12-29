# -*- coding: utf-8 -*-
"""ebbt 命令行：run / validate / compare / show / chart / strategies / interfaces / build-native。"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

from ebbt import credentials as cred_mod
from ebbt.providers.composite import CompositeProvider
from ebbt.providers.local_json import LocalJSONProvider
from ebbt.providers.private import LocalPrivateProvider
from ebbt.providers.remote import RemoteCommonProvider, RemoteError
from ebbt.report import compare_runs, comparison_markdown
from ebbt.runner import RunConfig, run_backtest
from ebbt.strategies import get_strategy, list_strategies
from ebbt.version import __version__


def _coerce(text: str) -> Any:
    s = text.strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return text


def parse_kv_params(items: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for raw in items or []:
        if "=" not in raw:
            raise SystemExit(f"--param 需为 KEY=VALUE：{raw!r}")
        k, v = raw.split("=", 1)
        k = k.strip()
        if not k:
            raise SystemExit(f"--param KEY 不能为空：{raw!r}")
        out[k] = _coerce(v)
    return out


def _add_filter_args(ap: argparse.ArgumentParser, *, required_data_dir: bool = False) -> None:
    ap.add_argument("--data-dir", required=required_data_dir, default="",
                    help="本地完整场次 JSON 目录（离线模式；含 sessions/*.json）")
    ap.add_argument("--private-data", default="",
                    help="远端公共数据模式：本地私有数据目录（base24/load24/actual_load24 JSON）")
    ap.add_argument("--server", default="", help="远端服务器 URL（默认读取 ebbt login 凭据）")
    ap.add_argument("--token", default="", help="API Token（默认读取 ebbt login 凭据/环境变量 EBT_TOKEN）")
    ap.add_argument("--ca-bundle", default="", help="HTTPS 自签 CA 证书路径（可选）")
    ap.add_argument("--start-target", default="", help="标的日起 YYYY-MM-DD")
    ap.add_argument("--end-target", default="", help="标的日止 YYYY-MM-DD")
    ap.add_argument("--start-org", default="", help="组织日起 YYYY-MM-DD")
    ap.add_argument("--end-org", default="", help="组织日止 YYYY-MM-DD")


def _build_provider(args: argparse.Namespace, *, need_private: bool = False):
    remote_mode = bool(args.private_data or args.server or args.token or
                       (not args.data_dir and cred_mod.load_credentials().get("token")))
    if remote_mode:
        creds = cred_mod.load_credentials()
        server = (args.server or creds.get("server_url") or "").strip()
        token = (args.token or creds.get("token") or "").strip()
        ca = (args.ca_bundle if args.ca_bundle else creds.get("ca_bundle") or "").strip()
        if not server or not token:
            raise SystemExit("远端模式需要先登录：ebbt login --server <URL> --token <API_TOKEN>，"
                             "或传 --server/--token")
        common = RemoteCommonProvider(server, token, ca_bundle=ca)
        if not args.private_data:
            if need_private:
                raise SystemExit("远端模式需要 --private-data 指定本公司私有数据目录（base24/load24）")
            return common
        return CompositeProvider(common, LocalPrivateProvider(args.private_data))
    if not args.data_dir:
        raise SystemExit("需要 --data-dir（本地完整场次）或 --private-data（远端公共+本地私有）")
    return LocalJSONProvider(args.data_dir)


def load_strategy_modules(paths: list[str] | None) -> None:
    """导入自定义策略插件文件（模块内应调用 register_event_strategy / register_strategy）。"""
    for raw in paths or []:
        path = Path(raw).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"策略模块不存在：{path}")
        spec = importlib.util.spec_from_file_location(f"ebbt_plugin_{path.stem}_{abs(hash(str(path)))}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"无法加载策略模块：{path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ebbt", description=f"ebbt {__version__} 能量块事件回测库")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    ap_run = sub.add_parser("run", help="运行回测")
    _add_filter_args(ap_run)
    ap_run.add_argument("--strategy", default="v1")
    ap_run.add_argument("--strategy-module", action="append", default=[],
                        help="导入自定义策略的 Python 文件路径（可重复；文件内调用 register_*_strategy）")
    ap_run.add_argument("--out-dir", default="")
    ap_run.add_argument("--param", action="append", default=[], help="策略参数 KEY=VALUE")
    ap_run.add_argument("--quiet", action="store_true")

    ap_val = sub.add_parser("validate", help="仅校验数据集就绪度/前视")
    _add_filter_args(ap_val)

    ap_cmp = sub.add_parser("compare", help="对比两个回测产物目录")
    ap_cmp.add_argument("--a", required=True)
    ap_cmp.add_argument("--b", required=True)
    ap_cmp.add_argument("--out", default="")
    ap_cmp.add_argument("--json", action="store_true")

    ap_login = sub.add_parser("login", help="保存服务器地址与 API Token（只读公共数据）")
    ap_login.add_argument("--server", required=True, help="如 https://1.15.103.145/console")
    ap_login.add_argument("--token", required=True, help="服务器发放的只读 API Token")
    ap_login.add_argument("--ca-bundle", default="", help="HTTPS 自签 CA 证书路径（可选）")
    sub.add_parser("logout", help="清除本地保存的登录凭据")
    sub.add_parser("whoami", help="查看当前登录公司/Token 信息")
    sub.add_parser("strategies", help="列出已注册策略")
    sub.add_parser("interfaces", help="输出机器可读的接口清单（CLI/API/schema/产物/退出码，JSON）")
    ap_show = sub.add_parser("show", help="终端展示回测日稳定性与累计收益曲线")
    ap_show.add_argument("--dir", required=True, help="回测输出目录")
    ap_show.add_argument("--width", type=int, default=78, help="曲线宽度（字符列）")
    ap_show.add_argument("--height", type=int, default=15, help="曲线高度（字符行）")
    ap_show.add_argument("--recent", type=int, default=8, help="最近 N 个标的日明细")

    ap_chart = sub.add_parser("chart", help="生成单标的日逐时点价格趋势+买卖点 HTML")
    _add_filter_args(ap_chart)
    ap_chart.add_argument("--dir", required=True, help="回测输出目录")
    ap_chart.add_argument("--target-date", required=True, help="标的日 YYYY-MM-DD")
    ap_chart.add_argument("--out", default="", help="输出 HTML 路径（默认 <run>/chart_<target>.html）")
    ap_nat = sub.add_parser("build-native", help="编译 C++ 原生内核（可选）")
    ap_nat.add_argument("--force", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "login":
        try:
            provider = RemoteCommonProvider(args.server, args.token, ca_bundle=args.ca_bundle)
            me = provider.me()
        except Exception as exc:  # noqa: BLE001
            print(f"登录失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        path = cred_mod.save_credentials(args.server, args.token, args.ca_bundle)
        print(f"✓ 登录成功：company={me.get('company')} scopes={me.get('scopes')}")
        print(f"  凭据已保存：{path}")
        return 0
    if args.cmd == "logout":
        removed = cred_mod.clear_credentials()
        print("✓ 已清除本地凭据" if removed else "当前没有已保存凭据")
        return 0
    if args.cmd == "whoami":
        try:
            provider = RemoteCommonProvider()
            me = provider.me()
            print(json.dumps(me, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"未登录或校验失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    if args.cmd == "strategies":
        for sid in list_strategies():
            ad = get_strategy(sid)
            print(f"{sid}: {ad.display_name} @ {ad.version} (params={sorted(ad.allowed_params)})")
        return 0
    if args.cmd == "interfaces":
        from ebbt.interfaces import interface_manifest
        print(json.dumps(interface_manifest(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "build-native":
        from ebbt import native
        ok, msg = native.build_native(force=args.force)
        print(("OK " if ok else "FAIL ") + msg)
        return 0 if ok else 1
    if args.cmd == "validate":
        try:
            provider = _build_provider(args, need_private=False)
            keys = provider.list_sessions(args.start_target or None, args.end_target or None,
                                          args.start_org or None, args.end_org or None)
            vals = [provider.validate_session(k) for k in keys]
            from collections import Counter
            from ebbt.version import SCHEMA_VERSION
            out = {
                "framework": "ebbt", "framework_version": __version__,
                "schema_version": SCHEMA_VERSION,
                "data_dir": str(getattr(provider, "root", "") or "remote"),
                "universe_total": len(keys),
                "usable": sum(1 for v in vals if v.status == "usable"),
                "skipped": sum(1 for v in vals if v.status != "usable"),
                "skip_reason_counts": dict(Counter(v.skip_reason for v in vals if v.status != "usable")),
                "lookahead_violations": [
                    {"org_date": v.key.org_date, "target_date": v.key.target_date,
                     "violations": [v.extra.get("lookahead", "")]}
                    for v in vals if v.skip_reason.startswith("信号存在前视")
                ],
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"校验失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    if args.cmd == "compare":
        try:
            comp = compare_runs(args.a, args.b, args.out or None)
            print(json.dumps(comp, ensure_ascii=False, indent=2) if args.json else comparison_markdown(comp))
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"对比失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    if args.cmd == "show":
        from ebbt.terminal import render_report
        try:
            print(render_report(args.dir, cols=args.width, rows_h=args.height, recent=args.recent))
        except Exception as exc:  # noqa: BLE001
            print(f"读取失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.cmd == "chart":
        from ebbt.visualize import make_chart
        try:
            provider = None
            if args.data_dir or args.private_data or args.server or args.token:
                provider = _build_provider(args, need_private=bool(args.private_data or args.server or args.token))
            out = make_chart(args.dir, args.target_date, out_html=args.out or None,
                             provider=provider, data_dir=args.data_dir or None)
            print(str(out))
        except Exception as exc:  # noqa: BLE001
            print(f"生成图表失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.cmd == "run":
        try:
            load_strategy_modules(args.strategy_module)
            provider = _build_provider(args, need_private=True if (args.private_data or args.token or args.server) else False)
            summary = run_backtest(RunConfig(
                data_dir=args.data_dir, strategy=args.strategy,
                start_target=args.start_target or None, end_target=args.end_target or None,
                start_org=args.start_org or None, end_org=args.end_org or None,
                out_dir=args.out_dir or None, params=parse_kv_params(args.param),
                provider=provider,
            ), verbose=not args.quiet)
        except Exception as exc:  # noqa: BLE001
            print(f"回测失败：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        pub = {k: v for k, v in summary.items()
               if k not in ("rule_summary", "monthly", "rules_monthly", "directions_monthly",
                            "overall", "validation")}
        print(json.dumps(pub, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
