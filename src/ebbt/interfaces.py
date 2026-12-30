# -*- coding: utf-8 -*-
"""Machine-readable interface inventory for ebt/AI integrations.

Run `ebbt interfaces` or call `interface_manifest()` to get the canonical list of
CLI commands, Python exports, data schemas, artifact files and exit codes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ebbt.strategies import get_strategy, list_strategies
from ebbt.version import SCHEMA_VERSION, __version__

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"
ARTIFACT_FILES = [
    "summary.json", "run_manifest.json", "report.md", "universe.csv",
    "sessions.csv", "trades.csv", "rules.csv", "monthly.csv",
    "rules_monthly.csv", "directions_monthly.csv",
    "daily.csv", "equity_curve.csv", "equity_curve.svg",
]
EXIT_CODES = {
    "0": "success",
    "1": "runtime / IO / validation failure",
    "2": "CLI usage error (argparse)",
}


def interface_manifest() -> dict[str, Any]:
    strategies = []
    for sid in sorted(list_strategies()):
        ad = get_strategy(sid)
        strategies.append({
            "id": sid,
            "display_name": ad.display_name,
            "version": ad.version,
            "allowed_params": sorted(ad.allowed_params),
            "default_params": {k: v for k, v in sorted(ad.normalized_default().items())}
            if hasattr(ad, "normalized_default") else dict(ad.default_params or {}),
        })
    return {
        "framework": "ebbt",
        "version": __version__,
        "schema_version": SCHEMA_VERSION,
        "cli_commands": [
            "run", "validate", "compare", "show", "chart",
            "strategies", "interfaces", "build-native",
            "login", "logout", "whoami",
        ],
        "python_exports": [
            "__version__", "SCHEMA_VERSION",
            "SessionBundle", "SessionKey", "SessionValidation", "TickSeries",
            "DataProvider", "LocalJSONProvider", "LocalPrivateProvider",
            "RemoteCommonProvider", "RemoteError", "CompositeProvider",
            "RunConfig", "run_backtest", "interface_manifest",
            "OrderRequest", "MarketSnapshot", "Portfolio", "SimBroker",
            "EventStrategy", "StrategyAdapter",
            "get_strategy", "list_strategies", "register_event_strategy", "register_strategy",
        ],
        "schemas": {
            "session": "schemas/session.schema.json",
            "private": "schemas/private.schema.json",
            "manifest": "schemas/manifest.schema.json",
        },
        "schema_dir": str(SCHEMA_DIR),
        "artifacts": ARTIFACT_FILES,
        "exit_codes": EXIT_CODES,
        "custom_strategy_entrypoint": "ebbt run --strategy-module <plugin.py> --strategy <id> [--param KEY=VALUE]",
        "market_baseline_fields": [
            "market_price24", "market_volume24",
            "market_unit_edge_actual", "market_unit_edge_model",
            "market_vwap", "market_qty_mwh", "market_coverage_pct_actual",
            "market_baseline_actual", "market_baseline_model",
            "alpha_actual", "alpha_model", "alpha_unit_actual", "alpha_unit_model",
            "cumulative_alpha_actual", "cumulative_alpha_model",
        ],
        "strategies": strategies,
    }
