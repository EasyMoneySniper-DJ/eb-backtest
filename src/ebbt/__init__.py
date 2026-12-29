# -*- coding: utf-8 -*-
"""ebbt — 轻量事件驱动能量块回测库（Backtrader-inspired, C++ optional acceleration）。

示例::

    from ebbt import RunConfig, run_backtest
    summary = run_backtest(RunConfig(data_dir="my_sessions", strategy="v1"))

自定义策略::

    from ebbt.strategies import EventStrategy, OrderRequest, register_event_strategy
"""
from __future__ import annotations

from ebbt.version import __version__, SCHEMA_VERSION
from ebbt.interfaces import interface_manifest
from ebbt.models import SessionBundle, SessionKey, SessionValidation, TickSeries
from ebbt.providers import (
    CompositeProvider,
    DataProvider,
    LocalJSONProvider,
    LocalPrivateProvider,
    RemoteCommonProvider,
    RemoteError,
)
from ebbt.runner import RunConfig, run_backtest
from ebbt.broker import OrderRequest, MarketSnapshot, Portfolio, SimBroker
from ebbt.strategies import (
    EventStrategy,
    StrategyAdapter,
    get_strategy,
    list_strategies,
    register_event_strategy,
    register_strategy,
)

__all__ = [
    "__version__", "SCHEMA_VERSION", "interface_manifest",
    "SessionBundle", "SessionKey", "SessionValidation", "TickSeries",
    "DataProvider", "LocalJSONProvider", "LocalPrivateProvider",
    "RemoteCommonProvider", "RemoteError", "CompositeProvider",
    "RunConfig", "run_backtest",
    "OrderRequest", "MarketSnapshot", "Portfolio", "SimBroker",
    "EventStrategy", "StrategyAdapter",
    "get_strategy", "list_strategies", "register_event_strategy", "register_strategy",
]
