# -*- coding: utf-8 -*-
"""策略注册表：内置参考 V1；用户可注册会话级 StrategyAdapter 或逐 tick EventStrategy。"""
from __future__ import annotations

from typing import Any

from ebbt.engine import EventStrategyAdapter
from ebbt.strategies.base import EventStrategy, StrategyAdapter
from ebbt.strategies.v1 import V1StrategyAdapter

_REGISTRY: dict[str, type[StrategyAdapter]] = {
    V1StrategyAdapter.id: V1StrategyAdapter,
}


def register_strategy(strategy_id: str, adapter_cls: type[StrategyAdapter]) -> None:
    """注册自定义会话级策略类（无参构造，需实现 StrategyAdapter）。"""
    if not isinstance(adapter_cls, type) or not issubclass(adapter_cls, StrategyAdapter):
        raise TypeError("adapter_cls 必须是 StrategyAdapter 子类")
    _REGISTRY[str(strategy_id)] = adapter_cls


def register_event_strategy(strategy: EventStrategy, strategy_id: str | None = None,
                            display_name: str | None = None) -> EventStrategyAdapter:
    """把 EventStrategy 实例注册到 registry（可用 id 或显式 strategy_id）。"""
    adapter = EventStrategyAdapter(strategy, strategy_id=strategy_id, display_name=display_name)
    _REGISTRY[adapter.id] = lambda _a=adapter: _a
    return adapter


def list_strategies() -> list[str]:
    return sorted(_REGISTRY)


def get_strategy(strategy_id: str) -> StrategyAdapter:
    if strategy_id not in _REGISTRY:
        raise ValueError(f"未知策略 {strategy_id!r}（可选：{', '.join(list_strategies())}）")
    factory = _REGISTRY[strategy_id]
    return factory()


__all__ = ["EventStrategy", "StrategyAdapter", "EventStrategyAdapter",
           "V1StrategyAdapter", "register_strategy", "register_event_strategy",
           "get_strategy", "list_strategies"]
