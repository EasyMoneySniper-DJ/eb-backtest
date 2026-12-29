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
5. **输出目录**：建议 `runs/<日期>_<说明>`（AI 自动创建，不要覆盖旧结果）。

> 不要让用户手工改代码；不要让用户粘贴 Token 到公开场合；不要把 Token 写入仓库文件。
> 若数据不是标准 JSON，见第 6 节，先确认字段和单位再转换。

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

## 4. 标准输出与产物（AI 读取位置）

输出目录固定包含：

- `summary.json`：所有汇总指标 + `daily` + `stability` + `validation`
- `run_manifest.json`：参数、校验摘要、产物 SHA-256、复现命令
- `report.md`：可读报告
- `daily.csv` / `equity_curve.csv` / `equity_curve.svg`
- `trades.csv`、`sessions.csv`、`universe.csv`、`rules.csv`、`monthly.csv` 等

AI 复述数字时必须来自 `summary.json` 或命令 JSON 输出，不要估算、不要编造。
字段完整定义见 `INTERFACES.md` 第 3.4/5 节与 `schemas/manifest.schema.json`。

## 5. 常见故障排查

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

## 6. 用户给的是 Excel/CSV/其他格式数据怎么办（先确认再转换）

AI 可以帮用户转换为标准 JSON，但必须遵守：

1. 先确认：日期范围、时区（默认北京时间）、粒度（24 点小时 vs 96 点 15 分钟）、单位
   （MWh vs kWh vs MW）、字段含义、缺失值处理；
2. 24 点数据写入 `load24/base24/prior24/actual_load24/da_pred24`（每项为对应小时电量 MWh）；
   96 点 tick 必须保持 `time_code` 1..24 或 `slot` 0..23；
3. 后端字段必须匹配 [INTERFACES.md](INTERFACES.md) 与 `schemas/session.schema.json`；
   不要编造缺失 tick/价格/负荷；无法补齐的场次交给 `validate` 自动跳过并列明原因；
4. 转换后先跑 `ebbt validate --data-dir <目录>`，确认可用率与 0 前视后再回测；
5. 任何单位/映射不确定时，先向用户确认，不要凭猜测换算。

## 7. 安全、边界与诚实原则（AI 必须遵守）

- 不得把 Token、密码、真实客户数据写入仓库、报告或提交到 GitHub；
- 不得修改/删除用户原始数据；所有输出写到 `runs/` 或用户指定目录；
- 不得伪造回测结果或把历史回测收益承诺为未来收益；必须说明「历史回测不代表未来表现」；
- 失败时直接报告失败原因与 stderr，不要绕过校验或静默改参数；
- 只使用 `ebbt interfaces` / `INTERFACES.md` / `schemas/` 定义的标准接口，不调用内部私有路径。

## 8. 可直接复制给 AI 的开场提示词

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

## 9. 用户验收清单（非技术版）

- [ ] `ebbt --version` 正常输出版本
- [ ] `ebbt interfaces` 输出了 `schema_version`、commands、schemas
- [ ] 数据校验 `usable > 0`，前视违规为 0
- [ ] `runs/` 下生成了 `summary.json` / `run_manifest.json` / `report.md` / `daily.csv`
- [ ] `ebbt show` 有稳定性和累计收益曲线
- [ ] `ebbt chart` 给出了可打开的 HTML 文件路径
- [ ] AI 用通俗中文解释了结果，并明确说明历史回测不代表未来收益
