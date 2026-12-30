# Changelog

## v0.2.5 (2026-12-30)

- Backtest multi-session prior state is now simulated, never mixed with actual/external fills:
  - for the first session of a target day, `SessionBundle.prior24` / `prior_role_vol` / `prior_r1_used`
    can be supplied by the provider as the starting state (defaults zero);
  - for subsequent sessions of the same target day (e.g. T1 -> T2), the runner automatically
    injects the previous simulated session's per-slot net position (`prior24`), previous session
    buy/sell volumes (`prior_role_vol`) and cumulative R1 bought volume (`prior_r1_used`);
  - all slot bookkeeping uses `time_code - 1` (0-based) for consistency.
- Added regression test `test_multi_session_simulated_prior_carry`.

## v0.2.4 (2026-12-30)

- Simplified market baseline/alpha to **one alpha only** (unit return, yuan/MWh, denominator
  strategy daily traded volume `Q_strat`):
  - market baseline daily unit return: `market_unit_edge = Σ_h Q_mkt_h(DA_h−P_mkt_h)/Σ_h Q_mkt_h`;
  - strategy daily unit return: `strategy_unit_edge = daily strategy edge / turnover_mwh`;
  - `alpha = strategy_unit_edge − market_unit_edge` (元/MWh); daily `alpha` stored in
    `daily.csv`, period `alpha` = volume-weighted average in `summary.json` / `stability`.
  - removed duplicate model-alpha, amount-alpha, cumulative-alpha and scaled baseline fields;
    actual DA (`actual_da24`) is the single reference.
- Reports/show/compare only expose the single alpha definition; optional market fields unchanged.

## v0.2.3 (2026-12-29)

- Added market-baseline relative alpha (target-day aggregation, denominator `Q_strat`):
  - optional standard fields `market_price24` (all-market volume-weighted average price per
    hour for the target day, all sessions merged) and `market_volume24` (all-market total
    traded volume per hour for the target day);
  - `market_unit_edge = Σ_h Q_mkt_h × (DA_h − P_mkt_h) / Σ_h Q_mkt_h`;
  - daily `alpha_actual = strategy_edge_actual − market_unit_edge_actual × turnover_mwh`
    (same for model using `da_pred24`), `alpha_unit_actual = alpha_actual / turnover_mwh`;
  - summary/daily/report/CSV/compare/show now include market baseline, alpha totals,
    alpha per MWh, alpha win rate, coverage percentage and cumulative alpha;
  - optional fields also supported in private JSON for remote common-data mode.
- Version bumps to `0.2.3` (schema_version remains `"1.0"`, optional additive fields).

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
