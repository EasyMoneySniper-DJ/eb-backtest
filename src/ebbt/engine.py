# -*- coding: utf-8 -*-
"""通用轻量事件引擎（DataFeed / Strategy / Broker）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ebbt.broker import MarketSnapshot, OrderRequest, Portfolio, SimBroker
from ebbt.models import SessionBundle
from ebbt.strategies.base import EventStrategy, StrategyAdapter, as_bool
from ebbt.utils import BJT, EPS, parse_hour_set  # noqa: F401


def session_window_meta(bundle: SessionBundle, cooldown_sec: float) -> dict[str, Any]:
    """统一计算有效开盘基准与时段上界。

    规则：
      - 有 session_start：取其当日时间 + `cooldown_sec` 为可交易起点；
        若全部 tick 都早于该起点（日历窗口与实盘不一致，如 09:00 开市场次被日历写 14:00），
        则改用首笔 tick 作为起点；
      - 有 session_end：晚于该时刻的 tick 不再产生新成交（仅更新快照）；
      - 无 session_start：首笔 tick 兜底；无 session_end：不设上界。
    """
    ts = bundle.ticks.ts
    key = bundle.key
    ticks = bundle.ticks
    if ticks.n_events == 0:
        return {"eligible_from_ts": float("inf"), "end_ts": -float("inf"),
                "window_source": "无 tick", "min_ts": float("nan"), "max_ts": float("nan")}
    all_min = float(ts[0])
    all_max = float(ts[-1])
    base_day = datetime.strptime(key.org_date, "%Y-%m-%d").replace(tzinfo=BJT)
    start_hm = str(bundle.session_start or "").strip()
    end_hm = str(bundle.session_end or "").strip()
    if start_hm:
        try:
            h, m = [int(x) for x in start_hm.split(":")[:2]]
            start_ts = base_day.replace(hour=h, minute=m, second=0).timestamp()
            source = "交易日历"
            if all_max < start_ts + cooldown_sec - EPS:
                start_ts = all_min
                source = "首笔tick兜底(开盘前无tick)"
        except Exception:
            start_ts = all_min
            source = "首笔tick兜底"
    else:
        start_ts = all_min
        source = "首笔tick兜底"
    if end_hm:
        try:
            h, m = [int(x) for x in end_hm.split(":")[:2]]
            end_ts = base_day.replace(hour=h, minute=m, second=0).timestamp()
        except Exception:
            end_ts = 1e30
    else:
        end_ts = 1e30
    return {"eligible_from_ts": start_ts + cooldown_sec, "end_ts": end_ts,
            "window_source": source, "min_ts": all_min, "max_ts": all_max}


def run_event_session(bundle: SessionBundle, strategy: EventStrategy,
                      params: dict[str, Any]) -> list[dict[str, Any]]:
    ticks = bundle.ticks
    if ticks.n_events == 0:
        return []
    cooldown = float(params.get("open_cooldown_sec", 0.0) or 0.0)
    meta = session_window_meta(bundle, cooldown)
    depth_cap = as_bool(params.get("depth_cap", True))
    gap = float(params.get("min_order_gap_sec", 0.0) or 0.0)
    broker = SimBroker(bundle, depth_cap=depth_cap, strategy_id=strategy.id,
                       strategy_version=strategy.version, meta=meta)
    snapshot = MarketSnapshot()
    portfolio = Portfolio(bundle)
    strategy.on_session_start(bundle, portfolio, params)
    last_fill_ts: float | None = None
    for i in range(ticks.n_events):
        ts = float(ticks.ts[i])
        slot = int(ticks.slot[i])
        event = {
            "ts": ts, "slot": slot,
            "ask1": float(ticks.ask1[i]), "bid1": float(ticks.bid1[i]),
            "ask_vol": float(ticks.ask_vol[i]), "bid_vol": float(ticks.bid_vol[i]),
            "buy_limit": float(ticks.buy_limit[i]), "sell_limit": float(ticks.sell_limit[i]),
            "bid_eff": float(ticks.bid_eff[i]), "trade_role": int(ticks.trade_role[i]),
        }
        snapshot.update(slot, ts, event["ask1"], event["bid1"], event["ask_vol"],
                        event["bid_vol"], event["buy_limit"], event["sell_limit"],
                        event["bid_eff"], event["trade_role"])
        if ts < meta["eligible_from_ts"] - EPS:
            continue
        if ts > meta["end_ts"] + EPS:
            break
        if gap > 0 and last_fill_ts is not None and ts - last_fill_ts < gap - 0.05:
            continue
        sig = strategy.on_tick(event, snapshot, portfolio, params)
        if sig is None:
            continue
        orders = sig if isinstance(sig, (list, tuple)) else [sig]
        for order in orders:
            if not isinstance(order, OrderRequest):
                continue
            if gap > 0 and last_fill_ts is not None and ts - last_fill_ts < gap - 0.05:
                break
            trade = broker.execute(order, int(order.slot), ts, snapshot, portfolio)
            if trade is not None:
                last_fill_ts = ts
                strategy.on_fill(trade, portfolio, params)
    strategy.on_session_end(bundle, portfolio, params)
    return portfolio.trades


class EventStrategyAdapter(StrategyAdapter):
    """把 EventStrategy 适配为会话级 StrategyAdapter（供 registry/runner 使用）。"""

    def __init__(self, strategy: EventStrategy, strategy_id: str | None = None,
                 display_name: str | None = None) -> None:
        self.strategy = strategy
        self.id = strategy_id or strategy.id
        self.display_name = display_name or strategy.display_name
        self.version = str(strategy.version)
        self.default_params = dict(strategy.default_params)
        self.default_params.setdefault("depth_cap", True)
        self.default_params.setdefault("open_cooldown_sec", 0.0)
        self.default_params.setdefault("min_order_gap_sec", 0.0)
        self.allowed_params = set(strategy.allowed_params) | set(self.default_params)

    def reset(self) -> None:
        self.strategy.reset()

    def _validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.strategy._validate_params(params)

    def run_session(self, bundle: SessionBundle, params: dict[str, Any]) -> list[dict[str, Any]]:
        return run_event_session(bundle, self.strategy, params)
