# -*- coding: utf-8 -*-
"""本地 JSON 场次文件数据源（通用格式，无内部路径/公司绑定）。

目录结构（任选其一自动识别）：
    <root>/sessions/<任意名>.json   （推荐；也支持直接放 <root>/*.json）
每个 JSON 文件描述一个「组织日 -> 标的日」场次，字段：
  - org_date / target_date：必填 YYYY-MM-DD
  - session_start / session_end：可选 "HH:MM"
  - load24 / base24：必填 24 个数字（MWh/小时）
  - prior24：可选 24 个数字（前场能量块净持仓，默认 0）
  - da_pred24：必填 24 个数字/ null（日前预测价，用于 Edge 计算；V1 策略需要）
  - advice24：可选 24 个 "buy"/"sell"/""（策略建议）
  - actual_da24：可选 24 个数字/ null（实际日前价，用于实际 Edge）
  - signals24 / hints24：可选展示字段
  - prior_role_vol：可选 {"1": 买入量, "2": 卖出量}（上一场成交量）
  - ticks：平铺 tick 列表（time_code 1..24）或 hours 结构：
      {"hours":[{"hour":0,"ticks":[{"ts":...,"ask1":...,"bid1":...}]}]}
  - meta：可选对象；其中 as_of（或顶层 as_of）用于前视检查（as_of <= org_date）
  - as_of：可选
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ebbt.models import SessionBundle, SessionKey, SessionValidation, TickSeries
from ebbt.ticks import normalize_ticks
from ebbt.version import SCHEMA_VERSION

SKIP_MISSING_FILE = "场次文件缺失"
SKIP_BAD_JSON = "场次 JSON 解析失败"
SKIP_NO_LOAD = "缺 load24（24 点负荷）"
SKIP_NO_BASE = "缺 base24（24 点中长期底仓）"
SKIP_NO_DA = "缺 da_pred24（日前预测价）"
SKIP_NO_TICKS = "缺 tick（ticks/hours 为空）"
SKIP_LOOKAHEAD = "信号存在前视（as_of > 组织日）"
SKIP_BAD_FIELD = "字段格式不合法"
SKIP_BAD_SCHEMA = "不支持的数据 schema_version"


def _to_len24(value: Any, default: float | None = 0.0,
              allow_none: bool = False) -> list[float | None]:
    if value is None:
        return [default] * 24
    if not isinstance(value, list):
        raise ValueError("需要 24 项数组")
    out: list[float | None] = []
    for i in range(24):
        v = value[i] if i < len(value) else default
        if v is None or v == "":
            if allow_none:
                out.append(None)
            elif default is not None:
                out.append(float(default))
            else:
                out.append(None)
            continue
        try:
            out.append(float(v))
        except (TypeError, ValueError):
            if allow_none:
                out.append(None)
            elif default is not None:
                out.append(float(default))
            else:
                raise
    return out


def _to_str24(value: Any) -> list[str]:
    if not isinstance(value, list):
        return [""] * 24
    return [str(value[i]) if i < len(value) and value[i] is not None else "" for i in range(24)]


class LocalJSONProvider:
    """扫描本地场次 JSON 文件的通用只读 DataProvider。"""

    def __init__(self, root: str | Path, sessions_subdir: str = "sessions") -> None:
        self.root = Path(root).expanduser().resolve()
        self.sessions_dir = self.root / sessions_subdir
        if not self.sessions_dir.is_dir():
            self.sessions_dir = self.root
        self._files: dict[SessionKey, Path] = {}
        self._indexed = False
        self._cache: dict[SessionKey, dict[str, Any]] = {}

    def _scan(self) -> None:
        if self._indexed:
            return
        self._indexed = True
        self._files = {}
        for path in sorted(self.sessions_dir.glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(doc, dict):
                continue
            org = str(doc.get("org_date") or "").strip()
            tgt = str(doc.get("target_date") or "").strip()
            if not org or not tgt:
                stem = path.stem
                if "__" in stem:
                    a, b = stem.split("__", 1)
                    org = org or a
                    tgt = tgt or b
            if len(org) != 10 or len(tgt) != 10:
                continue
            key = SessionKey(org, tgt, _lag_days(org, tgt))
            self._files[key] = path

    def list_sessions(self, start_target: str | None = None, end_target: str | None = None,
                      start_org: str | None = None, end_org: str | None = None) -> list[SessionKey]:
        self._scan()
        out = []
        for key in sorted(self._files, key=lambda k: (k.org_date, k.target_date)):
            if start_target and key.target_date < start_target:
                continue
            if end_target and key.target_date > end_target:
                continue
            if start_org and key.org_date < start_org:
                continue
            if end_org and key.org_date > end_org:
                continue
            out.append(key)
        return out

    def _read_doc(self, key: SessionKey) -> dict[str, Any]:
        path = self._files.get(key)
        if path is None:
            raise FileNotFoundError(SKIP_MISSING_FILE)
        if key not in self._cache:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError(SKIP_BAD_JSON)
            self._cache[key] = doc
        return self._cache[key]

    def inspect(self, key: SessionKey) -> SessionValidation:
        """返回校验结果（含前视检查）；供 CLI validate 与 runner 统计使用。"""
        self._scan()
        val = SessionValidation(key=key)
        path = self._files.get(key)
        if path is None:
            val.status = "skipped"
            val.skip_reason = SKIP_MISSING_FILE
            return val
        try:
            doc = self._read_doc(key)
        except Exception:
            val.status = "skipped"
            val.skip_reason = SKIP_BAD_JSON
            return val
        sv = doc.get("schema_version")
        if sv is not None and str(sv).strip() not in ("1.0", "1"):
            val.status = "skipped"
            val.skip_reason = SKIP_BAD_SCHEMA
            val.extra["schema_version"] = str(sv)
            return val
        val.extra["schema_version"] = str(sv).strip() if sv is not None else SCHEMA_VERSION
        as_of = str(doc.get("as_of") or (doc.get("meta") or {}).get("as_of") or "").strip()
        val.signal_as_of = as_of
        if as_of and as_of > key.org_date:
            val.status = "skipped"
            val.skip_reason = SKIP_LOOKAHEAD
            val.extra["lookahead"] = f"as_of={as_of} > org={key.org_date}"
            return val
        load = doc.get("load24")
        val.has_load24 = isinstance(load, list) and len(load) == 24 and any(v is not None for v in load)
        base = doc.get("base24")
        val.has_base24 = isinstance(base, list) and len(base) == 24 and any(v is not None for v in base)
        da = doc.get("da_pred24")
        val.has_da_pred = isinstance(da, list) and len(da) == 24 and any(
            v not in (None, "") for v in da)
        actual = doc.get("actual_da24")
        val.has_actual_da = isinstance(actual, list) and len(actual) == 24 and any(
            v not in (None, "") for v in actual)
        ticks_raw = doc.get("ticks") if doc.get("ticks") else doc.get("hours")
        if isinstance(ticks_raw, dict) and "hours" in ticks_raw:
            ticks_raw = ticks_raw.get("hours")
        if isinstance(ticks_raw, list) and len(ticks_raw) > 0:
            val.has_ticks = True
        if not val.has_ticks:
            val.status = "skipped"; val.skip_reason = SKIP_NO_TICKS; return val
        if not val.has_load24:
            val.status = "skipped"; val.skip_reason = SKIP_NO_LOAD; return val
        if not val.has_base24:
            val.status = "skipped"; val.skip_reason = SKIP_NO_BASE; return val
        if not val.has_da_pred:
            val.status = "skipped"; val.skip_reason = SKIP_NO_DA; return val
        return val

    def validate_session(self, key: SessionKey) -> SessionValidation:
        return self.inspect(key)

    def load_session(self, key: SessionKey) -> SessionBundle:
        self._scan()
        doc = self._read_doc(key)
        meta = dict(doc.get("meta") or {}) if isinstance(doc.get("meta"), dict) else {}
        ticks_raw: Any = None
        if doc.get("hours"):
            ticks_raw = {"hours": doc.get("hours")}
        elif doc.get("ticks"):
            ticks_raw = {"ticks": doc.get("ticks")}
        ticks: TickSeries = normalize_ticks(ticks_raw or [])
        prior_role = doc.get("prior_role_vol") or meta.get("prior_role_vol") or {}
        try:
            prior_role = {
                "1": float(prior_role.get("1") or prior_role.get(1) or 0.0),
                "2": float(prior_role.get("2") or prior_role.get(2) or 0.0),
            }
        except AttributeError:
            prior_role = {"1": 0.0, "2": 0.0}
        prior_r1_raw = doc.get("prior_r1_used") or meta.get("prior_r1_used") or {}
        prior_r1: dict[int, float] = {}
        if isinstance(prior_r1_raw, dict):
            for k, v in prior_r1_raw.items():
                try:
                    slot_i = int(k)
                    if 0 <= slot_i < 24:
                        prior_r1[slot_i] = float(v or 0.0)
                except (TypeError, ValueError):
                    continue
        return SessionBundle(
            key=key,
            session_start=str(doc.get("session_start") or meta.get("session_start") or "").strip(),
            session_end=str(doc.get("session_end") or meta.get("session_end") or "").strip(),
            load24=[float(x or 0.0) for x in _to_len24(doc.get("load24"), 0.0)],
            base24=[float(x or 0.0) for x in _to_len24(doc.get("base24"), 0.0)],
            prior24=[float(x or 0.0) for x in _to_len24(doc.get("prior24", doc.get("prior_eb24")), 0.0)],
            da_pred24=_to_len24(doc.get("da_pred24"), None, allow_none=True),
            advice24=_to_str24(doc.get("advice24")),
            actual_da24=_to_len24(doc.get("actual_da24"), None, allow_none=True),
            signals24=_to_str24(doc.get("signals24")),
            hints24=_to_str24(doc.get("hints24")),
            market_price24=_to_len24(doc.get("market_price24"), None, allow_none=True),
            market_volume24=_to_len24(doc.get("market_volume24"), None, allow_none=True),
            prior_role_vol=prior_role,
            prior_r1_used=prior_r1,
            ticks=ticks,
            meta={**meta, "schema_version": str(doc.get("schema_version") or SCHEMA_VERSION),
                  "source_file": str(self._files.get(key, ""))},
        )


def _lag_days(org: str, tgt: str) -> int:
    from datetime import datetime
    try:
        return (datetime.strptime(tgt, "%Y-%m-%d") - datetime.strptime(org, "%Y-%m-%d")).days
    except ValueError:
        return 0
