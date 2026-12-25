# -*- coding: utf-8 -*-
from ebbt.metrics import aggregate


def _t(**kw):
    base = {
        "org_date": "2026-12-21", "target_date": "2026-12-24", "action": "buy",
        "rule": "R1", "amount_mwh": 2.0, "edge_vs_da": 10.0, "edge_vs_actual_da": 4.0,
    }
    base.update(kw)
    return base


def test_aggregate_overall_and_breakdowns():
    trades = [
        _t(rule="R1", action="buy", amount_mwh=2.0, edge_vs_da=10.0, edge_vs_actual_da=4.0),
        _t(rule="R2", action="sell", target_date="2026-12-25", amount_mwh=1.0,
           edge_vs_da=-2.0, edge_vs_actual_da=-3.0),
        _t(rule="R3", action="sell", target_date="2027-01-02", amount_mwh=3.0,
           edge_vs_da=9.0, edge_vs_actual_da=""),
    ]
    sessions = [
        {"org_date": "2026-12-21", "target_date": "2026-12-24", "has_actual_da": True},
        {"org_date": "2026-12-22", "target_date": "2026-12-25", "has_actual_da": True},
        {"org_date": "2026-12-30", "target_date": "2027-01-02", "has_actual_da": False},
    ]
    agg = aggregate(trades, sessions)
    assert agg["sessions_tested"] == 3 and agg["actual_sessions"] == 2
    assert agg["orders"] == 3 and agg["turnover_mwh"] == 6.0
    assert agg["edge_vs_da"] == 17.0
    assert agg["actual_orders"] == 2 and agg["edge_vs_actual"] == 1.0
    assert agg["win_rate_actual"] == 0.5
    rules = {r["rule"]: r for r in agg["rule_summary"]}
    assert rules["R1"]["orders"] == 1 and rules["R3"]["actual_orders"] == 0
    months = {m["month"]: m for m in agg["monthly"]}
    assert months["2026-12"]["orders"] == 2 and months["2027-01"]["actual_orders"] == 0
    assert len(agg["rules_monthly"]) == 3
    assert any(r["month"] == "2026-12" and r["action"] == "sell" for r in agg["directions_monthly"])
