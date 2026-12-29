# Changelog

## v0.2.2 (2026-12-29)

- Added first-class custom factor strategy plugin support: `ebbt run --strategy-module <file.py> --strategy <id>` loads `EventStrategy` / `StrategyAdapter` definitions registered in an external Python file; factor thresholds and order sizes are ordinary `--param` values.
- Added `AI_GUIDE.md` sections for:
  - custom factor calculation + threshold buy/sell workflow (with a minimal `EventStrategy` template and AI prompt);
  - minimum data required for local full-data mode vs remote-common-data mode (explicitly excluding cloud-fetchable public data), including which fields are needed for validation, actual orders, actual-settlement metrics, T2 prior info and lookahead checks.
- Added/updated `INTERFACES.md` and `ebbt interfaces` (`custom_strategy_entrypoint`) to document the plugin interface.

## v0.2.1 (2026-12-29)

- Formalized standard interfaces: added `INTERFACES.md` (canonical contract for data,
  Python provider/strategy APIs, CLI, artifacts, remote endpoints) and machine-readable
  `ebbt interfaces` command (`ebbt.interface_manifest()`).
- Added JSON Schema contracts under `ebbt/schemas/` (`session.schema.json`,
  `private.schema.json`, `manifest.schema.json`), shipped inside the wheel.
- Added `SCHEMA_VERSION = "1.0"`; `LocalJSONProvider` rejects unsupported
  `schema_version` fail-closed, and `summary.json` / `run_manifest.json` now record
  `schema_version`.
- Marked `DataProvider` as `runtime_checkable` protocol.
- Added non-coder-friendly `AI_GUIDE.md` (Chinese): copy-paste prompt + step-by-step
  install/validate/run/show/chart/compare workflow for handing the repo to an AI agent.

## v0.2.0 (2026-12-29)

- Synced the built-in V1 reference strategy with the latest internal event engine:
  - R1: fixed 30 MWh per slot, allows overbuy, T1/T2 sessions of the same target day share the per-slot 30 MWh cap via `SessionBundle.prior_r1_used`;
  - R5: reverse-spread check uses executable edges (`bid1` when selling, `ask1` when buying);
  - R7/R8: aligned tiers (`20 / 10 / 5`) with entry threshold `>= 5`;
  - added optional `skip_trade_hours`, `max_spread_abs`, `max_spread_pct` parameters;
  - C++ native core bumped to v10015 (V1 only; V2/V3 research engines stay internal).
- Added daily stability & equity analytics: `daily.csv`, `equity_curve.csv`,
  `equity_curve.svg`; `summary.json` now includes `daily` and `stability`
  (Sharpe/Sortino, max drawdown, win-day rate, profit factor, streaks).
- Added `ebbt show` terminal report and `ebbt chart` single-day Plotly HTML view
  (optional `[viz]` extras: pandas + plotly).
- Strengthened tests for V1 rule updates, native/Python parity, R1 T1/T2 shared
  cap, daily stability/equity artifacts, `show` and `chart`.

## v0.1.0 (2026-12-25)

- Initial public release: event-driven 24-slot engine, pluggable providers and
  strategies, built-in V1 reference strategy, optional C++17 native kernel,
  standard artifacts/compare CLI, remote common-data provider and bilingual docs.
