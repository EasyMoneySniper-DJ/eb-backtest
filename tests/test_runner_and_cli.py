# -*- coding: utf-8 -*-
import json
from pathlib import Path

from make_synthetic_dataset import make_synthetic_dataset
from ebbt import OrderRequest, RunConfig, run_backtest
from ebbt.strategies import EventStrategy, register_event_strategy


class _DemoBuy(EventStrategy):
    id = "demo_buy"
    default_params = {"depth_cap": True, "open_cooldown_sec": 0, "min_order_gap_sec": 10}
    allowed_params = set(default_params)

    def on_tick(self, event, snapshot, portfolio, params):
        return OrderRequest(slot=int(event["slot"]), action="buy", amount=1.0,
                            rule="DEMO", reason="demo buy")


def test_runner_artifacts_and_compare(tmp_path):
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=3)
    out = tmp_path / "run_v1"
    summary = run_backtest(RunConfig(
        data_dir=data, strategy="v1", out_dir=out,
        params={"r5_threshold": 10, "r7_bid_discount": 5},
    ), verbose=False)
    assert summary["sessions_tested"] == 3
    assert summary["total_orders"] > 0
    assert summary["strategy_id"] == "v1"
    for name in ["summary.json", "run_manifest.json", "report.md", "universe.csv",
                 "sessions.csv", "trades.csv", "rules.csv", "monthly.csv",
                 "rules_monthly.csv", "directions_monthly.csv"]:
        assert (out / name).is_file(), name
    manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["framework"] == "ebbt"
    assert manifest["params_effective"]["r5_threshold"] == 10.0
    assert "reproduce_command" in manifest
    assert "summary.json" in manifest["artifacts"]

    # 自定义 EventStrategy 注册 + 运行
    register_event_strategy(_DemoBuy())
    out2 = tmp_path / "run_demo"
    s2 = run_backtest(RunConfig(data_dir=data, strategy="demo_buy", out_dir=out2), verbose=False)
    assert s2["total_orders"] > 0 and s2["strategy_id"] == "demo_buy"

    # CLI compare 无差异（同一目录 vs 自身）
    from ebbt.cli import main
    from ebbt.report import compare_runs, comparison_markdown
    comp = compare_runs(out, out)
    assert all(r["delta"] == 0 for r in comp["overall"])
    md = comparison_markdown(comp)
    assert "回测对比" in md and "分规则" in md


def test_cli_validate_run_compare(tmp_path, capsys):
    data = tmp_path / "data"
    make_synthetic_dataset(data, count=2)
    out = tmp_path / "cli_run"
    from ebbt.cli import main
    rc = main(["validate", "--data-dir", str(data)])
    assert rc == 0
    val = json.loads(capsys.readouterr().out)
    assert val["usable"] == 2 and val["skipped"] == 0
    rc = main(["run", "--data-dir", str(data), "--strategy", "v1",
               "--out-dir", str(out), "--quiet"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sessions_tested"] == 2 and payload["total_orders"] > 0
    rc = main(["compare", "--a", str(out), "--b", str(out), "--json"])
    assert rc == 0
    comp = json.loads(capsys.readouterr().out)
    assert comp["generated_at"]
