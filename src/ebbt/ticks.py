# -*- coding: utf-8 -*-
"""tick 归档标准化：把 24 时点 hours 或平铺 tick 列表转为全局有序列式 TickSeries。"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from ebbt.models import TickSeries
from ebbt.utils import parse_ts


def _num(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        n = float(value)
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def _slot_from_record(record: dict[str, Any]) -> int | None:
    for key in ("slot", "time_code", "timeCode", "time_slot"):
        if key in record and record[key] not in (None, ""):
            try:
                n = int(record[key])
            except (TypeError, ValueError):
                return None
            if 0 <= n <= 23 and key == "slot":
                return n
            if 1 <= n <= 24:
                return n - 1
            return None
    if "hour" in record:
        try:
            n = int(record["hour"])
        except (TypeError, ValueError):
            return None
        if 0 <= n <= 23:
            return n
    return None


def _tick_row(record: dict[str, Any], slot: int, ts: float) -> tuple:
    def pick(*keys: str, default: float = 0.0) -> float:
        for k in keys:
            if k in record and record[k] not in (None, ""):
                return _num(record[k], default)
        return default

    ask = pick("ask1", "askPrice1", "sale_price1", "salePrice1")
    bid = pick("bid1", "bidPrice1", "buy_price1", "buyPrice1")
    ask_vol = pick("ask1_vol", "ask_vol", "sale_amount1", "saleAmount1")
    bid_vol = pick("bid1_vol", "bid_vol", "buy_amount1", "buyAmount1")
    buy_lim = pick("buy_limit", "buyEnergyLimit", "buy_limit_qty", default=0.0)
    sell_lim = pick("sell_limit", "sellEnergyLimit", "sell_limit_qty", default=0.0)
    bid_eff_raw = record.get("bid_eff", record.get("bidEffectiveNum", 1.0))
    bid_eff = 1.0 if bid_eff_raw in (None, "") else _num(bid_eff_raw, 0.0)
    role_raw = str(record.get("trade_role", record.get("tradeRole", "")) or "").strip()
    role = 2 if role_raw == "2" else (1 if role_raw == "1" else 0)
    return (ts, slot, ask, bid, ask_vol, bid_vol, buy_lim, sell_lim, bid_eff, role)


def empty_ticks() -> TickSeries:
    return TickSeries()


def normalize_ticks(raw: Any) -> TickSeries:
    """接受：

    1. `hours`: [{"hour": 0..23, "ticks": [{ts, ask1, bid1, ...}]}]
    2. `ticks`: 平铺列表 [{ts, time_code/slot/..., ask1, bid1, ...}]
    3. 已是 TickSeries
    """
    if isinstance(raw, TickSeries):
        return raw
    rows: list[tuple] = []
    if isinstance(raw, dict):
        hours = raw.get("hours")
        if isinstance(hours, list):
            for h in hours:
                if not isinstance(h, dict):
                    continue
                try:
                    slot = int(h.get("hour", h.get("time_code", 0)))
                except (TypeError, ValueError):
                    continue
                if not (0 <= slot <= 23):
                    continue
                for rec in h.get("ticks") or []:
                    if not isinstance(rec, dict):
                        continue
                    try:
                        ts = parse_ts(rec.get("ts"))
                    except Exception:
                        continue
                    rows.append(_tick_row(rec, slot, ts))
        ticks = raw.get("ticks")
        if isinstance(ticks, list):
            for rec in ticks:
                if not isinstance(rec, dict):
                    continue
                slot = _slot_from_record(rec)
                if slot is None:
                    continue
                try:
                    ts = parse_ts(rec.get("ts"))
                except Exception:
                    continue
                rows.append(_tick_row(rec, slot, ts))
    elif isinstance(raw, list):
        for rec in raw:
            if not isinstance(rec, dict):
                continue
            slot = _slot_from_record(rec)
            if slot is None:
                continue
            try:
                ts = parse_ts(rec.get("ts"))
            except Exception:
                continue
            rows.append(_tick_row(rec, slot, ts))
    else:
        raise TypeError("ticks 必须是 TickSeries、包含 hours/ticks 的 dict 或 tick 列表")

    if not rows:
        return empty_ticks()
    n = len(rows)
    arr = np.array(rows, dtype=np.float64)
    ts = arr[:, 0]
    slot = arr[:, 1].astype(np.int32)
    order = np.lexsort((np.arange(n, dtype=np.int64), slot, ts))
    out = np.ascontiguousarray(arr[order])
    return TickSeries(
        n_events=n,
        ts=np.ascontiguousarray(out[:, 0]),
        slot=np.ascontiguousarray(out[:, 1].astype(np.int32)),
        ask1=np.ascontiguousarray(out[:, 2]),
        bid1=np.ascontiguousarray(out[:, 3]),
        ask_vol=np.ascontiguousarray(out[:, 4]),
        bid_vol=np.ascontiguousarray(out[:, 5]),
        buy_limit=np.ascontiguousarray(out[:, 6]),
        sell_limit=np.ascontiguousarray(out[:, 7]),
        bid_eff=np.ascontiguousarray(out[:, 8]),
        trade_role=np.ascontiguousarray(out[:, 9].astype(np.int32)),
    )
