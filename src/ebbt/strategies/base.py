# -*- coding: utf-8 -*-
"""策略协议：会话级 StrategyAdapter 与逐 tick 事件型 EventStrategy。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ebbt.broker import OrderRequest, Portfolio
from ebbt.models import SessionBundle


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y", "on"):
        return True
    if text in ("0", "false", "no", "n", "off", ""):
        return False
    raise ValueError(f"无法解析布尔参数：{value!r}")


class StrategyAdapter(ABC):
    """会话级策略适配器：一次拿到完整 SessionBundle，返回标准成交列表。"""

    id: str = ""
    display_name: str = ""
    version: str = ""
    default_params: dict[str, Any] = {}
    allowed_params: set[str] = set()

    def reset(self) -> None:
        """每次回测 run 开始前调用，重置跨场状态。"""

    def normalize_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        raw = dict(params or {})
        unknown = sorted(set(raw) - set(self.allowed_params))
        if unknown:
            raise ValueError(f"策略 {self.id} 不支持的参数：{unknown}")
        merged = dict(self.default_params)
        merged.update(raw)
        return self._validate_params(merged)

    def _validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        return params

    @abstractmethod
    def run_session(self, bundle: SessionBundle, params: dict[str, Any]) -> list[dict[str, Any]]:
        ...


class EventStrategy:
    """逐事件策略基类（Backtrader Strategy 思路）。

    子类实现 `on_tick(event, snapshot, portfolio, params) -> list[OrderRequest]`；
    event 为 dict（ts, slot, ask1, bid1, ask_vol, bid_vol, buy_limit, sell_limit,
    bid_eff, trade_role）；snapshot 为 `MarketSnapshot`；portfolio 为 `Portfolio`。
    """

    id: str = "event_strategy"
    version: str = "0.1"
    display_name: str = "Event Strategy"
    default_params: dict[str, Any] = {}
    allowed_params: set[str] = set()

    def reset(self) -> None:
        """每次 run 前重置跨场状态。"""

    def normalize_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        raw = dict(params or {})
        unknown = sorted(set(raw) - set(self.allowed_params))
        if unknown:
            raise ValueError(f"策略 {self.id} 不支持的参数：{unknown}")
        merged = dict(self.default_params)
        merged.update(raw)
        return self._validate_params(merged)

    def _validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        return params

    def on_session_start(self, bundle: SessionBundle, portfolio: Portfolio,
                         params: dict[str, Any]) -> None:
        pass

    @abstractmethod
    def on_tick(self, event: dict[str, Any], snapshot: Any, portfolio: Portfolio,
                params: dict[str, Any]) -> list[OrderRequest] | OrderRequest | None:
        ...

    def on_fill(self, trade: dict[str, Any], portfolio: Portfolio,
                params: dict[str, Any]) -> None:
        pass

    def on_session_end(self, bundle: SessionBundle, portfolio: Portfolio,
                       params: dict[str, Any]) -> None:
        pass
