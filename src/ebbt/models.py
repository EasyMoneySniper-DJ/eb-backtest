# -*- coding: utf-8 -*-
"""核心数据模型：场次键 / tick 列式数组 / 场次输入 / 校验结果。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SessionKey:
    """一次能量块交易场次：组织日 -> 标的日。"""
    org_date: str
    target_date: str
    lag: int = 0


@dataclass
class TickSeries:
    """按 (ts, slot, 原始序) 全局排序的 5s 盘口事件列式数组。

    每列长度 = n_events；slot 为 0-based 时段（0..23，对应 time_code 1..24）。
    """
    n_events: int = 0
    ts: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    slot: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.int32))
    ask1: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    bid1: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    ask_vol: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    bid_vol: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    buy_limit: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    sell_limit: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    bid_eff: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.float64))
    trade_role: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.int32))

    def __post_init__(self) -> None:
        self.n_events = int(len(self.ts))
        for name in ("slot", "trade_role"):
            arr = getattr(self, name)
            if len(arr) != self.n_events:
                raise ValueError(f"TickSeries 列 {name} 长度 {len(arr)} != {self.n_events}")
        for name in ("ask1", "bid1", "ask_vol", "bid_vol", "buy_limit",
                     "sell_limit", "bid_eff"):
            arr = getattr(self, name)
            if len(arr) != self.n_events:
                raise ValueError(f"TickSeries 列 {name} 长度 {len(arr)} != {self.n_events}")


@dataclass
class SessionBundle:
    """单个场次的标准输入（数据提供方 -> 回测引擎）。

    必需：load24 / base24 / ticks / da_pred24（用于评估 Edge）；
    可选：prior24（前场能量块净持仓）、advice24（buy/sell/""）、actual_da24、
          signals24/hints24（展示用）、prior_role_vol（上一场买卖量，用于反向总量约束）。
    `session_start` / `session_end` 为空时使用首笔 tick 作为开盘基准且不设上界。
    """
    key: SessionKey
    session_start: str = ""
    session_end: str = ""
    load24: list[float] = field(default_factory=lambda: [0.0] * 24)
    base24: list[float] = field(default_factory=lambda: [0.0] * 24)
    prior24: list[float] = field(default_factory=lambda: [0.0] * 24)
    da_pred24: list[float | None] = field(default_factory=lambda: [None] * 24)
    advice24: list[str] = field(default_factory=lambda: [""] * 24)
    actual_da24: list[float | None] = field(default_factory=lambda: [None] * 24)
    actual_load24: list[float | None] = field(default_factory=lambda: [None] * 24)
    signals24: list[str] = field(default_factory=lambda: [""] * 24)
    hints24: list[str] = field(default_factory=lambda: [""] * 24)
    prior_role_vol: dict[str, float] = field(default_factory=lambda: {"1": 0.0, "2": 0.0})
    # 同一标的日此前场次各时点 R1 累计买入量（MWh）；T1+T2 合计固定 30MWh 封顶
    prior_r1_used: dict[int, float] = field(default_factory=dict)
    # 可选：标的日全市场每小时总成交量（MWh）/成交量加权均价（元/MWh）
    # 标准口径为目标日全市场合并曲线（同一标的日 T1/T2 共享一份），用于市场基准 alpha。
    market_price24: list[float | None] = field(default_factory=lambda: [None] * 24)
    market_volume24: list[float | None] = field(default_factory=lambda: [None] * 24)
    ticks: TickSeries = field(default_factory=TickSeries)
    meta: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def tick_count(self) -> int:
        return self.ticks.n_events


@dataclass
class SessionValidation:
    """数据提供方对单个场次的就绪度/前视检查结果。"""
    key: SessionKey
    status: str = "usable"       # usable / skipped
    skip_reason: str = ""
    has_ticks: bool = False
    has_load24: bool = False
    has_base24: bool = False
    has_da_pred: bool = False
    has_actual_da: bool = False
    signal_as_of: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        return {
            "org_date": self.key.org_date,
            "target_date": self.key.target_date,
            "lag": self.key.lag,
            "status": self.status,
            "skip_reason": self.skip_reason,
            "has_ticks": self.has_ticks,
            "has_load24": self.has_load24,
            "has_base24": self.has_base24,
            "has_da_pred": self.has_da_pred,
            "has_actual_da": self.has_actual_da,
            "signal_as_of": self.signal_as_of,
        }
