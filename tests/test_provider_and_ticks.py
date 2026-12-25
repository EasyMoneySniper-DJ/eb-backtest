# -*- coding: utf-8 -*-
import json
from pathlib import Path

from make_synthetic_dataset import make_synthetic_dataset, make_session_doc
from ebbt import LocalJSONProvider
from ebbt.ticks import normalize_ticks


def test_local_provider_validate_load_and_lookahead(tmp_path):
    make_synthetic_dataset(tmp_path, count=2)
    provider = LocalJSONProvider(tmp_path)
    keys = provider.list_sessions()
    assert len(keys) == 2
    for k in keys:
        val = provider.validate_session(k)
        assert val.status == "usable", val.skip_reason
        bundle = provider.load_session(k)
        assert bundle.tick_count > 0
        assert len(bundle.load24) == 24 and len(bundle.base24) == 24
        # 事件必须全局按 (ts, slot) 有序
        ts = bundle.ticks.ts.tolist()
        assert ts == sorted(ts)

    # 前视：as_of > 组织日 → 被 fail-closed 剔除
    p = tmp_path / "sessions" / f"{keys[0].org_date}__{keys[0].target_date}.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["meta"]["as_of"] = "2099-01-01"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    provider2 = LocalJSONProvider(tmp_path)
    val_bad = provider2.validate_session(keys[0])
    assert val_bad.status == "skipped" and val_bad.skip_reason.startswith("信号存在前视")

    # 缺底仓 → skipped
    p2 = tmp_path / "sessions" / f"{keys[1].org_date}__{keys[1].target_date}.json"
    doc2 = json.loads(p2.read_text(encoding="utf-8"))
    doc2.pop("base24")
    p2.write_text(json.dumps(doc2, ensure_ascii=False), encoding="utf-8")
    provider3 = LocalJSONProvider(tmp_path)
    val2 = provider3.validate_session(keys[1])
    assert val2.status == "skipped" and "base24" in val2.skip_reason


def test_ticks_normalize_aliases_and_hours():
    # 平铺 tick：乱序 + 别名 + 0-based slot
    ticks = [
        {"ts": 100.0, "slot": 1, "sale_price1": 400.0, "buy_price1": 399.0,
         "sale_amount1": 2.0, "buy_amount1": 3.0, "buyEnergyLimit": 5.0,
         "sellEnergyLimit": 6.0, "bidEffectiveNum": 1, "tradeRole": "1"},
        {"ts": 90.0, "slot": 0, "ask1": 390.0, "bid1": 389.0, "ask1_vol": 1.0,
         "bid1_vol": 1.5, "buy_limit": 4.0, "sell_limit": 4.5, "bid_eff": 0},
    ]
    ts = normalize_ticks({"ticks": ticks})
    assert ts.n_events == 2
    assert ts.ts.tolist() == [90.0, 100.0]
    assert ts.slot.tolist() == [0, 1]
    assert ts.ask1.tolist() == [390.0, 400.0]
    assert ts.bid1.tolist() == [389.0, 399.0]
    assert ts.bid_eff.tolist() == [0.0, 1.0]
    assert ts.trade_role.tolist() == [0, 1]
    assert ts.ask_vol.tolist() == [1.0, 2.0]
    # hours 结构：hour 0-based，time_code 走 tick 内字段；无字段默认 0/1
    h = normalize_ticks({"hours": [{"hour": 2, "ticks": [
        {"ts": 10.0, "time_code": 3, "ask1": 300.0, "bid1": 299.0}]}]})
    assert h.n_events == 1 and h.slot[0] == 2
