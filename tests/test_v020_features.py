# -*- coding: utf-8 -*-
"""v0.2.0: 最新 V1 规则同步、日稳定性/权益产物与终端/图形展示。"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from make_synthetic_dataset import make_session_doc, make_synthetic_dataset
from ebbt import SessionBundle, SessionKey, TickSeries, run_backtest, RunConfig, v1_engine
from ebbt.ticks import normalize_ticks

BJT = timezone(timedelta(hours=8))


def _bundle(doc: dict) -> SessionBundle:
    key = SessionKey(doc["org_date"], doc["target_date"], 1)
    return SessionBundle(
        key=key,
        session_start=doc["session_start"], session_end=doc["session_end"],
        load24=doc["load24"], base24=doc["base24"], prior24=doc["prior24"],
        da_pred24=doc["da_pred24"], advice24=doc["advice24"],
        actual_da24=doc["actual_da24"], signals24=doc["signals24"],
        hints24=doc["hints24"], prior_role_vol=doc["prior_role_vol"],
        ticks=normalize_ticks({"ticks": doc["ticks"]}),
    )


def _one_tick_bundle(advice: str, ask: float, bid: float, *, da: float = 400.0,
                     load: float = 10.0, base: float = 6.0) -> SessionBundle:
    org = "2026-12-21"
    ts = datetime(2026, 12, 21, 14, 0, 0, tzinfo=BJT).timestamp()
    doc = {
        "org_date": org, "target_date": "2026-12-24",
        "session_start": "14:00", "session_end": "16:00",
        "load24": [load] * 24, "base24": [base] * 24, "prior24": [0.0] * 24,
        "da_pred24": [da] * 24, "advice24": [advice] * 24,
        "actual_da24": [da] * 24, "signals24": [""] * 24, "hints24": [""] * 24,
        "prior_role_vol": {"1": 0.0, "2": 0.0},
        "ticks": [{
            "ts": ts, "time_code": 1, "ask1": ask, "bid1": bid,
            "ask1_vol": 50.0, "bid1_vol": 50.0,
            "buy_limit": 100.0, "sell_limit": 100.0, "bid_eff": 1, "trade_role": "",
        }],
    }
    return _bundle(doc)


def _run_both(bundle: SessionBundle, params: dict) -> list[dict]:
    py = v1_engine.run_v1_session_py(bundle, params)
    from ebbt import native
    if native.available():
        nt = native.run_v1_session(bundle, params)
        assert nt == py
    return py


def _params(**kwargs) -> dict:
    base = {
        "r5_threshold": 5.0, "r7_bid_discount": 0.0,
        "neutral_skip_hours": set(), "r5_skip_hours": set(),
        "skip_trade_hours": set(), "disabled_rules": [],
        "depth_cap": False, "allow_refill": True,
        "open_cooldown_sec": 0, "order_gap_sec": 0,
        "strong_buy_amount": 30.0, "max_spread_abs": 0.0, "max_spread_pct": 0.0,
    }
    base.update(kwargs)
    return base


def test_v1_r1_fixed_30_and_prior_cap():
    b = _one_tick_bundle("buy", 360.0, 359.0, da=400.0, load=12.0, base=6.0)
    trades = _run_both(b, _params())
    assert trades and trades[0]["rule"] == "R1"
    assert trades[0]["amount_mwh"] == 30.0  # 允许超买，不再被 load-total 截断
    b2 = _one_tick_bundle("buy", 360.0, 359.0, da=400.0, load=12.0, base=6.0)
    b2.prior_r1_used = {0: 20.0}
    trades2 = _run_both(b2, _params())
    assert trades2 and trades2[0]["amount_mwh"] == 10.0
    b3 = _one_tick_bundle("buy", 360.0, 359.0, da=400.0, load=12.0, base=6.0)
    b3.prior_r1_used = {0: 30.0}
    assert _run_both(b3, _params()) == []


def test_v1_r5_uses_executable_edge():
    # 建议买：卖出看买1，bid1-da=12 >= 10 触发 R5 卖出（ask1-da 仅 8）
    b = _one_tick_bundle("buy", 408.0, 412.0, da=400.0, load=12.0, base=10.0)
    trades = _run_both(b, _params(r5_threshold=10.0))
    assert trades and trades[0]["rule"] == "R5" and trades[0]["action"] == "sell"
    # 建议卖：买入看卖1，ask1-da=-12 <= -10 触发 R5 买入（bid1-da 仅 -8）
    b2 = _one_tick_bundle("sell", 388.0, 392.0, da=400.0, load=10.0, base=0.0)
    trades2 = _run_both(b2, _params(r5_threshold=10.0))
    assert trades2 and trades2[0]["rule"] == "R5" and trades2[0]["action"] == "buy"


def test_v1_r7_r8_thresholds_aligned():
    # 中性便宜 15 元 -> 新分档 10~20 为 90% 仓位（旧版为 110%）
    b = _one_tick_bundle("", 385.0, 384.0, da=400.0, load=10.0, base=0.0)
    trades = _run_both(b, _params())
    assert trades and trades[0]["rule"] == "R7"
    assert trades[0]["amount_mwh"] == pytest.approx(9.0)
    # 中性偏贵 15 元 -> 新分档 10~20 为 40% 仓位（旧版为 25%）
    b2 = _one_tick_bundle("", 416.0, 415.0, da=400.0, load=10.0, base=10.0)
    trades2 = _run_both(b2, _params())
    assert trades2 and trades2[0]["rule"] == "R8"
    assert trades2[0]["amount_mwh"] == pytest.approx(6.0)


def test_v1_skip_and_spread_protection():
    b = _one_tick_bundle("buy", 360.0, 359.0, da=400.0, load=12.0, base=6.0)
    assert _run_both(b, _params(skip_trade_hours={1})) == []
    b2 = _one_tick_bundle("buy", 380.0, 370.0, da=400.0, load=12.0, base=6.0)
    # 盘口价差 10 元 > max_spread_abs=5 -> 保护跳过
    assert _run_both(b2, _params(max_spread_abs=5.0)) == []


def test_runner_shares_r1_cap_across_same_target(tmp_path):
    data = tmp_path / "data"
    (data / "sessions").mkdir(parents=True)
    for org in ("2026-12-21", "2026-12-22"):
        doc = make_session_doc(org, "2026-12-24", seed=1)
        da = 400.0
        doc["da_pred24"] = [da] * 24
        doc["advice24"] = ["buy"] + [""] * 23
        doc["load24"] = [12.0] * 24
        doc["base24"] = [6.0] * 24
        ts = datetime(2026, 12, int(org[-2:]), 14, 0, 0, tzinfo=BJT).timestamp()
        doc["ticks"] = [{
            "ts": ts, "time_code": 1, "ask1": 360.0, "bid1": 359.0,
            "ask1_vol": 100.0, "bid1_vol": 100.0,
            "buy_limit": 100.0, "sell_limit": 100.0, "bid_eff": 1, "trade_role": "",
        }]
        (data / "sessions" / f"{org}__2026-12-24.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "run"
    summary = run_backtest(RunConfig(
        data_dir=data, strategy="v1", out_dir=out,
        params={"depth_cap": False, "open_cooldown_sec": 0, "order_gap_sec": 0,
                "neutral_skip_hours": "none", "r5_skip_hours": "none"},
    ), verbose=False)
    import csv
    with (out / "trades.csv").open(encoding="utf-8-sig") as fh:
        trades = list(csv.DictReader(fh))
    r1 = [t for t in trades if t["rule"] == "R1"]
    assert len(r1) == 1
    assert float(r1[0]["amount_mwh"]) == pytest.approx(30.0)
    assert summary["total_orders"] >= 1


def test_daily_stability_equity_artifacts_and_show(tmp_path, capsys):
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=3)
    out = tmp_path / "run"
    summary = run_backtest(RunConfig(data_dir=data, strategy="v1", out_dir=out), verbose=False)
    assert isinstance(summary["daily"], list) and summary["daily"]
    assert summary["stability"]["days"] >= 1
    for name in ("daily.csv", "equity_curve.csv", "equity_curve.svg"):
        assert (out / name).is_file(), name
    manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert "daily.csv" in manifest["artifacts"] and "equity_curve.svg" in manifest["artifacts"]
    from ebbt.cli import main
    assert main(["show", "--dir", str(out)]) == 0
    txt = capsys.readouterr().out
    assert "日稳定性" in txt and "累计收益" in txt


def test_chart_html_from_provider(tmp_path):
    pytest.importorskip("plotly")
    pytest.importorskip("pandas")
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=3)
    out = tmp_path / "run"
    run_backtest(RunConfig(data_dir=data, strategy="v1", out_dir=out), verbose=False)
    from ebbt.visualize import make_chart
    p = make_chart(out, "2026-12-24", data_dir=data)
    assert p.is_file() and p.name == "chart_2026-12-24.html"
    txt = p.read_text(encoding="utf-8")
    assert "能量块回测" in txt and "2026-12-24" in txt
    # CLI chart 也走通
    from ebbt.cli import main
    p2 = tmp_path / "cli_chart.html"
    assert main(["chart", "--dir", str(out), "--target-date", "2026-12-24",
                 "--data-dir", str(data), "--out", str(p2)]) == 0
    assert p2.is_file()


def test_market_baseline_and_daily_alpha(tmp_path):
    """标的日市场基准：市场单位收益 + 策略单位收益 + alpha（分母 Q_strat）。"""
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=1)
    p = next((data / "sessions").glob("*.json"))
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["market_price24"] = [390.0] * 24
    doc["market_volume24"] = [1000.0] * 24
    doc["actual_da24"] = [410.0] * 24
    doc["da_pred24"] = [400.0] * 24
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    from ebbt import LocalJSONProvider, RunConfig, run_backtest
    prov = LocalJSONProvider(data)
    key = prov.list_sessions()[0]
    bundle = prov.load_session(key)
    assert bundle.market_price24[0] == 390.0
    assert bundle.market_volume24[0] == 1000.0
    out = tmp_path / "run"
    summary = run_backtest(RunConfig(data_dir=data, strategy="v1", out_dir=out), verbose=False)
    day = summary["daily"][0]
    q = day["turnover_mwh"]
    assert day["market_vwap"] == 390.0
    assert day["market_unit_edge"] == pytest.approx(20.0)
    assert day["market_coverage_pct"] == pytest.approx(100.0)
    assert day["strategy_unit_edge"] == pytest.approx(day["edge_vs_actual"] / q, abs=0.001)
    exp_alpha = day["strategy_unit_edge"] - day["market_unit_edge"]
    assert day["alpha"] == pytest.approx(exp_alpha, abs=0.001)
    assert summary["alpha"] == pytest.approx(day["alpha"], abs=0.001)
    assert summary["alpha_win_rate"] in (0.0, 1.0)
    assert summary["alpha_days"] == 1
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "相对市场 alpha" in md
    csv_txt = (out / "daily.csv").read_text(encoding="utf-8-sig")
    assert "alpha" in csv_txt and "market_unit_edge" in csv_txt


def test_market_baseline_absent_is_graceful(tmp_path):
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=1)
    out = tmp_path / "run"
    summary = run_backtest(RunConfig(data_dir=data, out_dir=out), verbose=False)
    day = summary["daily"][0]
    assert day["alpha"] is None and day["market_unit_edge"] is None
    assert summary["alpha_days"] == 0
    assert summary["market_coverage_pct"] is None


_SEEN_PRIOR = []


def test_multi_session_simulated_prior_carry(tmp_path):
    """Same target day: T2 must inherit T1 simulated net position/role volumes (no external actual fills)."""
    from ebbt import RunConfig, run_backtest
    from ebbt.strategies import StrategyAdapter, register_strategy

    class PriorRecorder(StrategyAdapter):
        id = "prior_recorder_test"
        display_name = "prior recorder"
        version = "0.1"
        default_params = {}
        allowed_params = set()

        def run_session(self, bundle, params):
            _SEEN_PRIOR.append((bundle.key.org_date, bundle.key.target_date,
                                list(bundle.prior24), dict(bundle.prior_role_vol)))
            if bundle.key.org_date == "2026-12-21":
                return [{
                    "hour": 0, "time_code": "1", "action": "buy", "amount_mwh": 5.0,
                    "rule": "T", "ts": 1.0, "exec_px": 400.0, "da_pred": 410.0,
                    "actual_da": 410.0, "edge_vs_da": 50.0, "edge_vs_actual_da": 50.0,
                }]
            return []

    _SEEN_PRIOR.clear()
    register_strategy("prior_recorder_test", PriorRecorder)
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=2)  # 12-21/12-24 and 12-22/12-24（T1/T2 同标的日）
    run_backtest(RunConfig(data_dir=data, strategy="prior_recorder_test",
                           out_dir=tmp_path / "run"), verbose=False)
    rows = {(o, t): (pos, role) for o, t, pos, role in _SEEN_PRIOR}
    assert rows[("2026-12-21", "2026-12-24")][0][0] == 0.0
    pos_t2, role_t2 = rows[("2026-12-22", "2026-12-24")]
    assert pos_t2[0] == pytest.approx(5.0)
    assert role_t2 == {"1": 5.0, "2": 0.0}
