# -*- coding: utf-8 -*-
"""Custom factor strategy plugin via --strategy-module (documented in AI_GUIDE)."""
from __future__ import annotations

from make_synthetic_dataset import make_synthetic_dataset


PLUGIN = '''
from ebbt import OrderRequest
from ebbt.strategies import EventStrategy, register_event_strategy

class DemoFactor(EventStrategy):
    id = "demo_factor"
    display_name = "demo factor"
    version = "0.1"
    default_params = {
        "buy_threshold": 0.0, "sell_threshold": 0.0, "order_amount": 1.0,
        "depth_cap": True, "open_cooldown_sec": 0, "min_order_gap_sec": 0,
    }
    allowed_params = set(default_params)

    def reset(self):
        pass

    def on_tick(self, event, snapshot, portfolio, params):
        bv = float(event["bid_vol"]); av = float(event["ask_vol"])
        f = (bv - av) / (bv + av) if (bv + av) > 0 else 0.0
        if f >= float(params["buy_threshold"]):
            return OrderRequest(slot=int(event["slot"]), action="buy",
                                amount=float(params["order_amount"]),
                                rule="F_BUY", reason=f"factor={f:.3f}")
        if f <= float(params["sell_threshold"]):
            return OrderRequest(slot=int(event["slot"]), action="sell",
                                amount=float(params["order_amount"]),
                                rule="F_SELL", reason=f"factor={f:.3f}")
        return None

register_event_strategy(DemoFactor())
'''


def test_cli_custom_factor_plugin(tmp_path):
    from ebbt.cli import main
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=2)
    plugin = tmp_path / "my_factor.py"
    plugin.write_text(PLUGIN, encoding="utf-8")
    out = tmp_path / "run"
    rc = main(["run", "--data-dir", str(data), "--strategy", "demo_factor",
               "--strategy-module", str(plugin), "--param", "buy_threshold=0.1",
               "--param", "sell_threshold=-0.1", "--out-dir", str(out), "--quiet"])
    assert rc == 0
    import json
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["strategy_id"] == "demo_factor"
    assert summary["total_orders"] > 0
