# -*- coding: utf-8 -*-
"""通用回测运行器：DataProvider -> StrategyAdapter -> 指标 -> 标准产物。"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ebbt import metrics as metrics_mod
from ebbt import report as report_mod
from ebbt.providers.base import DataProvider
from ebbt.providers.local_json import LocalJSONProvider
from ebbt.strategies import get_strategy
from ebbt.version import __version__, SCHEMA_VERSION

BJT = timezone(timedelta(hours=8))
FRAMEWORK_NAME = "ebbt"


def _now_iso() -> str:
    return datetime.now(BJT).isoformat(timespec="seconds")


def _jsonable(v: Any) -> Any:
    if isinstance(v, (set, frozenset, tuple)):
        return sorted(_jsonable(x) for x in v)
    if isinstance(v, Path):
        return str(v)
    if isinstance(v, dict):
        return {str(k): _jsonable(val) for k, val in v.items()}
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


@dataclass
class RunConfig:
    data_dir: str | Path = ""
    strategy: str = "v1"
    start_target: str | None = None
    end_target: str | None = None
    start_org: str | None = None
    end_org: str | None = None
    out_dir: str | Path | None = None
    params: dict[str, Any] = field(default_factory=dict)
    provider: DataProvider | None = None

    def resolved_out_dir(self) -> Path:
        if self.out_dir:
            return Path(self.out_dir).expanduser().resolve()
        stamp = datetime.now(BJT).strftime("%Y%m%d_%H%M%S")
        return (Path.cwd() / "ebbt_runs" / f"{self.strategy}_{stamp}").resolve()


def _reproduce_command(cfg: RunConfig, raw_params: dict[str, Any]) -> str:
    parts = ["ebbt", "run", "--data-dir", str(cfg.data_dir), "--strategy", cfg.strategy]
    if cfg.start_target:
        parts += ["--start-target", cfg.start_target]
    if cfg.end_target:
        parts += ["--end-target", cfg.end_target]
    if cfg.start_org:
        parts += ["--start-org", cfg.start_org]
    if cfg.end_org:
        parts += ["--end-org", cfg.end_org]
    if cfg.out_dir:
        parts += ["--out-dir", str(cfg.out_dir)]
    for key in sorted(raw_params):
        v = raw_params[key]
        if isinstance(v, bool):
            v = "true" if v else "false"
        parts += ["--param", f"{key}={v}"]
    return " ".join(parts)


def _normalize_trade(trade: dict[str, Any], key: Any, adapter_id: str, adapter_version: str) -> dict[str, Any]:
    item = dict(trade)
    item.setdefault("org_date", key.org_date)
    item["trade_date"] = item.get("trade_date") or key.org_date
    item["target_date"] = item.get("target_date") or key.target_date
    item["month"] = str(item["target_date"])[:7]
    item.setdefault("strategy_id", adapter_id)
    item.setdefault("strategy_version", adapter_version)
    return item


def _trade_slot0(tr: dict[str, Any]) -> int | None:
    """0-based slot: prefer time_code(1..24)-1, then hour."""
    try:
        tc = tr.get("time_code")
        if tc not in (None, ""):
            return int(float(tc)) - 1
        return int(tr.get("hour"))
    except (TypeError, ValueError):
        return None


def run_backtest(config: RunConfig, *, verbose: bool = True) -> dict[str, Any]:
    """运行一次回测，写出 summary.json / report.md / CSV / run_manifest.json 并返回 summary。"""
    cfg = config
    if cfg.start_target and cfg.end_target and cfg.start_target > cfg.end_target:
        raise ValueError("start_target 不能晚于 end_target")
    adapter = get_strategy(cfg.strategy)
    raw_params = dict(cfg.params or {})
    normalized_params = adapter.normalize_params(raw_params)
    adapter.reset()
    provider = cfg.provider or LocalJSONProvider(cfg.data_dir)
    keys = provider.list_sessions(start_target=cfg.start_target, end_target=cfg.end_target,
                                  start_org=cfg.start_org, end_org=cfg.end_org)
    if verbose:
        print(f"[{_now_iso()}] sessions={len(keys)} strategy={adapter.id}@{adapter.version}", flush=True)

    validations = [provider.validate_session(k) for k in keys]
    universe_rows: list[dict[str, Any]] = []
    for val in validations:
        row = val.to_row()
        row["tested"] = False
        universe_rows.append(row)
    row_by_key = {(r["org_date"], r["target_date"]): r for r in universe_rows}
    usable = sorted([v for v in validations if v.status == "usable"],
                    key=lambda v: (v.key.target_date, v.key.org_date))
    skipped: list[dict[str, str]] = [
        {"org_date": v.key.org_date, "target_date": v.key.target_date,
         "reason": v.skip_reason or "跳过"} for v in validations if v.status != "usable"
    ]
    lookahead = [
        {"org_date": v.key.org_date, "target_date": v.key.target_date,
         "violations": [v.extra.get("lookahead", "")]}
        for v in validations if v.skip_reason.startswith("信号存在前视")
    ]
    trades_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    r1_used_by_target: dict[str, dict[int, float]] = {}
    # Same-target-day simulated session state (T1 -> T2): never read external actual fills.
    sim_pos_by_target: dict[str, list[float]] = {}
    sim_role_by_target: dict[str, dict[str, float]] = {}
    tested_meta: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for idx, val in enumerate(usable, start=1):
        key = val.key
        try:
            bundle = provider.load_session(key)
            tgt_key = key.target_date
            # First session of a target day may use provider-supplied initial state;
            # subsequent sessions inherit the previous simulated session's positions/volumes.
            if tgt_key not in sim_pos_by_target:
                _p0 = [float(x or 0.0) for x in (list(bundle.prior24 or []) + [0.0] * 24)[:24]]
                sim_pos_by_target[tgt_key] = _p0
                _rvol = bundle.prior_role_vol or {}
                sim_role_by_target[tgt_key] = {
                    "1": float(_rvol.get("1") or _rvol.get(1) or 0.0),
                    "2": float(_rvol.get("2") or _rvol.get(2) or 0.0),
                }
                if tgt_key not in r1_used_by_target:
                    _r1 = {}
                    for _k, _v in (bundle.prior_r1_used or {}).items():
                        try:
                            _ki = int(_k)
                        except (TypeError, ValueError):
                            continue
                        if 0 <= _ki < 24:
                            _r1[_ki] = float(_v or 0.0)
                    r1_used_by_target[tgt_key] = _r1
            bundle.prior24 = list(sim_pos_by_target[tgt_key])
            bundle.prior_role_vol = dict(sim_role_by_target[tgt_key])
            # 同一标的日 T1/T2 共享每时点 R1 固定 30MWh 额度
            bundle.prior_r1_used = dict(r1_used_by_target.get(tgt_key, {}))
            trades = adapter.run_session(bundle, normalized_params) or []
        except Exception as exc:  # noqa: BLE001
            reason = f"场次加载/模拟失败: {type(exc).__name__}: {exc}"
            skipped.append({"org_date": key.org_date, "target_date": key.target_date, "reason": reason})
            row_by_key[(key.org_date, key.target_date)]["status"] = "skipped"
            row_by_key[(key.org_date, key.target_date)]["skip_reason"] = reason
            errors.append({"org_date": key.org_date, "target_date": key.target_date, "error": reason})
            continue
        norm = [_normalize_trade(t, key, adapter.id, adapter.version) for t in trades]
        norm.sort(key=lambda t: (float(t.get("ts") or 0.0), int(t.get("hour") or 0)))
        r1_bucket = r1_used_by_target.setdefault(key.target_date, {})
        _pos = list(sim_pos_by_target.get(key.target_date, [0.0] * 24))
        _role = {"1": 0.0, "2": 0.0}
        for tr in norm:
            slot_i = _trade_slot0(tr)
            if slot_i is not None and 0 <= slot_i < 24:
                amt = float(tr.get("amount_mwh") or 0.0)
                act = str(tr.get("action") or "").lower()
                if act == "buy":
                    _pos[slot_i] += amt
                    _role["1"] += amt
                elif act == "sell":
                    _pos[slot_i] -= amt
                    _role["2"] += amt
                if str(tr.get("rule") or "").upper() == "R1" and act == "buy":
                    r1_bucket[slot_i] = round(r1_bucket.get(slot_i, 0.0) + amt, 3)
        sim_pos_by_target[key.target_date] = [round(x, 3) for x in _pos]
        sim_role_by_target[key.target_date] = {k: round(v, 3) for k, v in _role.items()}
        trades_by_key[(key.org_date, key.target_date)] = norm
        tested_meta.append({
            "org_date": key.org_date, "target_date": key.target_date, "lag": key.lag,
            "has_actual_da": val.has_actual_da, "warnings": list(bundle.warnings),
            "market_price24": list(bundle.market_price24),
            "market_volume24": list(bundle.market_volume24),
            "actual_da24": list(bundle.actual_da24),
            "da_pred24": list(bundle.da_pred24),
        })
        row_by_key[(key.org_date, key.target_date)]["tested"] = True
        for w in bundle.warnings:
            warnings.append({"org_date": key.org_date, "target_date": key.target_date, "warning": w})
        if verbose and (idx % 20 == 0 or idx == len(usable)):
            print(f"[{_now_iso()}] {idx}/{len(usable)} sessions, trades={sum(len(v) for v in trades_by_key.values())}", flush=True)

    sessions = metrics_mod.session_rows(tested_meta, trades_by_key)
    all_trades = [t for k in sorted(trades_by_key) for t in trades_by_key[k]]
    markets = metrics_mod.build_market_baseline(tested_meta)
    agg = metrics_mod.aggregate(all_trades, sessions, markets)
    skip_counts = dict(Counter(r["reason"] for r in skipped))
    validation = {
        "universe_total": len(keys), "usable": len(usable), "tested": len(sessions),
        "skipped": len(skipped), "skip_reason_counts": skip_counts,
        "as_of_policy": "信号 as_of <= 组织日（前视即剔除，fail-closed）",
        "lookahead_violations": lookahead, "window_warnings": warnings[:50],
        "warnings": warnings[:50], "errors": errors[:50],
    }
    out_dir = cfg.resolved_out_dir()
    run_id = out_dir.name
    created_at = _now_iso()
    filters = {
        "start_target": cfg.start_target or "", "end_target": cfg.end_target or "",
        "start_org": cfg.start_org or "", "end_org": cfg.end_org or "",
    }
    summary: dict[str, Any] = {
        "framework": FRAMEWORK_NAME, "framework_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id, "created_at": created_at,
        "engine": "event" if hasattr(adapter, "strategy") else "session_adapter",
        "strategy_id": adapter.id, "strategy_version": adapter.version,
        "params": _jsonable(normalized_params), "filters": filters,
        "universe_total": len(keys), "sessions_tested": len(sessions),
        "sessions_skipped": len(skipped),
        "total_orders": agg["orders"], "total_turnover_mwh": agg["turnover_mwh"],
        "total_edge_vs_da": agg["edge_vs_da"], "edge_per_mwh": agg["edge_per_mwh"],
        "actual_sessions": agg["actual_sessions"],
        "total_edge_vs_actual_da": agg["edge_vs_actual"],
        "edge_vs_actual_per_mwh": agg["edge_vs_actual_per_mwh"],
        "actual_orders": agg["actual_orders"], "actual_wins": agg["actual_wins"],
        "win_rate_actual": agg["win_rate_actual"], "win_rate_model": agg["win_rate_model"],
        "model_wins": agg["model_wins"], "buy_orders": agg["buy_orders"],
        "sell_orders": agg["sell_orders"], "actual_turnover_mwh": agg["actual_turnover_mwh"],
        "sharpe_daily": agg.get("sharpe_daily"),
        "max_drawdown_actual": agg.get("max_drawdown_actual"),
        "win_day_rate": agg.get("win_day_rate"),
        "profit_factor": agg.get("profit_factor"),
        "alpha_days": agg.get("alpha_days"),
        "alpha_win_days": agg.get("alpha_win_days"),
        "alpha_win_rate": agg.get("alpha_win_rate"),
        "alpha": agg.get("alpha"),
        "alpha_avg_daily": agg.get("alpha_avg_daily"),
        "alpha_sharpe_annualized": agg.get("alpha_sharpe_annualized"),
        "market_coverage_pct": agg.get("market_coverage_pct"),
        "daily": agg.get("daily"),
        "stability": agg.get("stability"),
        "overall": agg, "rule_summary": agg["rule_summary"], "monthly": agg["monthly"],
        "rules_monthly": agg["rules_monthly"], "directions_monthly": agg["directions_monthly"],
        "validation": validation,
    }
    manifest = {
        "framework": FRAMEWORK_NAME, "framework_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id, "created_at": created_at,
        "strategy_id": adapter.id, "strategy_version": adapter.version,
        "filters": filters,
        "params_requested": _jsonable(raw_params), "params_effective": _jsonable(normalized_params),
        "inputs": {"data_dir": str(getattr(provider, "root", cfg.data_dir) or "remote"),
                   "signal_dir": str(getattr(provider, "root", cfg.data_dir) or "remote")},
        "validation": validation,
        "reproduce_command": _reproduce_command(cfg, raw_params),
    }
    report_mod.write_run_artifacts(out_dir, summary=summary, manifest=manifest,
                                   trades=all_trades, sessions=sessions, universe=universe_rows)
    summary["_output_dir"] = str(out_dir)
    if verbose:
        print(f"[{_now_iso()}] done sessions={len(sessions)} trades={summary['total_orders']} -> {out_dir}", flush=True)
    return summary
