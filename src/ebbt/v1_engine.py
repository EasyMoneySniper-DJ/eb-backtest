# -*- coding: utf-8 -*-
"""内置参考策略 V1 的快速事件内核（C++ 可选 / Python 参考实现）。

与实盘 V1 规则 R1–R8 同口径：
  - 强买/弱买/强卖/弱卖/反向/中性仓位调节
  - R1 强买固定 30MWh（允许超买；同标的日同时点 T1/T2 共享 30MWh 累计额度）
  - R5 反向价差按可成交边判定（买入看卖一、卖出看买一），阈值 r5_threshold（默认 5）
  - R7/R8 分档与 R7 额外折价要求 r7_bid_discount（默认 0）
  - 中性买卖 R7/R8 与反向 R5 可按小时集合跳过（默认 10–15 点，即 time_code 10..15）
  - 可选 skip_trade_hours 全规则屏蔽、max_spread_abs/max_spread_pct 价差保护
  - 分批补单 allow_refill、盘口量/额度约束 depth_cap
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from ebbt.engine import session_window_meta
from ebbt.models import SessionBundle
from ebbt.utils import BJT, EPS, floor1, parse_hour_set


@dataclass
class SessionArrays:
    """DataFeed 底层扁平列式数据（按 ts 全局升序，C++/Python 共用同一份布局）。"""
    n_events: int
    ev_ts: np.ndarray
    ev_slot: np.ndarray
    ev_ask: np.ndarray
    ev_bid: np.ndarray
    ev_ask_vol: np.ndarray
    ev_bid_vol: np.ndarray
    ev_buy_limit: np.ndarray
    ev_sell_limit: np.ndarray
    ev_bid_eff: np.ndarray
    ev_trade_role: np.ndarray
    load24: np.ndarray
    base24: np.ndarray
    prior24: np.ndarray
    da_pred: np.ndarray
    actual_da: np.ndarray
    advice: np.ndarray
    disabled_rules: np.ndarray
    neutral_skip: np.ndarray
    r5_skip: np.ndarray
    prior_role_vol: np.ndarray
    prior_r1_used: np.ndarray


def build_session_arrays(bundle: SessionBundle, params: dict[str, Any]) -> SessionArrays:
    """把 SessionBundle.ticks 与参数上下文组装为 V1 扁平事件数组。"""
    ticks = bundle.ticks
    advice = np.zeros(24, dtype=np.int32)
    for i in range(24):
        a = str(bundle.advice24[i] if i < len(bundle.advice24) else "").strip().lower()
        advice[i] = 1 if a == "buy" else (2 if a == "sell" else 0)
    disabled = np.zeros(9, dtype=np.int32)
    for rule in params.get("disabled_rules") or []:
        text = str(rule).strip().upper().lstrip("R")
        if text.isdigit() and 1 <= int(text) <= 8:
            disabled[int(text)] = 1
    neutral_skip = np.array([1 if (i + 1) in params.get("neutral_skip_hours", set()) else 0
                             for i in range(24)], dtype=np.int32)
    r5_skip = np.array([1 if (i + 1) in params.get("r5_skip_hours", set()) else 0
                        for i in range(24)], dtype=np.int32)
    actual = np.full(24, math.nan, dtype=np.float64)
    for i in range(24):
        v = bundle.actual_da24[i] if i < len(bundle.actual_da24) else None
        if v is not None:
            actual[i] = float(v)
    da_pred = np.full(24, math.nan, dtype=np.float64)
    for i in range(24):
        v = bundle.da_pred24[i] if i < len(bundle.da_pred24) else None
        if v is not None:
            da_pred[i] = float(v)
    prior_role = np.array([
        float((bundle.prior_role_vol or {}).get("1") or 0.0),
        float((bundle.prior_role_vol or {}).get("2") or 0.0),
    ], dtype=np.float64)
    prior_r1_raw = getattr(bundle, "prior_r1_used", None) or {}
    prior_r1_used = np.array([
        float(prior_r1_raw.get(i, prior_r1_raw.get(str(i), 0.0)) or 0.0)
        for i in range(24)
    ], dtype=np.float64)
    return SessionArrays(
        n_events=ticks.n_events,
        ev_ts=np.ascontiguousarray(ticks.ts, dtype=np.float64),
        ev_slot=np.ascontiguousarray(ticks.slot, dtype=np.int32),
        ev_ask=np.ascontiguousarray(ticks.ask1, dtype=np.float64),
        ev_bid=np.ascontiguousarray(ticks.bid1, dtype=np.float64),
        ev_ask_vol=np.ascontiguousarray(ticks.ask_vol, dtype=np.float64),
        ev_bid_vol=np.ascontiguousarray(ticks.bid_vol, dtype=np.float64),
        ev_buy_limit=np.ascontiguousarray(ticks.buy_limit, dtype=np.float64),
        ev_sell_limit=np.ascontiguousarray(ticks.sell_limit, dtype=np.float64),
        ev_bid_eff=np.ascontiguousarray(ticks.bid_eff, dtype=np.float64),
        ev_trade_role=np.ascontiguousarray(ticks.trade_role, dtype=np.int32),
        load24=np.asarray(bundle.load24, dtype=np.float64),
        base24=np.asarray(bundle.base24, dtype=np.float64),
        prior24=np.asarray(bundle.prior24, dtype=np.float64),
        da_pred=da_pred,
        actual_da=actual,
        advice=advice,
        disabled_rules=disabled,
        neutral_skip=neutral_skip,
        r5_skip=r5_skip,
        prior_role_vol=prior_role,
        prior_r1_used=prior_r1_used,
    )


def hour_mask_param(raw:
    Any) -> int:
    mask = 0
    for h in parse_hour_set(raw, default="none"):
        if 1 <= int(h) <= 24:
            mask |= 1 << (int(h) - 1)
    return mask


def session_meta(bundle: SessionBundle, arr: SessionArrays, params: dict[str, Any]) -> dict[str, Any]:
    meta = session_window_meta(bundle, float(params.get("open_cooldown_sec", 120)))
    meta["session_start"] = bundle.session_start
    meta["session_end"] = bundle.session_end
    return meta


def _reason_for(rule: int, action: int, advice: int, da: float, ask: float, bid: float,
                params: dict[str, Any]) -> str:
    r5_threshold = float(params.get("r5_threshold", 5.0))
    disc = float(params.get("r7_bid_discount", 0.0))
    if rule == 1:
        return f"V1-R1 建议买且折价 {abs(ask - da):.2f} >=20，固定买入30MWh（允许超买）"
    if rule == 2:
        return f"V1-R2 建议买且折价 {abs(ask - da):.2f} 5-20，买入至120%仓位"
    if rule == 3:
        return f"V1-R3 建议卖且溢价 {bid - da:.2f} >=20，卖出至30%仓位"
    if rule == 4:
        return f"V1-R4 建议卖且溢价 {bid - da:.2f} 5-20，卖出至40%仓位"
    if rule == 5:
        if action == 2:
            return f"V1-R5 建议买但盘面贵 {bid - da:.2f} >={r5_threshold:g}，卖出至50%仓位"
        return f"V1-R5 建议卖但盘面便宜 {abs(ask - da):.2f} >={r5_threshold:g}，买入至80%仓位"
    if rule == 7:
        cheap = da - ask
        ratio = 1.2 if cheap >= 20.0 - EPS else (0.9 if cheap >= 10.0 - EPS else 0.7)
        extra = f"，且买1低于预测≥{disc:g}" if disc > 0 else ""
        return f"V1-R7 中性且盘面便宜 {cheap:.2f}{extra}，买入至{int(ratio * 100)}%仓位"
    if rule == 8:
        expensive = bid - da
        ratio = 0.25 if expensive >= 20.0 - EPS else (0.4 if expensive >= 10.0 - EPS else 0.6)
        return f"V1-R8 中性且盘面偏贵 {expensive:.2f}，卖出至{int(ratio * 100)}%仓位"
    return f"V1-R{rule}"


def fill_to_trade(fill: dict[str, Any], bundle: SessionBundle, params: dict[str, Any],
                  meta: dict[str, Any]) -> dict[str, Any]:
    key = bundle.key
    slot = int(fill["slot"])
    action = int(fill["action"])
    rule = int(fill["rule"])
    ts = float(fill["ts"])
    ask = float(fill["ask1"])
    bid = float(fill["bid1"])
    da = float(fill["da_pred"])
    px = float(fill["exec_px"])
    amount = float(fill["amount"])
    actual = fill.get("actual_da")
    if actual is not None and (isinstance(actual, float) and math.isnan(actual)):
        actual = None
    edge_act = fill.get("edge_vs_actual")
    if edge_act is not None and isinstance(edge_act, float) and math.isnan(edge_act):
        edge_act = None
    advice = str(bundle.advice24[slot] if slot < len(bundle.advice24) else "")
    signal = str(bundle.signals24[slot] if slot < len(bundle.signals24) else "")
    return {
        "trade_date": key.org_date,
        "org_date": key.org_date,
        "target_date": key.target_date,
        "month": key.target_date[:7],
        "session_start": meta.get("session_start", ""),
        "session_end": meta.get("session_end", ""),
        "window_source": meta.get("window_source", ""),
        "sheet": str(bundle.meta.get("sheet") or "session"),
        "hour": slot,
        "time_code": str(slot + 1),
        "tick_time": datetime.fromtimestamp(ts, BJT).strftime("%Y-%m-%d %H:%M:%S"),
        "ts": ts,
        "signal": signal,
        "advice": advice,
        "action": "buy" if action == 1 else "sell",
        "rule": f"R{rule}",
        "da_pred": round(da, 2),
        "ask1": round(ask, 2),
        "bid1": round(bid, 2),
        "trigger_px": round(px, 2),
        "exec_px": round(px, 2),
        "spread_at_trigger": round(px - da, 2),
        "amount_mwh": round(amount, 1),
        "position_before": round(float(fill["position_before"]), 3),
        "position_after": round(float(fill["position_after"]), 3),
        "total_position_before": round(float(fill["total_before"]), 3),
        "total_position_after": round(float(fill["total_after"]), 3),
        "load_mwh": round(float(fill["load"]), 3),
        "base_mwh": round(float(fill["base"]), 3),
        "position_ratio_before": round(float(fill["total_before"]) / float(fill["load"]), 4),
        "position_ratio_after": round(float(fill["total_after"]) / float(fill["load"]), 4),
        "edge_vs_da": round(float(fill["edge_vs_da"]), 2),
        "actual_da": round(float(actual), 2) if actual is not None else "",
        "edge_vs_actual_da": round(float(edge_act), 2) if edge_act is not None else "",
        "reason": _reason_for(rule, action, 0, da, ask, bid, params),
    }


def _check_event_params(params: dict[str, Any]) -> None:
    if bool(params.get("enable_r9")):
        raise ValueError("event 引擎暂不支持 R9；请使用 engine=legacy 复现 R9 实验")


def run_v1_session_py(bundle: SessionBundle, params: dict[str, Any],
                      arrays: SessionArrays | None = None) -> list[dict[str, Any]]:
    """纯 Python 参考事件内核（与 C++ 内核逐字段同口径）。"""
    _check_event_params(params)
    arr = arrays or build_session_arrays(bundle, params)
    meta = session_meta(bundle, arr, params)
    if arr.n_events == 0:
        return []
    fills: list[dict[str, Any]] = []
    has = [False] * 24
    snap_ask = [0.0] * 24; snap_bid = [0.0] * 24
    snap_ask_qty = [0.0] * 24; snap_bid_qty = [0.0] * 24
    snap_buy_limit = [0.0] * 24; snap_sell_limit = [0.0] * 24
    snap_bid_eff = [0.0] * 24; snap_role = [0] * 24
    positions = [float(x) for x in arr.prior24]
    slot_dir = [0] * 24
    slot_traded = [False] * 24
    slot_r1_used = [float(x) for x in arr.prior_r1_used]
    current_used = [0.0, 0.0]
    prior = [float(arr.prior_role_vol[0]), float(arr.prior_role_vol[1])]
    prior_dirs = [prior[0] > EPS, prior[1] > EPS]
    prior_total = prior[0] + prior[1]
    last_order_ts: float | None = None
    gap = float(params.get("order_gap_sec", 10))
    r5_threshold = float(params.get("r5_threshold", 5.0))
    r7_disc = float(params.get("r7_bid_discount", 0.0))
    strong_buy = float(params.get("strong_buy_amount", 30.0))
    max_spread_abs = float(params.get("max_spread_abs", 0.0) or 0.0)
    max_spread_pct = float(params.get("max_spread_pct", 0.0) or 0.0)
    skip_hours = parse_hour_set(params.get("skip_trade_hours"), default="none")
    depth_cap = bool(params.get("depth_cap", True))
    allow_refill = bool(params.get("allow_refill", True))
    disabled = [bool(arr.disabled_rules[i]) for i in range(9)]
    eligible_from = float(meta["eligible_from_ts"])
    end_ts = float(meta["end_ts"])

    for ev in range(arr.n_events):
        ts_ev = float(arr.ev_ts[ev])
        slot = int(arr.ev_slot[ev])
        # DataFeed：更新该时点快照（即便该 tick 处于冷却/窗口外，也作为后续当前快照）
        snap_ask[slot] = float(arr.ev_ask[ev])
        snap_bid[slot] = float(arr.ev_bid[ev])
        snap_ask_qty[slot] = float(arr.ev_ask_vol[ev])
        snap_bid_qty[slot] = float(arr.ev_bid_vol[ev])
        snap_buy_limit[slot] = float(arr.ev_buy_limit[ev])
        snap_sell_limit[slot] = float(arr.ev_sell_limit[ev])
        snap_bid_eff[slot] = float(arr.ev_bid_eff[ev])
        snap_role[slot] = int(arr.ev_trade_role[ev])
        has[slot] = True

        if ts_ev < eligible_from - EPS:
            continue
        if ts_ev > end_ts + EPS:
            break
        if last_order_ts is not None and ts_ev - last_order_ts < gap - 0.05:
            continue

        for s in range(24):
            if not has[s]:
                continue
            if skip_hours and (s + 1) in skip_hours:
                continue
            if not allow_refill and slot_traded[s]:
                continue
            load = float(arr.load24[s])
            base = float(arr.base24[s])
            if not (load > EPS):
                continue
            ask1 = snap_ask[s]; bid1 = snap_bid[s]
            if not (ask1 > 0 and bid1 > 0):
                continue
            mid = 0.5 * (ask1 + bid1)
            spread_limit = max_spread_abs
            if max_spread_pct > 0:
                spread_limit = max(spread_limit, mid * max_spread_pct)
            if spread_limit > 0 and (ask1 - bid1) > spread_limit + EPS:
                continue
            if snap_bid_eff[s] <= 0:
                continue
            da = float(arr.da_pred[s])
            if math.isnan(da):
                continue
            total = base + positions[s]
            adv = int(arr.advice[s])
            action = 0; rule = 0; raw = 0.0; price = 0.0
            if adv == 1:
                spread = ask1 - da
                r5_spread = bid1 - da
                if r5_spread >= r5_threshold - EPS and not arr.r5_skip[s]:
                    target = 0.5 * load
                    if total > target + EPS:
                        action, rule, raw, price = 2, 5, total - target, bid1
                elif spread <= -20.0 + EPS:
                    r1_rem = max(0.0, strong_buy - slot_r1_used[s])
                    if r1_rem > EPS:
                        action, rule, raw, price = 1, 1, r1_rem, ask1
                elif spread <= -5.0 + EPS:
                    target = 1.2 * load
                    if total < target - EPS:
                        action, rule, raw, price = 1, 2, target - total, ask1
            elif adv == 2:
                spread = bid1 - da
                r5_spread = ask1 - da
                if r5_spread <= -r5_threshold + EPS and not arr.r5_skip[s]:
                    target = 0.8 * load
                    if total < target - EPS:
                        action, rule, raw, price = 1, 5, target - total, ask1
                elif spread >= 20.0 - EPS:
                    target = 0.3 * load
                    if total > target + EPS:
                        action, rule, raw, price = 2, 3, total - target, bid1
                elif spread >= 5.0 - EPS:
                    target = 0.4 * load
                    if total > target + EPS:
                        action, rule, raw, price = 2, 4, total - target, bid1
            else:
                if arr.neutral_skip[s]:
                    continue
                cheap = da - ask1
                expensive = bid1 - da
                need_disc = max(r7_disc, EPS)
                if (ask1 <= da + EPS and (da - bid1) >= need_disc - EPS
                        and cheap >= 5.0 - EPS):
                    ratio = 1.2 if cheap >= 20.0 - EPS else (0.9 if cheap >= 10.0 - EPS else 0.7)
                    target = ratio * load
                    if total < target - EPS:
                        action, rule, raw, price = 1, 7, target - total, ask1
                elif bid1 >= da - EPS and ask1 > da + EPS and expensive >= 5.0 - EPS:
                    ratio = 0.25 if expensive >= 20.0 - EPS else (0.4 if expensive >= 10.0 - EPS else 0.6)
                    target = ratio * load
                    if total > target + EPS:
                        action, rule, raw, price = 2, 8, total - target, bid1
            if not action or raw <= 0:
                continue
            if disabled[rule]:
                continue
            role = 1 if action == 1 else 2
            if slot_dir[s] and slot_dir[s] != role:
                continue
            if any(prior_dirs) and not prior_dirs[role - 1]:
                remaining = max(0.0, prior_total - current_used[role - 1])
                if remaining < 0.1 - EPS:
                    continue
                raw = min(raw, remaining)
            if snap_role[s] and snap_role[s] != role:
                continue
            if action == 1:
                aq = snap_ask_qty[s] if depth_cap else 1e18
                bl = snap_buy_limit[s] if depth_cap else 1e18
                if depth_cap and (aq <= 0 or bl <= 0):
                    continue
                amount = floor1(min(raw, aq, bl))
            else:
                bq = snap_bid_qty[s] if depth_cap else 1e18
                sl = snap_sell_limit[s] if depth_cap else 1e18
                if depth_cap and (bq <= 0 or sl <= 0):
                    continue
                amount = floor1(min(raw, bq, sl))
            if amount < 0.1 - EPS:
                continue
            before = positions[s]
            total_before = base + before
            after = before + amount if action == 1 else before - amount
            positions[s] = after
            total_after = base + after
            px = price
            edge_da = (da - px) * amount if action == 1 else (px - da) * amount
            actual = float(arr.actual_da[s])
            if math.isnan(actual):
                actual_val = None
                edge_act = None
            else:
                actual_val = actual
                edge_act = ((actual - px) * amount if action == 1
                            else (px - actual) * amount)
            current_used[role - 1] += amount
            if rule == 1 and action == 1:
                slot_r1_used[s] += amount
            slot_dir[s] = role
            slot_traded[s] = True
            last_order_ts = ts_ev
            fills.append({
                "slot": s, "action": action, "rule": rule, "ts": ts_ev,
                "exec_px": px, "amount": amount,
                "position_before": before, "position_after": after,
                "total_before": total_before, "total_after": total_after,
                "load": load, "base": base, "da_pred": da,
                "actual_da": actual_val, "ask1": ask1, "bid1": bid1,
                "edge_vs_da": edge_da, "edge_vs_actual": edge_act,
            })
            break
    return [fill_to_trade(f, bundle, params, meta) for f in fills]


def run_v1_session(bundle: SessionBundle, params: dict[str, Any], *,
                   use_native: bool = True) -> list[dict[str, Any]]:
    """标准入口：优先 C++ 原生内核，失败/不可用时退回 Python 参考实现。"""
    _check_event_params(params)
    if use_native:
        try:
            from ebbt import native as native_mod
            if native_mod.available():
                return native_mod.run_v1_session(bundle, params)
        except Exception:
            pass
    return run_v1_session_py(bundle, params)
