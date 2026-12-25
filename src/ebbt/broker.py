# -*- coding: utf-8 -*-
"""轻量模拟经纪商（Backtrader Broker/Fill 思路）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ebbt.models import SessionBundle
from ebbt.utils import EPS, floor1, to_bjt


@dataclass
class OrderRequest:
    """策略产生的委托请求。"""
    slot: int                    # 0..23
    action: str                  # "buy" / "sell"
    amount: float                # 原始数量（MWh）；最终按 lot=0.1 向下取整
    rule: str = ""
    reason: str = ""
    price: float | None = None   # 限价（可选）；None=市价按对手价立即成交


class MarketSnapshot:
    """24 时点当前盘口快照（仅由已到达的 tick 更新）。"""

    def __init__(self) -> None:
        self.has = [False] * 24
        self.ask1 = [0.0] * 24
        self.bid1 = [0.0] * 24
        self.ask_vol = [0.0] * 24
        self.bid_vol = [0.0] * 24
        self.buy_limit = [0.0] * 24
        self.sell_limit = [0.0] * 24
        self.bid_eff = [0.0] * 24
        self.trade_role = [0] * 24

    def update(self, slot: int, ts: float, ask1: float, bid1: float,
               ask_vol: float, bid_vol: float, buy_limit: float, sell_limit: float,
               bid_eff: float, trade_role: int) -> None:
        self.has[slot] = True
        self.ask1[slot] = float(ask1)
        self.bid1[slot] = float(bid1)
        self.ask_vol[slot] = float(ask_vol)
        self.bid_vol[slot] = float(bid_vol)
        self.buy_limit[slot] = float(buy_limit)
        self.sell_limit[slot] = float(sell_limit)
        self.bid_eff[slot] = float(bid_eff)
        self.trade_role[slot] = int(trade_role)


class Portfolio:
    """按 24 时点维护能量块净持仓（MWh）：total[h] = base24[h] + position[h]。"""

    def __init__(self, bundle: SessionBundle) -> None:
        self.load24 = [float(x) for x in bundle.load24]
        self.base24 = [float(x) for x in bundle.base24]
        self.positions = [float(x) for x in bundle.prior24]
        self.trades: list[dict[str, Any]] = []

    def position(self, slot: int) -> float:
        return self.positions[slot]

    def total_position(self, slot: int) -> float:
        return self.base24[slot] + self.positions[slot]

    def ratio(self, slot: int) -> float:
        load = self.load24[slot]
        return self.total_position(slot) / load if load > EPS else 0.0


class SimBroker:
    """即时按对手价成交的模拟经纪商。

    成交规则：
      - 买入成交价 = 当前卖1（ask1），卖出成交价 = 当前买1（bid1）；
      - `depth_cap=True`（默认）时单笔数量受盘口量（ask_vol/bid_vol）与
        可买/可卖额度（buy_limit/sell_limit）约束；`depth_cap=False` 时忽略深度；
      - 数量按 0.1 MWh 向下取整；低于 0.1 不成交；
      - 不处理手续费、冲击成本与部分挂单排队（立即成交模型）。
    """

    def __init__(self, bundle: SessionBundle, *, depth_cap: bool = True,
                 strategy_id: str = "", strategy_version: str = "",
                 meta: dict[str, Any] | None = None) -> None:
        self.bundle = bundle
        self.depth_cap = bool(depth_cap)
        self.strategy_id = strategy_id
        self.strategy_version = strategy_version
        self.meta = dict(meta or {})

    def execute(self, order: OrderRequest, slot: int, ts: float,
                snapshot: MarketSnapshot, portfolio: Portfolio) -> dict[str, Any] | None:
        if not (0 <= slot <= 23):
            return None
        if not snapshot.has[slot]:
            return None
        action = str(order.action).strip().lower()
        if action not in ("buy", "sell"):
            return None
        role = "1" if action == "buy" else "2"
        snap_role = int(snapshot.trade_role[slot])
        if snap_role and snap_role != int(role):
            return None
        ask1 = snapshot.ask1[slot]
        bid1 = snapshot.bid1[slot]
        if not (ask1 > 0 and bid1 > 0):
            return None
        if snapshot.bid_eff[slot] <= 0:
            return None
        if self.depth_cap:
            if snapshot.ask_vol[slot] <= 0 and snapshot.bid_vol[slot] <= 0:
                return None
        # 限价委托校验（可选）
        if order.price is not None and order.price > 0:
            if action == "buy" and ask1 > float(order.price) + EPS:
                return None
            if action == "sell" and bid1 < float(order.price) - EPS:
                return None
        px = ask1 if action == "buy" else bid1
        if self.depth_cap:
            if action == "buy":
                qty = min(float(order.amount), snapshot.ask_vol[slot], snapshot.buy_limit[slot])
            else:
                qty = min(float(order.amount), snapshot.bid_vol[slot], snapshot.sell_limit[slot])
            if snapshot.buy_limit[slot] <= 0 and action == "buy":
                return None
            if snapshot.sell_limit[slot] <= 0 and action == "sell":
                return None
        else:
            qty = float(order.amount)
        amount = floor1(max(0.0, qty))
        if amount < 0.1 - EPS:
            return None
        slot_idx = slot
        before = portfolio.positions[slot_idx]
        base = portfolio.base24[slot_idx]
        load = portfolio.load24[slot_idx]
        total_before = base + before
        after = before + amount if action == "buy" else before - amount
        portfolio.positions[slot_idx] = after
        total_after = base + after
        da_raw = self.bundle.da_pred24[slot_idx] if slot_idx < len(self.bundle.da_pred24) else None
        try:
            da = float(da_raw) if da_raw is not None else None
        except (TypeError, ValueError):
            da = None
        actual_raw = self.bundle.actual_da24[slot_idx] if slot_idx < len(self.bundle.actual_da24) else None
        try:
            actual = float(actual_raw) if actual_raw is not None else None
        except (TypeError, ValueError):
            actual = None
        edge_da = None
        if da is not None:
            edge_da = (da - px) * amount if action == "buy" else (px - da) * amount
        edge_actual = None
        if actual is not None:
            edge_actual = (actual - px) * amount if action == "buy" else (px - actual) * amount
        advice = ""
        signal = ""
        if slot_idx < len(self.bundle.advice24):
            advice = self.bundle.advice24[slot_idx]
        if slot_idx < len(self.bundle.signals24):
            signal = self.bundle.signals24[slot_idx]
        key = self.bundle.key
        trade = {
            "org_date": key.org_date,
            "trade_date": key.org_date,
            "target_date": key.target_date,
            "month": key.target_date[:7],
            "session_start": self.meta.get("session_start", self.bundle.session_start),
            "session_end": self.meta.get("session_end", self.bundle.session_end),
            "window_source": self.meta.get("window_source", ""),
            "hour": slot_idx,
            "time_code": str(slot_idx + 1),
            "tick_time": to_bjt(ts).strftime("%Y-%m-%d %H:%M:%S"),
            "ts": float(ts),
            "signal": signal,
            "advice": advice,
            "action": action,
            "rule": str(order.rule or ""),
            "da_pred": round(da, 2) if da is not None else "",
            "ask1": round(ask1, 2),
            "bid1": round(bid1, 2),
            "trigger_px": round(px, 2),
            "exec_px": round(px, 2),
            "spread_at_trigger": round(px - da, 2) if da is not None else "",
            "amount_mwh": round(amount, 1),
            "position_before": round(before, 3),
            "position_after": round(after, 3),
            "total_position_before": round(total_before, 3),
            "total_position_after": round(total_after, 3),
            "load_mwh": round(load, 3),
            "base_mwh": round(base, 3),
            "position_ratio_before": round(total_before / load, 4) if load > EPS else "",
            "position_ratio_after": round(total_after / load, 4) if load > EPS else "",
            "edge_vs_da": round(edge_da, 2) if edge_da is not None else "",
            "actual_da": round(actual, 2) if actual is not None else "",
            "edge_vs_actual_da": round(edge_actual, 2) if edge_actual is not None else "",
            "reason": str(order.reason or ""),
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
        }
        portfolio.trades.append(trade)
        return trade
