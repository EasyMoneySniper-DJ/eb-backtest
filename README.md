# ⚡ ebbt — Event-Driven Energy-Block Backtesting

[English](README.md) | [简体中文](README.zh-CN.md)

> Interface spec: [INTERFACES.md](INTERFACES.md) · AI agent guide (Chinese): [AI_GUIDE.md](AI_GUIDE.md)

[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-d97706.svg)](https://polyformproject.org/licenses/noncommercial/1.0.0)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg?logo=python&logoColor=white)](https://www.python.org/)
[![CI](https://github.com/EasyMoneySniper-DJ/eb-backtest/actions/workflows/ci.yml/badge.svg)](https://github.com/EasyMoneySniper-DJ/eb-backtest/actions/workflows/ci.yml)

> **Non-commercial use only.** This project is released under the **PolyForm
> Noncommercial License 1.0.0**. Commercial use requires a separate license. See
> [License & usage notice](#-license--usage-notice).

A lightweight, reproducible **event-driven backtesting framework for 24-slot
energy-block trading**, inspired by Backtrader's
**DataFeed → Strategy → Broker → Analyzer** architecture without adopting the
full framework. It replays 5-second order-book ticks in strict timestamp order,
supports pluggable data providers and strategies, and includes an optional
**C++17 native kernel** for the built-in V1 reference strategy—with automatic
fallback to pure Python when a compiler is unavailable.

This public repository ships only synthetic demo data and generic examples. It
does **not** include real market data, customer data, credentials, production
API tokens, or pretrained model weights.

## ✨ Highlights

- **Event-driven replay** — 24 slots of 5-second ticks are sorted globally by
  `ts` and replayed as a unified snapshot stream, avoiding time-travel artifacts
  from per-slot replay.
- **Pluggable data layer** — `DataProvider` protocol plus built-in
  `LocalJSONProvider`, `LocalPrivateProvider`, `RemoteCommonProvider`, and
  `CompositeProvider`.
- **Pluggable strategies** — session-level `StrategyAdapter` for fast/vectorized
  simulation, tick-level `EventStrategy` for custom rules, and the built-in
  `v1` reference strategy (R1–R8, parameters exposed).
- **Realistic `SimBroker`** — fills at current `ask1` / `bid1`, optional
  order-book depth and buy/sell-limit caps, 0.1 MWh quantity floor, open cooldown
  and minimum order-gap controls.
- **Leakage discipline** — sessions with signal `as_of` later than `org_date`
  are rejected/skipped fail-closed during validation.
- **Reproducible artifacts** — `summary.json`, `run_manifest.json` (requested and
  effective params, validation, artifact SHA-256, replay command), `report.md`,
  CSV details, daily stability/equity outputs (`daily.csv` / `equity_curve.csv` /
  `equity_curve.svg`).
- **Daily stability analytics** — per-target-day aggregation (T1/T2 merged),
  annualized Sharpe/Sortino, max drawdown & dates, win-day rate, profit factor,
  winning/losing streaks, and cumulative equity curve.
- **Terminal & chart views** — `ebbt show` renders stability metrics, equity
  curve (Braille) and recent/worst days in the terminal; `ebbt chart` renders a
  self-contained single-day 24-slot price + buy/sell marker HTML report.
- **A/B comparison** — `ebbt compare --a runA --b runB` reports overall, per-rule,
  and per-month deltas plus daily-stability summary metrics.
- **Relative market alpha (optional)** — if target-day market `market_price24` / `market_volume24` are supplied, daily market baseline unit edge and relative alpha (denominator strategy volume) are written to `daily.csv` / `report.md` / `summary.json`.
- **Optional C++17 native kernel** — accelerates the built-in V1 event loop;
  builds automatically on first use, or via `ebbt build-native`.
- **Optional remote common-data mode** — read-only API token access to shared
  calendar/tick/forecast data, while each company keeps its private
  load/base/actual-load data local.

> **Who is this for?** Researchers and engineers who want a clean, inspectable
> event-driven backtester for hourly energy-block strategies.
>
> **What it is not?** A production trading system, a live-order gateway, or a
> promise of real-market profitability.

## 🖼️ Architecture at a glance

```mermaid
flowchart LR
    J["Session JSON<br/>org/target dates + load24/base24/prior24<br/>da_pred24/advice24 + 5s ticks"] --> P["DataProvider<br/>LocalJSON / LocalPrivate / RemoteCommon / Composite"]
    P --> V["Validation<br/>schema · empty ticks · as_of lookahead fail-closed"]
    V --> F["DataFeed<br/>24-slot ticks sorted by ts"]
    F --> ROUTE{"Strategy"}
    ROUTE -->|built-in| V1["V1 reference strategy<br/>R1–R8 · C++17 native or Python fallback"]
    ROUTE -->|custom| EV["EventStrategy.on_tick<br/>or StrategyAdapter.run_session"]
    V1 --> B["SimBroker<br/>ask1/bid1 · depth & limit caps<br/>0.1 MWh floor · cooldown/gap"]
    EV --> B
    B --> M["Metrics / Analyzer<br/>Edge vs da_pred · Edge vs actual DA<br/>win rate · monthly / rule breakdown"]
    M --> O["Artifacts<br/>summary.json · run_manifest.json<br/>report.md · CSV details"]
```

**Session data → validation → global tick stream → strategy → simulation
broker → metrics → reproducible artifacts.**

## 🚀 Quick start

> Requirements: Python 3.10+; C++17 compiler is optional for native acceleration.

```bash
git clone https://github.com/EasyMoneySniper-DJ/eb-backtest.git
cd eb-backtest

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# Generate synthetic session data (no real business data)
python examples/make_synthetic_dataset.py demo_data

# Validate data readiness / lookahead
ebbt validate --data-dir demo_data

# Run the built-in V1 reference strategy
ebbt run --data-dir demo_data --strategy v1 --out-dir runs/v1_default

# Terminal stability report + equity curve
ebbt show --dir runs/v1_default

# Single-day 24-slot price & trade markers HTML (requires [viz] extras)
ebbt chart --dir runs/v1_default --target-date 2026-12-24 --data-dir demo_data

# Run an experiment with an overridden parameter and compare A/B
ebbt run --data-dir demo_data --strategy v1 \
  --param r5_threshold=10 --out-dir runs/v1_r5_10
ebbt compare --a runs/v1_default --b runs/v1_r5_10

# Run tests
pytest
```

Minimal Python API:

```python
from ebbt import RunConfig, run_backtest

summary = run_backtest(RunConfig(
    data_dir="demo_data",
    strategy="v1",
    start_target="2026-12-24",
    end_target="2026-12-25",
    out_dir="runs/v1_default",
    params={"r5_threshold": 10, "r7_bid_discount": 5},
))

print(summary["total_orders"], summary["total_turnover_mwh"])
print(summary["total_edge_vs_da"], summary["edge_per_mwh"])
print(summary["total_edge_vs_actual_da"], summary["edge_vs_actual_per_mwh"])
```

## 🧩 Custom tick-level strategy (`EventStrategy`)

```python
from ebbt import OrderRequest, RunConfig, run_backtest
from ebbt.strategies import EventStrategy, register_event_strategy


class DipBuy(EventStrategy):
    id = "dip_buy"
    display_name = "Demo: buy when ask1 <= da_pred - dip"
    version = "0.1"
    default_params = {"dip": 3.0, "order_amount": 1.0, "depth_cap": True}
    allowed_params = {
        "dip", "order_amount", "depth_cap",
        "open_cooldown_sec", "min_order_gap_sec",
    }

    def reset(self):
        self._done = set()
        self._da = []

    def on_session_start(self, bundle, portfolio, params):
        self._done = set()
        self._da = list(bundle.da_pred24)

    def on_tick(self, event, snapshot, portfolio, params):
        slot = int(event["slot"])
        da = self._da[slot] if slot < len(self._da) else None
        if slot in self._done or da is None:
            return None
        ask = float(event["ask1"])
        if ask > 0 and ask <= float(da) - float(params["dip"]):
            self._done.add(slot)
            return OrderRequest(
                slot=slot, action="buy",
                amount=float(params["order_amount"]),
                rule="DIP", reason="ask below forecast",
            )
        return None


register_event_strategy(DipBuy())
run_backtest(RunConfig(data_dir="demo_data", strategy="dip_buy"))
```

A complete runnable example is provided in
[`examples/custom_strategy.py`](examples/custom_strategy.py):

```bash
python examples/custom_strategy.py demo_data
```

Event-loop notes:
- Each tick updates only its own `MarketSnapshot` slot; unseen slots stay hidden
  until their first tick arrives (no lookahead).
- `on_tick` may return `None`, one `OrderRequest`, or a list of requests.
- `depth_cap=True` (default) limits each order to available `ask1_vol`/`bid1_vol`
  and `buy_limit`/`sell_limit`.
- Optional `open_cooldown_sec` and `min_order_gap_sec` enforce timing discipline.
- Callbacks: `on_session_start` / `on_tick` / `on_fill` / `on_session_end`.

## 📥 Data format (`LocalJSONProvider`)

By default, `LocalJSONProvider` scans `<data-dir>/sessions/*.json` (or
`<data-dir>/*.json` when there is no `sessions/` subdirectory). Each JSON file
describes one “organization day → target day” session:

```json
{
  "schema_version": "1.0",
  "org_date": "2026-12-21",
  "target_date": "2026-12-24",
  "session_start": "14:00",
  "session_end": "16:00",
  "load24": [12.1, "24 numbers: forecast load MWh/hour"],
  "base24": [6.0, "24 numbers: medium/long-term base position"],
  "prior24": [0.0, "optional: prior-session net energy-block position"],
  "prior_role_vol": {"1": 0.0, "2": 0.0},
  "da_pred24": [401.2, "24 numbers or null: day-ahead forecast price"],
  "actual_da24": [399.5, "optional: actual day-ahead price"],
  "advice24": ["buy", "", "sell", "..."],
  "signals24": ["low-wind discount", "..."],
  "hints24": ["...", "..."],
  "ticks": [
    {
      "ts": 1797832800,
      "time_code": 1,
      "ask1": 401.5, "bid1": 400.5,
      "ask1_vol": 4.0, "bid1_vol": 5.0,
      "buy_limit": 20.0, "sell_limit": 20.0,
      "bid_eff": 1, "trade_role": ""
    }
  ],
  "meta": {"as_of": "2026-12-21"}
}
```

| Field | Required | Description |
|---|---|---|
| `schema_version` | no | Data contract version; default `"1.0"`; unknown versions are skipped fail-closed |
| `org_date` / `target_date` | yes | Organization / target dates `YYYY-MM-DD`; filenames may also contain `org__target` |
| `load24` / `base24` | yes | 24-slot forecast load / medium-long-term base position (MWh/hour) |
| `da_pred24` | yes for `v1` | 24-slot day-ahead forecast price; `null` means no forecast for that slot; used for `edge_vs_da` |
| `ticks` / `hours` | yes | Tick list (`time_code` 1..24 or `slot` 0..23), or `hours: [{hour: 0..23, ticks: [...]}]` |
| `actual_da24` | no | Actual day-ahead price; when absent, actual-settlement metrics exclude the session |
| `advice24` | no | `"buy"` / `"sell"` / `""`; used by built-in V1 |
| `prior24` / `prior_role_vol` | no | Prior energy-block net position / prior buy and sell volumes; default 0 |
| `meta.as_of` (or top-level `as_of`) | no | Signal availability date; if later than `org_date`, the session is rejected as lookahead |
| `session_start` / `session_end` | no | Session window; when empty, uses first tick as open and no upper bound |

Tick aliases are supported: `sale_price1/salePrice1→ask1`,
`buy_price1/buyPrice1→bid1`, `sale_amount1→ask1_vol`,
`buy_amount1→bid1_vol`, `buyEnergyLimit→buy_limit`,
`sellEnergyLimit→sell_limit`, `bidEffectiveNum→bid_eff`,
`tradeRole→trade_role`. `ts` accepts epoch seconds or ISO strings (naive
timestamps are interpreted as Beijing time).

Other datasets can be integrated by implementing
`ebbt.providers.base.DataProvider` (`list_sessions` / `validate_session` /
`load_session`) without touching the engine.

## 🖥️ CLI

```bash
ebbt validate --data-dir ./demo_data
ebbt run --data-dir ./demo_data --strategy v1 --out-dir runs/v1_default
ebbt show --dir runs/v1_default
ebbt chart --dir runs/v1_default --target-date 2026-12-24 --data-dir ./demo_data
ebbt strategies
ebbt interfaces
ebbt compare --a runs/v1_default --b runs/v1_r5_10
ebbt build-native
```

Remote/login commands (optional common-data mode):

```bash
ebbt login --server https://<console-host>/console --token ebt_xxxxxxxx
ebbt whoami
ebbt logout
```

`ebbt run` supports `--start-target` / `--end-target` (target-date filters) and
`--start-org` / `--end-org` (organization-date filters), plus repeatable
`--param KEY=VALUE` overrides.


Custom factor strategy plugin (no core code change needed):

```bash
ebbt run --data-dir ./demo_data --strategy my_factor \
  --strategy-module ./my_factor.py \
  --param buy_threshold=0.5 --param sell_threshold=-0.5 \
  --out-dir runs/my_factor
```

See `AI_GUIDE.md` (Chinese) for a factor implementation template, threshold workflow and minimum data requirements.

## 📊 Built-in V1 reference strategy

The built-in `v1` strategy implements the R1–R8 event rules in
`src/ebbt/v1_engine.py` (with matching C++17 implementation in
`src/ebbt/native/core.cpp`). Default parameters:

| Parameter | Default | Description |
|---|---:|---|
| `r5_threshold` | `5.0` | R5 reverse-spread threshold (yuan/MWh) |
| `r7_bid_discount` | `0.0` | R7 additional requirement: bid1 must be below forecast by at least this amount |
| `neutral_skip_hours` | `"10-15"` | Slots where neutral R7/R8 are disabled |
| `r5_skip_hours` | `"10-15"` | Slots where reverse R5 is disabled |
| `skip_trade_hours` | `"none"` | Slots where all trading is disabled (optional global blackout) |
| `max_spread_abs` | `0.0` | Skip trading when `ask1 − bid1` exceeds this absolute spread (0 = off) |
| `max_spread_pct` | `0.0` | Skip trading when spread exceeds `mid × pct` (0 = off; combined with abs by max) |
| `disabled_rules` | `[]` | Disable specific rules, e.g. `"R3"` or `"R3,R7"` |
| `depth_cap` | `true` | Cap order quantity by book volume and available limits |
| `allow_refill` | `true` | Allow same-slot, same-direction batch top-ups within a session |
| `open_cooldown_sec` | `120` | No signals during the first N seconds after open |
| `order_gap_sec` | `10` | Minimum gap between two submitted intents |
| `strong_buy_amount` | `30.0` | R1 fixed strong-buy size per slot (MWh; allows overbuy; shared T1/T2 cap per target day) |

Example override:

```bash
ebbt run --data-dir ./demo_data --strategy v1 \
  --param r5_threshold=10 \
  --param r7_bid_discount=5 \
  --param disabled_rules=R3 \
  --out-dir runs/v1_experiment
```

## 📤 Output artifacts

Each `run` writes the following files under `--out-dir`:

| File | Contents |
|---|---|
| `summary.json` | Overall / per-rule / per-month / rule×month / direction×month metrics plus `validation` |
| `run_manifest.json` | Requested and effective params, input paths, validation summary, artifact SHA-256, replay command |
| `report.md` | Human-readable Markdown report |
| `universe.csv` | All calendar sessions with readiness, skip reasons, and tested flag |
| `sessions.csv` | Per-session metrics for tested sessions |
| `trades.csv` | Trade details including `edge_vs_da` and `edge_vs_actual_da` |
| `rules.csv` / `monthly.csv` / `rules_monthly.csv` / `directions_monthly.csv` | Aggregated breakdown tables |
| `daily.csv` / `equity_curve.csv` / `equity_curve.svg` | Per-target-day stability, cumulative equity/drawdown and SVG curve |

Metric definitions:
- `edge_vs_da` = edge versus `da_pred24` (buy: `(da_pred − exec_px) × amount`;
  sell: `(exec_px − da_pred) × amount`); `edge_per_mwh = Σedge / Σvolume`.
- `edge_vs_actual_da` uses `actual_da24`; sessions without actual prices are
  excluded from actual-settlement metrics.
- Actual win rate = count of trades with `edge_vs_actual_da > 0` divided by count
  of trades with an actual price.
- Quantities are rounded down to `0.1 MWh`; fills assume immediate execution at
  the opposite best quote (`ask1` for buys, `bid1` for sells).
- Daily metrics aggregate by `target_date` (T1/T2 merged). `edge_vs_actual` is
  the daily P&L series for Sharpe/Sortino (rf=0, 252-day annualization), max
  drawdown and drawdown dates; no initial capital is assumed.
- V1 rule notes: R1 is fixed 30 MWh (overbuy allowed; same-target T1/T2 share the
  per-slot 30 MWh cap); R5 reverse-spread uses executable edges (`bid1` for sell
  decisions, `ask1` for buy decisions); R7/R8 thresholds are aligned (20/10/5).

## 📋 Changelog (v0.2.0)

- Synced V1 rules with the latest internal reference engine: R1 fixed 30 MWh
  with T1/T2 shared per-slot cap, R5 executable-edge fix, R7/R8 aligned tiers,
  optional `skip_trade_hours` / `max_spread_abs` / `max_spread_pct` protections.
- Added daily stability & equity-curve metrics/artifacts (`daily.csv`,
  `equity_curve.csv`, `equity_curve.svg`) and Markdown report section.
- Added `ebbt show` terminal report (Braille equity curve, drawdown, recent/worst
  days) and `ebbt chart` single-day Plotly HTML visualization.
- C++ core bumped to v10015 (V1 only; V2/V3 research engines stay internal).

## ☁️ Remote common-data mode (optional)

Other companies do not need to maintain local ticks / trading calendar / actual
day-ahead prices / forecast prices / `advice24`. With a read-only API token,
they can fetch shared common data and keep only their own private inputs
(`base24`, `load24`, optional `actual_load24`) locally.

```bash
# Login (saves credentials to ~/.config/ebbt/credentials.json, mode 600)
# A bundled gcl-ca.crt is used as an extra trust root; override with --ca-bundle
ebbt login --server https://<console-host>/console --token ebt_xxxxxxxx

ebbt whoami

# Private input files: ./my_company/private/2026-12-24.json or ./my_company/2026-12-24.json
ebbt run --private-data ./my_company \
  --start-target 2026-09-01 --end-target 2026-12-24 \
  --strategy v1 --out-dir runs/my_company
```

Private-data JSON (matched by `target_date`, or exact `org_date` if provided):

```json
{
  "target_date": "2026-12-24",
  "load24": [12.1, "... 24 forecast load values (MWh/hour)"],
  "base24": [6.0, "... 24 base position values (MWh/hour)"],
  "actual_load24": [11.8, "... optional: 24 actual load values"],
  "prior24": [0.0, "... optional: prior energy-block net position"],
  "prior_role_vol": {"1": 0.0, "2": 0.0}
}
```

Read-only common-data endpoints (Bearer token):

```text
GET /api/ebbt/common/me                      # token company / scopes
GET /api/ebbt/common/sessions?start_target=&end_target=
GET /api/ebbt/common/calendar
GET /api/ebbt/common/session/{org}__{target} # advice24/hints24/da_pred24/actual_da24/window
GET /api/ebbt/common/ticks/{org}__{target}   # 5s tick gzip JSON
```

Remote responses are cached under `~/.cache/ebbt/remote/<server-hash>/`
(override with `EBT_CACHE_DIR`), so repeated runs do not re-download ticks or
session metadata. Tokens are read-only (`common:read`) and cannot call
upload/register/write endpoints.

## ⚙️ Native C++ kernel (optional)

- Source: `src/ebbt/native/core.cpp` (shipped inside the package).
- Cache directory: `$EBT_NATIVE_CACHE` or `~/.cache/ebbt/`.
- Compiler: `CXX` environment variable or `clang++` / `g++` / `c++`.
- First run or source update triggers automatic compilation; if compilation or
  loading fails, `ebbt` falls back to `v1_engine.run_v1_session_py` with
  field-by-field identical results.
- Pre-build explicitly with `ebbt build-native` (or `--force`).

## 📁 Project layout

```text
examples/
  make_synthetic_dataset.py     Synthetic session generator (no real data)
  custom_strategy.py            EventStrategy + SimBroker example
src/ebbt/
  models.py                     SessionBundle / SessionKey / TickSeries / validation
  engine.py / v1_engine.py      Event loop + built-in V1 Python reference
  native.py / native/core.cpp   Optional C++17 native kernel
  broker.py                     OrderRequest / MarketSnapshot / Portfolio / SimBroker
  providers/                    LocalJSON / LocalPrivate / RemoteCommon / Composite
  strategies/                   StrategyAdapter / EventStrategy / V1 adapter
  runner.py                     RunConfig / run_backtest / artifact orchestration
  metrics.py / report.py        Metric aggregation / report + manifest writer
  terminal.py                   Terminal stability & Braille equity view (`show`)
  visualize.py                  Single-day Plotly HTML chart (`chart`, optional [viz])
  cli.py / credentials.py       `ebbt` CLI and local credential storage
tests/                          pytest suite (synthetic data only)
.github/workflows/ci.yml        Python 3.10–3.12 pytest + native build + wheel
```

## 🧪 Development & CI

```bash
pip install -e ".[dev]"
ebbt build-native
pytest -q
python -m pip wheel . --no-deps -w dist
```

The included GitHub Actions workflow runs tests on Python 3.10, 3.11, and 3.12,
builds the native C++ kernel, and verifies wheel creation.

## 🔐 License & usage notice

This repository is licensed under the **PolyForm Noncommercial License 1.0.0**:

https://polyformproject.org/licenses/noncommercial/1.0.0

See [`LICENSE`](LICENSE). The software is provided for **non-commercial use
only**; commercial use requires a separate license. No commercial support,
warranty, or SLA is provided.

This repository does not contain real market data, customer data, production
credentials, or internal API tokens. Example datasets are synthetic and
generated locally for demonstration/testing.

## 📚 Further reading

- [Built-in V1 Python event engine](src/ebbt/v1_engine.py)
- [C++ native event core](src/ebbt/native/core.cpp)
- [Broker & execution model](src/ebbt/broker.py)
- [Data providers](src/ebbt/providers/)
- [Strategy base classes](src/ebbt/strategies/base.py)
- [Synthetic dataset generator](examples/make_synthetic_dataset.py)
- [Custom strategy example](examples/custom_strategy.py)
- [Test suite](tests/) · [CI workflow](.github/workflows/ci.yml)

## 🤝 Feedback & contributing

Questions, bug reports, and suggestions are welcome—please open a GitHub issue.
Please keep discussions aligned with the non-commercial usage policy and avoid
posting real market data, customer information, or credentials in issues.

Created and maintained by [EasyMoneySniper-DJ](https://github.com/EasyMoneySniper-DJ).

Copyright (c) 2026 EasyMoneySniper-DJ.
