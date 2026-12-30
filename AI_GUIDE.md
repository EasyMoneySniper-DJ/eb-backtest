# AI 运行指南（给没有代码基础的用户）

> 用途：把本指南 + 仓库地址/本地目录 + 数据（或远端 Token 与私有数据目录）交给任意 AI 助手，
> AI 按本指南即可完成安装、校验、回测、解读与出图，不需要用户写代码。
>
> 配套文档：接口规范见 [INTERFACES.md](INTERFACES.md)，机器可读接口清单可用 `ebbt interfaces` 获取。

## 1. 你只需要准备什么

先告诉 AI 以下信息（缺什么就明确说缺什么）：

1. **代码位置**：已下载的 `eb-backtest` 仓库目录路径（例如 `/Users/me/eb-backtest` 或 Windows `D:\eb-backtest`）。
2. **数据方式（二选一）**：
   - **本地完整数据**：一个目录，按标准放 `sessions/*.json`（或直接用 AI 生成合成示例数据先试跑）。
   - **远端公共数据 + 本地私有数据**：服务器地址（如 `https://<console-host>/console`）、只读 Token
     （`ebt_...`）、本地私有数据目录（`private/*.json` 或 `*.json`）。
3. **回测区间**（可选）：`start_target/end_target`（标的日，`YYYY-MM-DD`）。
4. **策略参数**（可选）：默认 V1 即可；例如 `r5_threshold=10`、`r7_bid_discount=5`。
   如果要自定义因子策略，请说明因子公式、数据字段、买卖阈值、下单量；AI 会按第 4 节生成 `EventStrategy`。
5. **输出目录**：建议 `runs/<日期>_<说明>`（AI 自动创建，不要覆盖旧结果）。

> 不要让用户手工改代码；不要让用户粘贴 Token 到公开场合；不要把 Token 写入仓库文件。
> 若数据不是标准 JSON，见第 9 节，先确认字段和单位再转换。

## 2. 给 AI 的标准操作流程（按顺序执行，每步记录结果）

### 第 1 步：检查环境

```bash
# macOS / Linux
cd <仓库目录>
python3 --version        # 需要 Python >= 3.10
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"     # 含测试与图表依赖；只需运行可装 ".[viz]" 或无 extras
ebbt --version
ebbt interfaces                        # 输出机器可读接口清单，确认 version/schema_version
```

Windows PowerShell：

```powershell
cd <仓库目录>
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
ebbt --version
ebbt interfaces
```

若 C++ 编译器不可用，`ebbt` 会自动回退 Python 实现，不需要用户安装编译器。
可显式验证：`ebbt build-native`（失败也仍可运行，使用 Python 参考实现）。

### 第 2 步：没有真实数据时先跑合成示例（验证安装）

```bash
python examples/make_synthetic_dataset.py demo_data
ebbt validate --data-dir demo_data
ebbt run --data-dir demo_data --strategy v1 --out-dir runs/demo --quiet
ebbt show --dir runs/demo
ebbt chart --dir runs/demo --target-date 2026-12-24 --data-dir demo_data
```

验收标准：`run` 的 stdout 是单个 JSON，且 `sessions_tested > 0`、`total_orders > 0`；
`show` 显示日稳定性；`chart` 输出 HTML 路径且文件存在。

### 第 3 步：校验真实数据（必须先做，失败先修数据）

```bash
ebbt validate --data-dir <数据目录>
# 或远端模式
ebbt login --server <服务器地址> --token <只读Token>
ebbt validate --private-data <私有数据目录>
```

AI 必须解析 `validate` 输出的 JSON：

- `usable`：可回测场次数
- `skipped` 与 `skip_reason_counts`：跳过原因统计
- `lookahead_violations`：前视违规场次（必须为 0）
- 若 `usable == 0`：停止回测，向用户报告缺失字段/原因，不要伪造数据或改单位猜数据。
- 常见跳过原因：缺 `load24` / `base24` / `da_pred24` / `ticks`、`as_of > org_date`、
  `不支持的数据 schema_version`。字段标准见 `INTERFACES.md` 与 `schemas/session.schema.json`。

### 第 4 步：正式运行回测

本地模式：

```bash
ebbt run --data-dir <数据目录> --strategy v1 \
  --start-target <开始日期> --end-target <结束日期> \
  --out-dir runs/<说明> --quiet
```

远端模式：

```bash
ebbt run --private-data <私有数据目录> --strategy v1 \
  --start-target <开始日期> --end-target <结束日期> \
  --out-dir runs/<说明> --quiet
```

AI 要做的：

1. 解析 `run --quiet` 输出的 JSON；把完整 `summary.json` 保存在输出目录。
2. 向用户用**非技术语言**汇报：回测场次数、成交笔数、成交量、实际日前 Edge（元与元/MWh）、
   胜率、日均盈亏、最大回撤；同时给出输出目录。
3. 不要把进度输出当结果；需要机器读取时始终使用 `--quiet`（stdout 仅 JSON）。
4. 检查 `validation.lookahead_violations`；若有必须报告并停止结论。

### 第 5 步：展示与出图（可选）

```bash
ebbt show --dir runs/<说明>
ebbt chart --dir runs/<说明> --target-date <某个交易日> --data-dir <数据目录>
```

- `show` 输出终端日稳定性、Braille 累计权益曲线、最近/最差标的日；
- `chart` 输出 `<run>/chart_<日期>.html` 路径；将路径告诉用户，用浏览器打开。
- 若提示缺少 pandas/plotly，执行 `python -m pip install -e ".[viz]"`。

### 第 6 步：参数实验与 A/B 对比（可选）

```bash
ebbt run --data-dir <数据目录> --strategy v1 \
  --param r5_threshold=10 --out-dir runs/exp_r5_10 --quiet
ebbt compare --a runs/base --b runs/exp_r5_10 --json
```

对比 JSON 中 `overall` 为总体指标差异，`rules`/`monthly` 为分规则/分月差异；
AI 只需用文字总结「哪组更好、差多少钱、是否值得继续测试」，不要只贴原始 JSON。

## 3. 合法策略参数（V1 默认）

| 参数 | 默认 | 说明 |
|---|---:|---|
| `r5_threshold` | `5.0` | R5 反向价差阈值（元/MWh） |
| `r7_bid_discount` | `0.0` | R7 额外要求买1低于预测幅度 |
| `neutral_skip_hours` | `10-15` | 中性 R7/R8 不生效时段 |
| `r5_skip_hours` | `10-15` | 反向 R5 不生效时段 |
| `skip_trade_hours` | `none` | 全部规则屏蔽时段 |
| `max_spread_abs` | `0.0` | 盘口绝对价差保护（0=关闭） |
| `max_spread_pct` | `0.0` | 盘口百分比价差保护（0=关闭） |
| `disabled_rules` | `[]` | 关闭指定规则（如 `R3` / `R3,R7`） |
| `depth_cap` | `true` | 是否受盘口量/额度限制 |
| `allow_refill` | `true` | 同场同时点是否分批补单 |
| `open_cooldown_sec` | `120` | 开盘冷却秒数 |
| `order_gap_sec` | `10` | 最小申报间隔秒数 |
| `strong_buy_amount` | `30.0` | R1 单时点强买量（允许超买，同标的日 T1/T2 共享额度） |

未知参数会被拒绝（`--param` 报错）；需要改策略逻辑时才改代码，普通用户不要改。

## 4. 自定义因子策略（计算因子 + 阈值触发买卖）

框架公开版支持用户/第三方自定义因子策略，**不需要修改框架源码**：

- 推荐用 `EventStrategy`（逐 tick）：每个 tick 计算一次因子，达到条件返回 `OrderRequest` 买入或卖出；
- 也可以用 `StrategyAdapter`（整场）：适合滚动窗口、均值回归、24h 相对价值等复杂计算；
- 因子阈值、下单量等都写成策略参数，运行时用 `--param 名称=数值` 覆盖；
- 自定义策略文件通过 `ebbt run --strategy-module <文件.py> --strategy <策略id>` 加载；
- 内置 V1 不支持挂任意公式；自定义因子使用 `EventStrategy` / `StrategyAdapter`。

### 4.1 最小示例：盘口不平衡因子触发买卖

把下面代码交给 AI 生成到 `examples/my_factor.py`（或在项目目录新建任意 `.py`）：

```python
from ebbt import OrderRequest
from ebbt.strategies import EventStrategy, register_event_strategy


class MyFactorStrategy(EventStrategy):
    id = "my_factor"
    display_name = "自定义因子阈值买卖"
    version = "0.1"
    default_params = {
        "buy_threshold": 0.5,      # 因子 >= 该值买入
        "sell_threshold": -0.5,    # 因子 <= 该值卖出
        "order_amount": 2.0,       # 单次下单量 MWh
        "depth_cap": True,
        "open_cooldown_sec": 120,
        "min_order_gap_sec": 10,
    }
    allowed_params = set(default_params)

    def reset(self):
        pass

    def on_tick(self, event, snapshot, portfolio, params):
        ask_vol = float(event["ask_vol"])
        bid_vol = float(event["bid_vol"])
        if ask_vol + bid_vol <= 0:
            return None
        factor = (bid_vol - ask_vol) / (bid_vol + ask_vol)  # 示例因子
        if factor >= float(params["buy_threshold"]):
            return OrderRequest(
                slot=int(event["slot"]), action="buy",
                amount=float(params["order_amount"]),
                rule="FACTOR_BUY",
                reason=f"factor={factor:.3f} >= {params['buy_threshold']}",
            )
        if factor <= float(params["sell_threshold"]):
            return OrderRequest(
                slot=int(event["slot"]), action="sell",
                amount=float(params["order_amount"]),
                rule="FACTOR_SELL",
                reason=f"factor={factor:.3f} <= {params['sell_threshold']}",
            )
        return None


register_event_strategy(MyFactorStrategy())
```

运行方式：

```bash
ebbt run --data-dir <数据目录> --strategy my_factor \
  --strategy-module examples/my_factor.py \
  --param buy_threshold=0.5 --param sell_threshold=-0.5 \
  --param order_amount=2.0 --out-dir runs/my_factor_test --quiet
```

AI 生成自定义策略时必须做到：

1. 先确认用户要的因子公式、字段来源、买卖阈值、下单量；
2. 因子只能使用**当前 tick 及之前**的历史数据，不能偷看未来 tick；
3. 先在小数据/合成数据验证跑通并查看 `trades.csv`，再用真实数据；
4. 阈值、数量都做成参数，写进 `default_params` 与 `allowed_params`；
5. 需要新增输入字段（例如 V3 的十档 OBI/边界因子）时，必须由 DataProvider 提供原始数据或 `bundle.meta`，不要编造或假设字段存在。

### 4.2 不同字段能算什么

| 数据来源 | 可计算的因子示例 |
|---|---|
| 标准 tick 字段：`ask1/bid1/ask_vol/bid_vol` | 盘口价差、top1 不平衡、microprice、microprice_diff、中价动量/均值回归 |
| 标准 tick + `da_pred24` | 相对预测价的 basis、24h 相对价值、分时偏离 |
| 扩展字段（需自定义 DataProvider 提供或扩展 schema） | 真正的 OBI3/OBI10/OBI_EMA（需要前 3/10 档深度）、边界因子 `boundary_factor_*`、外部因子建议 |

当前公开数据契约只有 `ask1/bid1/ask1_vol/bid1_vol` 等标准字段；没有十档深度和边界因子。若用户的因子需要这些数据，先确认数据源是否能提供，再扩展 Provider/schema，不能直接假设 `event["obi10"]` 一定存在。

### 4.3 让 AI 生成因子策略的提示词

```text
请根据下面的因子定义，生成一个 ebbt 自定义策略文件（EventStrategy），并先用合成数据验证：
- 因子公式：<用自然语言或数学公式描述，例如 factor=(bid_vol-ask_vol)/(bid_vol+ask_vol)>
- 使用字段：<如 ask1、bid1、ask_vol、bid_vol、da_pred24，或说明其他数据从哪来>
- 买入条件：因子 >= <阈值>；卖出条件：因子 <= <阈值>（或其它条件）
- 单次下单量/最大仓位/冷却时间：<...>
- 只允许使用当前 tick 及历史数据，禁止未来函数。
请生成代码、注册策略，使用 --strategy-module 运行合成数据示例，并检查 trades.csv 至少有成交。
```

## 5. 回测最少需要提供的数据（不含云端可拉取的公共数据）

先分清两种模式：

### 5.1 本地完整数据模式（不使用云端）

本地每个场次一个 JSON 文件（`<data-dir>/sessions/*.json` 或 `<data-dir>/*.json`）。
以下“最少”是指：让 `validate` 通过并且 V1 默认参数**能真实产生成交**。

| 字段 | 最少要求 | 缺失的影响 |
|---|---|---|
| `org_date` | 必填 `YYYY-MM-DD` | 无法形成场次 |
| `target_date` | 必填 `YYYY-MM-DD` | 无法形成场次 |
| `load24` | 必填 24 个数字（MWh/小时） | 场次被跳过 |
| `base24` | 必填 24 个数字（MWh/小时） | 场次被跳过 |
| `da_pred24` | 必填 24 个数字（元/MWh；至少部分时点非空，V1 需要） | 缺值/全空会被跳过；部分 null 时对应时点不触发规则 |
| `ticks` | 必填，至少包含每个时点的 `ts` + `time_code`（或 `slot`）+ `ask1` + `bid1` | 无 tick 场次会被跳过 |
| tick 的 `ask1_vol` / `bid1_vol` / `buy_limit` / `sell_limit` | **V1 默认 `depth_cap=true` 时需要**（全缺失/为 0 时无法成交）；若设 `--param depth_cap=false` 可省，但不推荐 | 会显示有场次但 0 成交 |
| `advice24` | V1 方向所需：24 个 `buy`/`sell`/`""`（可缺省，但缺省时 V1 只走中性 R7/R8，不触发 R1–R6） | 会少很多交易/规则 |
| `session_start` / `session_end` | 推荐提供（`HH:MM`）；缺省以首笔 tick 为开盘且不设上界 | 冷却与收盘边界可能不准确 |
| `actual_da24` | 可选；需要实际日前 Edge/胜率/日稳定性时必须提供 24 个数字 | 只输出 `edge_vs_da`，实际对账指标为空 |
| `prior24` / `prior_role_vol` | 可选；仅首场可填初始状态 | 首场缺省按 0；同一标的日后续场次**自动继承上一场模拟成交的净持仓/买卖量**，不读取真实交易结果 |
| `meta.as_of`（或 `as_of`） | 推荐提供（信号可得日） | 无法校验前视；建议按组织日填写 |
| `schema_version` | 可选，默认 `"1.0"` | 可省略；填写非 1.0 会被跳过 |
| `market_price24` / `market_volume24` | 可选；做相对市场 alpha 时需要 | 标的日全市场加权均价（元/MWh）/总成交量（MWh，24 点合并全天场次） |
| tick 其余字段 `bid_eff` / `trade_role` | 可选；`bid_eff` 缺省按 1，`trade_role` 缺省按空 | 业务上需要限制/方向角色时需提供 |

> 此时不需要自备 `actual_load24`（除非自定义策略需要）；`signals24/hints24` 仅展示用；`prior_r1_used` 可由回测框架自动跨场维护。
> 完整 JSON 结构见 `schemas/session.schema.json`，字段含义见 `INTERFACES.md`。

最小本地 JSON 可以理解为：

```json
{
  "schema_version": "1.0",
  "org_date": "2026-12-21",
  "target_date": "2026-12-24",
  "load24": ["24 个 MWh/小时数字"],
  "base24": ["24 个 MWh/小时数字"],
  "da_pred24": ["24 个元/MWh数字"],
  "advice24": ["24 个 buy/sell/空字符串"],
  "ticks": [
    {
      "ts": ["epoch 秒或 ISO 时间"],
      "time_code": 1,
      "ask1": 401.5, "bid1": 400.5,
      "ask1_vol": 4.0, "bid1_vol": 5.0,
      "buy_limit": 20.0, "sell_limit": 20.0
    }
  ],
  "meta": {"as_of": "2026-12-21"}
}
```

### 5.2 远端公共数据模式（服务器能拉到的不用提供）

使用 `ebbt login` + `--private-data` 时，**服务器公共数据已包含**：

- 场次日历/`org_date` 与 `target_date` 列表；
- 5s tick 盘口归档；
- `da_pred24`、`actual_da24`；
- `advice24`、`signals24`、`hints24`；
- 场次交易时间窗 `session_start/session_end`。

因此用户本地**最少只需要每个标的日的私有 JSON**：

| 私有字段 | 最少要求 | 说明 |
|---|---|---|
| `target_date` | 必填 `YYYY-MM-DD` | 与远程场次按标的日匹配 |
| `load24` | 必填 24 个数字（MWh/小时） | 预测用电量 |
| `base24` | 必填 24 个数字（MWh/小时） | 中长期底仓 |
| `org_date` | 可选 | 同一标的日多个场次需要区分时填写；否则按 target_date 通用 |
| `actual_load24` | 可选（引擎 V1 不直接用，自定义策略可用） | 24 个 MWh/小时 |
| `prior24` / `prior_eb24` | 可选；同一标的日 T2/非首场建议提供 | 前场能量块净持仓（远程公共数据默认按 0，不自动提供） |
| `prior_role_vol` | 可选 | 首场可填前场买/卖量；同一标的日后续场次自动由模拟上一场生成 |
| `prior_r1_used` | 可选 | 首场可填；后续场次由回测 runner 自动累计 |
| `schema_version` | 可选，默认 `"1.0"` | 非支持版本会被跳过 |
| `market_price24` / `market_volume24` | 可选；做相对市场 alpha 时需要 | 标的日全市场加权均价 / 总成交量（24 点；若服务端未提供可放这里） |

最小私有 JSON：

```json
{
  "schema_version": "1.0",
  "target_date": "2026-12-24",
  "load24": ["24 个 MWh/小时数字"],
  "base24": ["24 个 MWh/小时数字"]
}
```

因此远端模式下用户**不需要提供** tick、交易日历、`da_pred24`、`actual_da24`、`advice24`、`signals/hints`、场次时间窗——这些由服务器公共数据提供；但**必须提供 `load24` 和 `base24`**，且需要有效的只读 Token（`ebbt login`）。

多场次（同标的日 T1→T2）口径：**策略回测不读取真实能量块交易结果**；首场从 0（或可选初始值）开始，T1 模拟成交后自动把逐时点净持仓、上一场买卖量和 R1 累计量传给 T2。`prior24` 只表示首场可选起始状态，不要填真实历史成交结果来混入策略回测。

> 备注：远端公共数据当前对 `actual_da24` 有覆盖范围限制，缺失时 `ebt` 只输出模型口径 `edge_vs_da`，实际对账指标会为空；需要完整实际对账请使用本地完整数据或补齐对应日期数据。

## 6. 市场基准与相对 alpha（可选）

如果数据中包含标的日的全市场成交数据，回测会自动输出相对市场 alpha：

标准可选字段（target-day 全市场合并口径，同一标的日 T1/T2 共用一份）：

- `market_price24`：该标的日全市场 24 小时成交量加权均价（元/MWh，`null` 表示缺失）；
- `market_volume24`：该标的日全市场 24 小时总成交量（MWh，`null` 表示缺失）；
- 两者可放 session JSON，也可放远端模式的私有 JSON；缺失时 alpha 字段为 null，不影响回测。

计算口径（标的日聚合，**只保留一个 alpha，单位元/MWh**）：

```text
市场基准度电收益 e_mkt(D)
  = Σ_h Q_mkt(D,h) × (DA(D,h) − P_mkt(D,h)) ÷ Σ_h Q_mkt(D,h)   # 元/MWh
策略度电收益 e_strat(D)
  = 策略当日收益 ÷ Q_strat(D)                                   # 元/MWh
alpha(D) = e_strat(D) − e_mkt(D)                               # 元/MWh
```

- 分母：市场侧用市场当日总成交量 `Σ_h Q_mkt(D,h)`，策略侧用策略当日成交量 `Q_strat(D)`；
- `DA` 使用 `actual_da24`（实际日前价），不再输出模型 alpha / 金额 alpha 等重复版本；
- 默认 `DA − P_mkt` 为市场采购口径（能量块比日前便宜为正）；若需反号请明确说明；
- 输出字段：`daily.csv` 含 `strategy_unit_edge`、`market_unit_edge`、`market_vwap`、
  `market_qty_mwh`、`market_coverage_pct`、`alpha`（当天元/MWh）；
  `summary.json` 含 `alpha`（Q 加权，元/MWh）、`alpha_avg_daily`、`alpha_days`、
  `alpha_win_days`、`alpha_win_rate`、`alpha_sharpe_annualized`、`market_coverage_pct`。
- 市场字段缺失的日期不会伪造默认 0；会通过覆盖率和空值体现。

## 7. 标准输出与产物（AI 读取位置）

输出目录固定包含：

- `summary.json`：所有汇总指标 + `daily` + `stability` + `validation`
- `run_manifest.json`：参数、校验摘要、产物 SHA-256、复现命令
- `report.md`：可读报告
- `daily.csv` / `equity_curve.csv` / `equity_curve.svg`
- `trades.csv`、`sessions.csv`、`universe.csv`、`rules.csv`、`monthly.csv` 等

AI 复述数字时必须来自 `summary.json` 或命令 JSON 输出，不要估算、不要编造。
字段完整定义见 `INTERFACES.md` 第 3.4/5 节与 `schemas/manifest.schema.json`。

## 8. 常见故障排查

| 现象 | 处理 |
|---|---|
| `ebbt: command not found` | 确认已激活 venv 并执行 `python -m pip install -e .`；也可用 `python -m ebbt ...` |
| `validate` 输出 `usable: 0` | 查看 `skip_reason_counts`，按 `INTERFACES.md` 检查数据字段/单位/日期 |
| 提示 `存在前视` / `as_of > org_date` | 信号可得日晚于组织日，必须换正确日期的数据；不要绕过校验 |
| 提示 `不支持的数据 schema_version` | 数据 `schema_version` 只支持 `"1.0"`/`"1"`；更新数据文件或删除该字段（默认 1.0） |
| `chart` 报缺 pandas/plotly | `python -m pip install -e ".[viz]"`；或只运行 `run/show` |
| 远端 `401` | Token 无效/未登录；重新 `ebbt login --server ... --token ...` |
| 远端 SSL/证书错误 | 使用 用 `--ca-bundle <证书路径>` 指定（包内自带 `gcl-ca.crt`） |
| `build-native` 失败 | 正常，自动回退 Python；无需处理；设置 `CXX` 或安装编译器可启用 C++ |
| `chart` 说找不到场次数据 | `--data-dir` 指向错误；或该 run 是远端模式，需显式给 `--private-data/--server/--token` |
| `compare` 失败 | `--a/--b` 必须是 `run` 产物目录（含 `summary.json`/`run_manifest.json`） |

所有 CLI 错误写 stderr；退出码 `0` 成功、`1` 运行/IO 失败、`2` 用法错误（argparse）。

## 9. 用户给的是 Excel/CSV/其他格式数据怎么办（先确认再转换）

AI 可以帮用户转换为标准 JSON，但必须遵守：

1. 先确认：日期范围、时区（默认北京时间）、粒度（24 点小时 vs 96 点 15 分钟）、单位
   （MWh vs kWh vs MW）、字段含义、缺失值处理；
2. 24 点数据写入 `load24/base24/prior24/actual_load24/da_pred24`（每项为对应小时电量 MWh）；
   96 点 tick 必须保持 `time_code` 1..24 或 `slot` 0..23；
3. 后端字段必须匹配 [INTERFACES.md](INTERFACES.md) 与 `schemas/session.schema.json`；
   不要编造缺失 tick/价格/负荷；无法补齐的场次交给 `validate` 自动跳过并列明原因；
4. 转换后先跑 `ebbt validate --data-dir <目录>`，确认可用率与 0 前视后再回测；
5. 任何单位/映射不确定时，先向用户确认，不要凭猜测换算。

## 10. 安全、边界与诚实原则（AI 必须遵守）

- 不得把 Token、密码、真实客户数据写入仓库、报告或提交到 GitHub；
- 不得修改/删除用户原始数据；所有输出写到 `runs/` 或用户指定目录；
- 不得伪造回测结果或把历史回测收益承诺为未来收益；必须说明「历史回测不代表未来表现」；
- 失败时直接报告失败原因与 stderr，不要绕过校验或静默改参数；
- 只使用 `ebbt interfaces` / `INTERFACES.md` / `schemas/` 定义的标准接口，不调用内部私有路径。

## 11. 可直接复制给 AI 的开场提示词

```text
你是我的能量块回测执行助手。请严格按照仓库中的 AI_GUIDE.md 和 INTERFACES.md 操作，
不要要求我写代码；如果缺少必要信息，请用简单中文一次只问我一个问题。

背景：
- 仓库目录：<填写本地 eb-backtest 目录>
- 平台：<macOS / Windows / Linux>
- 数据方式：<本地完整数据目录 / 远端公共数据+本地私有目录>
- 若本地数据：数据目录=<路径>
- 若远端模式：服务器=<URL>，Token=<只读Token>，私有数据目录=<路径>
- 回测区间（可选）：<开始标的日> ~ <结束标的日>
- 输出目录：<runs/自定义名称>

请按以下顺序执行并把每步结果告诉我：
1. 检查 Python 版本并创建/激活虚拟环境，安装 eb-backtest（pip install -e ".[dev]"）；
2. 运行 `ebbt --version` 和 `ebbt interfaces` 确认接口；
3. 若我暂时没有真实数据，先用 examples/make_synthetic_dataset.py 生成 demo_data 跑通全流程；
4. 用 `ebbt validate` 校验我的数据，报告 usable/skipped/前视违规/跳过原因；若 usable=0 先暂停让我补数据；
5. 运行 `ebbt run --quiet` 并把 summary 中实际 Edge、度电、胜率、笔数、最大回撤等用通俗中文讲给我；
6. 运行 `ebbt show` 展示日稳定性，并运行 `ebbt chart` 给出 HTML 路径；
7. 若我要求做参数对比，用 `ebbt run --param ...` + `ebbt compare --json` 做 A/B 并解释结论；
8. 最后给我：输出目录、关键指标、警告/跳过原因、下一步建议。不要编造任何数字。
```

## 12. 用户验收清单（非技术版）

- [ ] `ebbt --version` 正常输出版本
- [ ] `ebbt interfaces` 输出了 `schema_version`、commands、schemas
- [ ] 数据校验 `usable > 0`，前视违规为 0
- [ ] `runs/` 下生成了 `summary.json` / `run_manifest.json` / `report.md` / `daily.csv`
- [ ] `ebbt show` 有稳定性和累计收益曲线
- [ ] `ebbt chart` 给出了可打开的 HTML 文件路径
- [ ] AI 用通俗中文解释了结果，并明确说明历史回测不代表未来收益
