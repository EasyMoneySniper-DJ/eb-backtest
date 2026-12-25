# -*- coding: utf-8 -*-
"""自定义逐 tick 策略示例（EventStrategy + SimBroker）。

规则演示：某时点卖1价低于日前预测价 dip 元时，买入 1.0 MWh（每场每时点最多一次）。
运行：
    python packages/ebbt/examples/make_synthetic_dataset.py /tmp/ebbt_data
    PYTHONPATH=packages/ebbt/src python packages/ebbt/examples/custom_strategy.py /tmp/ebbt_data
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

try:
    import ebbt  # noqa: F401
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ebbt import OrderRequest, RunConfig, run_backtest
from ebbt.strategies import EventStrategy, register_event_strategy


class DipBuyStrategy(EventStrategy):
    id = "dip_buy_demo"
    display_name = "Demo: buy 1 MWh when ask1 <= da_pred - dip"
    version = "0.1"
    default_params = {"dip": 3.0, "order_amount": 1.0, "depth_cap": True}
    allowed_params = {"dip", "order_amount", "depth_cap", "open_cooldown_sec", "min_order_gap_sec"}

    def reset(self) -> None:
        self._done: set[int] = set()
        self._da: list[Any] = []

    def on_session_start(self, bundle: Any, portfolio: Any, params: dict[str, Any]) -> None:
        self._done = set()
        self._da = list(bundle.da_pred24)

    def on_tick(self, event: dict[str, Any], snapshot: Any, portfolio: Any,
                params: dict[str, Any]) -> OrderRequest | None:
        slot = int(event["slot"])
        if slot in self._done:
            return None
        da = self._da[slot] if slot < len(self._da) else None
        if da is None:
            return None
        ask = float(event["ask1"])
        if ask > 0 and ask <= float(da) - float(params["dip"]):
            self._done.add(slot)
            return OrderRequest(slot=slot, action="buy",
                                amount=float(params["order_amount"]),
                                rule="DEMO",
                                reason=f"ask1 {ask:.1f} <= da_pred {float(da):.1f} - {float(params['dip']):g}")
        return None


if __name__ == "__main__":
    data_dir = sys.argv[1] if len(sys.argv) > 1 else "synthetic_data"
    register_event_strategy(DipBuyStrategy())
    summary = run_backtest(RunConfig(data_dir=data_dir, strategy="dip_buy_demo"))
    print("orders:", summary["total_orders"], "trades:", summary["total_turnover_mwh"], "MWh")
