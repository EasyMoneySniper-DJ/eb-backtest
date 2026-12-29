# -*- coding: utf-8 -*-
"""内置参考策略 V1（R1–R8 能量块量化规则）。

默认参数与内部实盘策略一致：
  R5 反向阈值 5 元/MWh；R7 买1折价要求 0；中性 R7/R8 与反向 R5 在 10–15 点不生效；
  R3 启用；分批补单；盘口量/额度约束开启。
"""
from __future__ import annotations

from typing import Any

from ebbt.strategies.base import StrategyAdapter, as_bool
from ebbt.utils import parse_hour_set
from ebbt.version import __version__
from ebbt import v1_engine


class V1StrategyAdapter(StrategyAdapter):
    id = "v1"
    display_name = "Energy Block V1 (R1–R8 reference strategy)"
    version = f"{__version__}+v1"

    def __init__(self) -> None:
        super().__init__()
        self.default_params: dict[str, Any] = {
            "r5_threshold": 5.0,
            "r7_bid_discount": 0.0,
            "neutral_skip_hours": "10-15",
            "r5_skip_hours": "10-15",
            "skip_trade_hours": "none",
            "max_spread_abs": 0.0,
            "max_spread_pct": 0.0,
            "disabled_rules": [],
            "depth_cap": True,
            "allow_refill": True,
            "open_cooldown_sec": 120,
            "order_gap_sec": 10,
            "strong_buy_amount": 30.0,
        }
        self.allowed_params = set(self.default_params)

    def _validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        out = dict(params)
        for key in ("r5_threshold", "r7_bid_discount", "strong_buy_amount",
                    "max_spread_abs", "max_spread_pct"):
            out[key] = float(out[key])
        for key in ("open_cooldown_sec", "order_gap_sec"):
            out[key] = int(float(out[key]))
        if out["r5_threshold"] < 0 or out["r7_bid_discount"] < 0:
            raise ValueError("r5_threshold / r7_bid_discount 不能为负")
        if out["max_spread_abs"] < 0 or out["max_spread_pct"] < 0:
            raise ValueError("max_spread_abs / max_spread_pct 不能为负")
        out["depth_cap"] = as_bool(out["depth_cap"])
        out["allow_refill"] = as_bool(out["allow_refill"])
        out["neutral_skip_hours"] = parse_hour_set(out["neutral_skip_hours"])
        out["r5_skip_hours"] = parse_hour_set(out["r5_skip_hours"])
        out["skip_trade_hours"] = parse_hour_set(out["skip_trade_hours"], default="none")
        raw_disabled = out.get("disabled_rules") or []
        if isinstance(raw_disabled, str):
            raw_disabled = [x for x in raw_disabled.replace("，", ",").split(",") if x.strip()]
        rules: list[str] = []
        for x in raw_disabled:
            text = str(x).strip().upper()
            if not text:
                continue
            if not text.startswith("R"):
                text = "R" + text
            if text not in {f"R{i}" for i in range(1, 9)}:
                raise ValueError(f"disabled_rules 含非法规则：{x!r}")
            if text not in rules:
                rules.append(text)
        out["disabled_rules"] = rules
        return out

    def run_session(self, bundle: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
        trades = v1_engine.run_v1_session(bundle, params)
        out = []
        for tr in trades:
            item = dict(tr)
            item.setdefault("strategy_id", self.id)
            item.setdefault("strategy_version", self.version)
            out.append(item)
        return out
