# ⚡ ebbt — 事件驱动能量块回测

[English](README.md) | [简体中文](README.zh-CN.md)

> 接口规范：[INTERFACES.md](INTERFACES.md) · AI 自动运行指南：[AI_GUIDE.md](AI_GUIDE.md)

[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-d97706.svg)](https://polyformproject.org/licenses/noncommercial/1.0.0)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg?logo=python&logoColor=white)](https://www.python.org/)
[![CI](https://github.com/EasyMoneySniper-DJ/eb-backtest/actions/workflows/ci.yml/badge.svg)](https://github.com/EasyMoneySniper-DJ/eb-backtest/actions/workflows/ci.yml)

> **仅限非商业用途。** 本项目采用 **PolyForm Noncommercial License 1.0.0**；
> 商业用途需另行取得授权。详见 [许可证与使用声明](#-许可证与使用声明)。

一个轻量、可复现的 **24 时段能量块事件驱动回测框架**，参考 Backtrader 的
**DataFeed → Strategy → Broker → Analyzer** 思路，但不引入其完整框架。底层按
`ts` 严格全局排序回放 5 秒盘口 tick，支持可插拔数据源与策略；内置 V1 参考策略提供
可选的 **C++17 原生内核**加速（无编译器时自动退回纯 Python 实现）。

公开仓库只包含合成演示数据和通用示例，不包含真实市场数据、客户数据、凭据、
生产 API Token 或预训练模型权重。

## ✨ 核心亮点

- **事件驱动回放** — 24 个时点的 5 秒 tick 按 `ts` 全局排序，统一 snapshot 语义，
  避免按单个时点顺序回放造成的时间倒退问题。
- **数据层可插拔** — `DataProvider` 协议 + 内置 `LocalJSONProvider`、
  `LocalPrivateProvider`、`RemoteCommonProvider`、`CompositeProvider`。
- **策略可插拔** — 会话级 `StrategyAdapter`（一次拿整场，适合快速/向量化模拟）、
  逐 tick 的 `EventStrategy.on_tick`（适合自定义规则），以及内置 `v1` 参考策略
  （R1–R8，参数可调）。
- **模拟经纪商** — 按当前 `ask1` / `bid1` 即时成交，可选盘口量/额度约束、
  0.1 MWh 数量取整、开盘冷却和最小申报间隔。
- **无泄漏纪律** — 校验阶段 fail-closed：若信号 `as_of` 晚于组织日 `org_date`，
  该场次会被剔除并记录原因。
- **标准化产物** — `summary.json`、`run_manifest.json`（请求/生效参数、校验摘要、
  产物 SHA-256、复现命令）、`report.md`、CSV 明细，以及日稳定性/权益产物
  （`daily.csv` / `equity_curve.csv` / `equity_curve.svg`）。
- **日稳定性分析** — 按标的日聚合（同标的日 T1/T2 合并）：年化 Sharpe/Sortino、
  最大回撤及区间、盈利日占比、Profit Factor、连盈/连亏、累计权益曲线。
- **终端与图形展示** — `ebbt show` 在终端输出稳定性指标、Braille 累计收益曲线
  与最近/最差日明细；`ebbt chart` 输出自包含的单标的日 24 时点价格+买卖点 HTML。
- **A/B 对比** — `ebbt compare --a runA --b runB` 输出总体/分规则/分月差异，
  并对比日稳定性摘要指标。
- **相对市场 alpha（可选）** — 提供标的日全市场 `market_price24` / `market_volume24` 后，自动输出市场基准单位收益与相对 alpha（分母=策略当日成交量），写入 `daily.csv` / `report.md` / `summary.json`。
- **可选 C++17 原生内核** — 加速内置 V1 事件循环；首次使用自动编译，也可
  `ebbt build-native` 预编译。
- **可选远端公共数据模式** — 只读 API Token 访问共享交易日历/tick/预测数据；
  各公司本地私有数据（负荷/底仓/实际负荷）仍保留在本地。

> **适合谁？** 想研究或复用事件驱动能量块回测框架的研究者和工程师。
>
> **不适合什么？** 生产交易系统、实盘下单网关，或真实市场收益承诺。

## 🖼️ 一图流快速理解

```mermaid
flowchart LR
    J["场次 JSON<br/>组织日/标的日 + load24/base24/prior24<br/>da_pred24/advice24 + 5秒 ticks"] --> P["DataProvider<br/>LocalJSON / LocalPrivate / RemoteCommon / Composite"]
    P --> V["数据校验<br/>字段 · 空 tick · as_of 前视 fail-closed"]
    V --> F["DataFeed<br/>24 时点 tick 按 ts 全局排序"]
    F --> ROUTE{"策略"}
    ROUTE -->|内置| V1["V1 参考策略<br/>R1–R8 · C++17 原生或 Python 回退"]
    ROUTE -->|自定义| EV["EventStrategy.on_tick<br/>或 StrategyAdapter.run_session"]
    V1 --> B["SimBroker<br/>ask1/bid1 · 盘口量/额度约束<br/>0.1 MWh 取整 · 冷却/间隔"]
    EV --> B
    B --> M["指标 / Analyzer<br/>Edge vs da_pred · Edge vs 实际日前<br/>胜率 · 分月 / 分规则"]
    M --> O["标准产物<br/>summary.json · run_manifest.json<br/>report.md · CSV 明细"]
```

**场次 JSON → 数据校验 → 全局 tick 流 → 策略 → 模拟经纪商 → 指标 → 标准化产物。**

## 🚀 快速开始

> 环境要求：Python 3.10+；C++17 编译器为可选项（仅用于原生加速）。

```bash
git clone https://github.com/EasyMoneySniper-DJ/eb-backtest.git
cd eb-backtest

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 生成合成场次数据（不含任何真实业务数据）
python examples/make_synthetic_dataset.py demo_data

# 校验数据就绪度与前视
ebbt validate --data-dir demo_data

# 运行内置 V1 参考策略
ebbt run --data-dir demo_data --strategy v1 --out-dir runs/v1_default

# 终端查看日稳定性与累计收益曲线
ebbt show --dir runs/v1_default

# 生成单标的日 24 时点价格与买卖点 HTML（需安装 [viz] 可选依赖）
ebbt chart --dir runs/v1_default --target-date 2026-12-24 --data-dir demo_data

# 覆盖参数运行实验并做 A/B 对比
ebbt run --data-dir demo_data --strategy v1 \
  --param r5_threshold=10 --out-dir runs/v1_r5_10
ebbt compare --a runs/v1_default --b runs/v1_r5_10

# 运行测试
pytest
```

最小 Python API 示例：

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

## 🧩 自定义逐 tick 策略（`EventStrategy`）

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

完整可运行示例见 [`examples/custom_strategy.py`](examples/custom_strategy.py)：

```bash
python examples/custom_strategy.py demo_data
```

事件循环要点：
- 每个 tick 只更新对应时点的 `MarketSnapshot`，未到达的时点保持不可见（无未来函数）；
- `on_tick` 可返回 `None`、单个 `OrderRequest` 或请求列表；
- `depth_cap=True`（默认）下，单笔数量受 `ask1_vol`/`bid1_vol` 与
  `buy_limit`/`sell_limit` 限制；
- 可选 `open_cooldown_sec`（开盘冷却）与 `min_order_gap_sec`（全局成交间隔）；
- 回调：`on_session_start` / `on_tick` / `on_fill` / `on_session_end`。

## 📥 数据格式（`LocalJSONProvider`）

默认扫描 `<data-dir>/sessions/*.json`（没有 `sessions/` 子目录时扫描
`<data-dir>/*.json`）。每个 JSON 描述一个“组织日 → 标的日”场次：

```json
{
  "schema_version": "1.0",
  "org_date": "2026-12-21",
  "target_date": "2026-12-24",
  "session_start": "14:00",
  "session_end": "16:00",
  "load24": [12.1, "24 个数字：预测负荷 MWh/小时"],
  "base24": [6.0, "24 个数字：中长期底仓 MWh/小时"],
  "prior24": [0.0, "可选：前场能量块净持仓 24 点"],
  "prior_role_vol": {"1": 0.0, "2": 0.0},
  "da_pred24": [401.2, "24 个数字或 null：日前预测价"],
  "actual_da24": [399.5, "可选：实际日前价"],
  "advice24": ["buy", "", "sell", "..."],
  "signals24": ["低风贴水", "..."],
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

| 字段 | 必填 | 说明 |
|---|---|---|
| `schema_version` | 否 | 数据契约版本，默认 `"1.0"`；不支持版本 fail-closed 跳过 |
| `org_date` / `target_date` | 是 | 组织日 / 标的日 `YYYY-MM-DD`；文件名也可包含 `org__target` |
| `load24` / `base24` | 是 | 24 个时段负荷预测 / 中长期底仓（MWh/小时） |
| `da_pred24` | `v1` 需要 | 24 点日前预测价；`null` 表示该时点无预测；用于 `edge_vs_da` |
| `ticks` / `hours` | 是 | tick 列表（`time_code` 1..24 或 `slot` 0..23），或 `hours: [{hour: 0..23, ticks: [...]}]` |
| `actual_da24` | 否 | 实际日前价；缺失时该场不计入实际对账指标 |
| `advice24` | 否 | `"buy"` / `"sell"` / `""`；内置 V1 使用 |
| `prior24` / `prior_role_vol` | 否 | 前场能量块净持仓 / 前场买卖量，默认 0 |
| `meta.as_of`（或顶层 `as_of`） | 否 | 信号可得日；若晚于 `org_date`，判前视并跳过 |
| `session_start` / `session_end` | 否 | 场次时间窗；为空时以首笔 tick 为开盘且不设上界 |

tick 兼容别名：`sale_price1/salePrice1→ask1`、`buy_price1/buyPrice1→bid1`、
`sale_amount1→ask1_vol`、`buy_amount1→bid1_vol`、`buyEnergyLimit→buy_limit`、
`sellEnergyLimit→sell_limit`、`bidEffectiveNum→bid_eff`、`tradeRole→trade_role`。
`ts` 支持 epoch 秒或 ISO 字符串（无时区按北京时间）。

其他数据源只需实现 `ebbt.providers.base.DataProvider`（`list_sessions` /
`validate_session` / `load_session`）即可接入，不需要修改回测引擎。

## 🖥️ 命令行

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

远端登录命令（可选公共数据模式）：

```bash
ebbt login --server https://<console-host>/console --token ebt_xxxxxxxx
ebbt whoami
ebbt logout
```

`ebbt run` 支持 `--start-target` / `--end-target`（标的日过滤）、
`--start-org` / `--end-org`（组织日过滤），以及可重复的 `--param KEY=VALUE`
参数覆盖。


自定义因子策略插件（无需修改框架源码）：

```bash
ebbt run --data-dir ./demo_data --strategy my_factor \
  --strategy-module ./my_factor.py \
  --param buy_threshold=0.5 --param sell_threshold=-0.5 \
  --out-dir runs/my_factor
```

自定义因子实现模板、阈值流程与最少数据要求见 `AI_GUIDE.md` 第 4、5 节。

## 📊 内置 V1 参考策略

内置 `v1` 策略在 `src/ebbt/v1_engine.py` 中实现 R1–R8 事件规则（C++17 同口径
实现位于 `src/ebbt/native/core.cpp`）。默认参数：

| 参数 | 默认值 | 说明 |
|---|---:|---|
| `r5_threshold` | `5.0` | R5 反向价差阈值（元/MWh） |
| `r7_bid_discount` | `0.0` | R7 额外要求买1低于预测的最小幅度 |
| `neutral_skip_hours` | `"10-15"` | 中性买卖 R7/R8 不生效时段 |
| `r5_skip_hours` | `"10-15"` | 反向 R5 不生效时段 |
| `skip_trade_hours` | `"none"` | 全部规则屏蔽时段（可选全局黑名单） |
| `max_spread_abs` | `0.0` | 盘口价差 `ask1 − bid1` 超过该绝对值时跳过交易（0=关闭） |
| `max_spread_pct` | `0.0` | 价差超过 `mid × pct` 时跳过（0=关闭；与绝对值取较大者） |
| `disabled_rules` | `[]` | 关闭指定规则，如 `"R3"` / `"R3,R7"` |
| `depth_cap` | `true` | 是否按盘口量/额度限制单笔量 |
| `allow_refill` | `true` | 同场同时点同方向是否允许分批补单 |
| `open_cooldown_sec` | `120` | 开盘冷却秒数 |
| `order_gap_sec` | `10` | 两次申报最小间隔秒数 |
| `strong_buy_amount` | `30.0` | R1 单时点固定强买量（MWh；允许超买；同一标的日 T1/T2 共享 30MWh 封顶） |

参数覆盖示例：

```bash
ebbt run --data-dir ./demo_data --strategy v1 \
  --param r5_threshold=10 \
  --param r7_bid_discount=5 \
  --param disabled_rules=R3 \
  --out-dir runs/v1_experiment
```

## 📤 输出产物

每次 `run` 在 `--out-dir` 生成：

| 文件 | 内容 |
|---|---|
| `summary.json` | 总体 / 分规则 / 分月 / 规则×月 / 方向×月指标 + `validation` |
| `run_manifest.json` | 请求/生效参数、输入路径、校验摘要、产物 SHA-256、复现命令 |
| `report.md` | 可读 Markdown 报告 |
| `universe.csv` | 全部日历场次及就绪度/跳过原因/是否实测 |
| `sessions.csv` | 实际测试场次的逐场指标 |
| `trades.csv` | 成交明细（含 `edge_vs_da` / `edge_vs_actual_da`） |
| `rules.csv` / `monthly.csv` / `rules_monthly.csv` / `directions_monthly.csv` | 聚合明细表 |
| `daily.csv` / `equity_curve.csv` / `equity_curve.svg` | 按标的日的稳定性指标、累计权益/回撤与 SVG 曲线 |

指标口径：
- `edge_vs_da` = 相对 `da_pred24` 的价差收益（买入 `(da_pred − 成交价) × 量`；
  卖出 `(成交价 − da_pred) × 量`）；`edge_per_mwh = Σedge / Σ量`。
- `edge_vs_actual_da` 使用 `actual_da24`，缺失实际价的场次不计入实际对账指标。
- 实际胜率 = `edge_vs_actual_da > 0` 的笔数 ÷ 有实际价的笔数。
- 数量按 `0.1 MWh` 向下取整；即时按对手价成交（买入摘卖1、卖出摘买1）。
- 日度指标按 `target_date` 聚合（T1/T2 合并）。日收益取 `edge_vs_actual` 序列，
  Sharpe/Sortino 采用无风险利率 0、252 交易日年化，并计算最大回撤及区间；
  回测不假设初始资金规模。
- V1 规则要点：R1 固定买入 30 MWh（允许超买；同一标的日 T1/T2 共享每时点 30MWh 封顶）；
  R5 反向价差使用可成交边（买入看卖一、卖出看买一）；R7/R8 阈值对齐为 20/10/5 分档。

## 📋 版本更新（v0.2.0）

- V1 规则同步最新内部参考内核：R1 固定 30MWh 且同标的日 T1/T2 共享每时点额度；
  R5 可成交边修正；R7/R8 阈值对齐（20/10/5 分档）；新增可选 `skip_trade_hours` /
  `max_spread_abs` / `max_spread_pct` 保护参数。
- 新增日稳定性与权益曲线指标/产物（`daily.csv`、`equity_curve.csv`、
  `equity_curve.svg`）及 Markdown 报告章节。
- 新增 `ebbt show` 终端报告（Braille 权益曲线、回撤、最近/最差日）与
  `ebbt chart` 单标的日 Plotly HTML 可视化。
- C++ 内核版本升至 v10015（仅 V1；内部 V2/V3 研究引擎不随公开库发布）。

## ☁️ 远端公共数据模式（可选）

其他售电公司不需要自备 tick / 交易日历 / 实际日前价 / 预测日前价 / `advice24`：
只需一个只读 API Token + 自己的私有数据（底仓 `base24`、预测用电 `load24`、
可选实际用电 `actual_load24`），公共数据由远端服务提供。

```bash
# 登录（保存到 ~/.config/ebbt/credentials.json，权限 600）
# 包内附带 gcl-ca.crt 作为额外信任根；可用 --ca-bundle 覆盖
ebbt login --server https://<console-host>/console --token ebt_xxxxxxxx

ebbt whoami

# 本地私有数据：./my_company/private/2026-12-24.json 或 ./my_company/2026-12-24.json
ebbt run --private-data ./my_company \
  --start-target 2026-09-01 --end-target 2026-12-24 \
  --strategy v1 --out-dir runs/my_company
```

私有数据 JSON（按 `target_date` 匹配；也可写 `org_date` 精确匹配）：

```json
{
  "target_date": "2026-12-24",
  "load24": [12.1, "... 24 个数字：预测用电 MWh/小时"],
  "base24": [6.0, "... 24 个数字：中长期底仓 MWh/小时"],
  "actual_load24": [11.8, "... 可选：实际用电 24 点"],
  "prior24": [0.0, "... 可选：前场能量块净持仓 24 点"],
  "prior_role_vol": {"1": 0.0, "2": 0.0}
}
```

只读公共数据 API（Bearer Token）：

```text
GET /api/ebbt/common/me                      # Token 所属公司/权限
GET /api/ebbt/common/sessions?start_target=&end_target=
GET /api/ebbt/common/calendar
GET /api/ebbt/common/session/{org}__{target} # advice24/hints24/da_pred24/actual_da24/场次窗口
GET /api/ebbt/common/ticks/{org}__{target}   # 5s tick gzip JSON
```

远端返回会缓存到 `~/.cache/ebbt/remote/<server-hash>/`（可用 `EBT_CACHE_DIR`
覆盖），重复运行不重复下载 tick/场次元数据。Token 为只读 scope（`common:read`），
不能调用上传/注册/写接口。

## ⚙️ 原生 C++ 内核（可选）

- 源文件：`src/ebbt/native/core.cpp`（随包分发）；
- 缓存目录：`$EBT_NATIVE_CACHE` 或 `~/.cache/ebbt/`；
- 编译器：`CXX` 环境变量或 `clang++` / `g++` / `c++`；
- 首次运行或源码更新时自动编译；编译失败/无编译器时自动退回
  `v1_engine.run_v1_session_py`，结果逐字段一致；
- 预编译：`ebbt build-native`（`--force` 可强制重编）。

## 📁 项目结构

```text
examples/
  make_synthetic_dataset.py     合成场次数据生成器（无真实数据）
  custom_strategy.py            EventStrategy + SimBroker 示例
src/ebbt/
  models.py                     SessionBundle / SessionKey / TickSeries / 校验模型
  engine.py / v1_engine.py      事件循环 + 内置 V1 Python 参考实现
  native.py / native/core.cpp   可选 C++17 原生内核
  broker.py                     OrderRequest / MarketSnapshot / Portfolio / SimBroker
  providers/                    LocalJSON / LocalPrivate / RemoteCommon / Composite
  strategies/                   StrategyAdapter / EventStrategy / V1 adapter
  runner.py                     RunConfig / run_backtest / 产物编排
  metrics.py / report.py        指标聚合 / 报告与 manifest 写出
  terminal.py                   终端日稳定性与 Braille 权益曲线（`show`）
  visualize.py                  单标的日 Plotly HTML 图（`chart`，可选 [viz]）
  cli.py / credentials.py       `ebbt` 命令行与本地凭据存储
tests/                          pytest 测试（仅合成数据）
.github/workflows/ci.yml        Python 3.10–3.12 pytest + 原生编译 + wheel 构建
```

## 🧪 开发与 CI

```bash
pip install -e ".[dev]"
ebbt build-native
pytest -q
python -m pip wheel . --no-deps -w dist
```

仓库内置 GitHub Actions：在 Python 3.10 / 3.11 / 3.12 上运行测试、编译 C++ 原生内核，
并验证 wheel 构建。

## 🔐 许可证与使用声明

本仓库采用 **PolyForm Noncommercial License 1.0.0**：

https://polyformproject.org/licenses/noncommercial/1.0.0

详见 [`LICENSE`](LICENSE)。本软件仅限**非商业用途**；商业使用需另行取得授权，不提供
商业支持、任何保证或 SLA。

本仓库不包含真实市场数据、客户数据、生产凭据或内部 API Token；示例数据均为本地
生成的合成数据，仅用于演示与测试。

## 📚 延伸阅读

- [内置 V1 Python 事件引擎](src/ebbt/v1_engine.py)
- [C++ 原生事件内核](src/ebbt/native/core.cpp)
- [经纪商与执行模型](src/ebbt/broker.py)
- [数据 Provider](src/ebbt/providers/)
- [策略基类](src/ebbt/strategies/base.py)
- [合成数据生成器](examples/make_synthetic_dataset.py)
- [自定义策略示例](examples/custom_strategy.py)
- [测试套件](tests/) · [CI 工作流](.github/workflows/ci.yml)

## 🤝 反馈与贡献

欢迎通过 GitHub Issue 提出问题、bug 或建议。请遵守非商业用途政策，不要在 Issue 中
贴出真实市场数据、客户信息或任何凭据。

Created and maintained by [EasyMoneySniper-DJ](https://github.com/EasyMoneySniper-DJ)。

Copyright (c) 2026 EasyMoneySniper-DJ.
