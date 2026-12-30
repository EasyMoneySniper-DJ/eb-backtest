# ebbt 标准接口规范（INTERFACES）

> 版本：`SCHEMA_VERSION = "1.0"` ｜ 适用库：`eb-backtest`（模块 `ebbt`）
>
> 本文件是数据、Python API、策略、CLI、运行产物与远端公共数据接口的**唯一标准契约**。
> 机器可读清单：运行 `ebbt interfaces`；JSON Schema 随包分发于 `ebbt/schemas/`。

## 1. 通用约定

| 项目 | 标准 |
|---|---|
| 日期 | `YYYY-MM-DD`（本地日，Asia/Shanghai） |
| 时间 | `HH:MM` 或 `HH:MM:SS`，Asia/Shanghai |
| tick 时间戳 `ts` | epoch 秒（number）或 ISO 字符串；无时区按北京时间解释 |
| 时点编号 | `slot` 为 0..23（代码内部）；`time_code` 为 1..24（业务口径，等于 `slot + 1`） |
| 电量单位 | MWh；`load24/base24/prior24/actual_load24` 为 MWh/小时（24 点小时电量）；`prior_r1_used` 为 MWh |
| 价格单位 | 元/MWh |
| 盘口数量 | MWh；`ask1_vol/bid1_vol/buy_limit/sell_limit` 均为 MWh |
| 空值 | JSON `null`；不要用 `NaN`、`--`、空字符串代替数值缺失 |
| 编码 | UTF-8；CSV 带 BOM（utf-8-sig） |
| 扩展性 | 消费方应忽略未知字段；破坏兼容的变更必须提升版本与 `schema_version` |

## 2. 数据契约（JSON Schema）

Schema 目录：`src/ebbt/schemas/`（安装后在 `ebbt/schemas/`；可用 `python -c "from ebbt.interfaces import SCHEMA_DIR; print(SCHEMA_DIR)"` 查看）。

- `session.schema.json`：完整场次输入（`LocalJSONProvider` / `RemoteCommonProvider` 合并后）
- `private.schema.json`：公司私有数据（`LocalPrivateProvider`）
- `manifest.schema.json`：运行产物 `run_manifest.json`

### 2.1 完整场次 JSON（session）

缺失或非法的场次会被 `validate` 标记 `skipped`，不会静默进入回测。

必填字段：

| 字段 | 类型 | 含义 |
|---|---|---|
| `org_date` | string | 组织日；信号可得日 |
| `target_date` | string | 标的日 |
| `load24` | number[24] | 预测用电量，MWh/小时 |
| `base24` | number[24] | 中长期底仓，MWh/小时 |
| `da_pred24` | (number\|null)[24] | 日前预测价，元/MWh；V1 规则使用 |
| `ticks` 或 `hours` | array | 5s 盘口 tick，二选一 |

可选字段：

| 字段 | 类型 | 默认 | 含义 |
|---|---|---|---|
| `schema_version` | string | `"1.0"` | 仅支持 `"1.0"` / `"1"`；其它值 fail-closed 跳过 |
| `session_start` / `session_end` | `HH:MM` | 空 | 场次交易时段；为空以首笔 tick 为开盘且不设上界 |
| `prior24` | number[24] | 0 | 首场可选初始前场能量块净持仓（MWh/小时）；同标的日后续场次由 runner 继承上一场模拟成交，不读取真实交易结果 |
| `prior_role_vol` | `{"1": number, "2": number}` | 0 | 首场可选上一场买/卖成交量；后续场次由 runner 用上一场模拟成交覆盖 |
| `prior_r1_used` | `{slot: number}` | `{}` | 同标的日前序场次 R1 已买量（T1/T2 共享 30MWh 额度；runner 自动累计模拟值） |
| `advice24` | string[24] | `""` | `buy` / `sell` / `""` |
| `actual_da24` | (number\|null)[24] | null | 实际日前价（实际对账指标用） |
| `actual_load24` | (number\|null)[24] | null | 实际用电（展示/对照用） |
| `signals24` / `hints24` | string[] | `[]` | 展示字段 |
| `meta` | object | `{}` | `meta.as_of` 为信号可得日；晚于 `org_date` 触发前视 fail-closed |
| `as_of` | string | — | 等价于 `meta.as_of` |
| `market_price24` | (number\|null)[24] | null | 可选：标的日全市场成交量加权均价（元/MWh），所有场次合并 |
| `market_volume24` | (number\|null)[24] | null | 可选：标的日全市场总成交量（MWh），所有场次合并 |

`ticks` 标准结构（平铺）：

```json
{
  "schema_version": "1.0",
  "org_date": "2026-12-21",
  "target_date": "2026-12-24",
  "session_start": "14:00",
  "session_end": "16:00",
  "load24": [12.1, "..."],
  "base24": [6.0, "..."],
  "prior24": [0.0, "..."],
  "prior_role_vol": {"1": 0.0, "2": 0.0},
  "da_pred24": [401.2, "..."],
  "actual_da24": [399.5, "..."],
  "advice24": ["buy", "", "sell", "..."],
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

`ticks` 也支持 `hours: [{"hour": 0..23, "ticks": [...]}]`。规范化字段：
`ts, slot/time_code, ask1, bid1, ask1_vol, bid1_vol, buy_limit, sell_limit, bid_eff, trade_role`。
兼容别名：`sale_price1/salePrice1→ask1`、`buy_price1/buyPrice1→bid1`、
`sale_amount1→ask1_vol`、`buy_amount1→bid1_vol`、`buyEnergyLimit→buy_limit`、
`sellEnergyLimit→sell_limit`、`bidEffectiveNum→bid_eff`、`tradeRole→trade_role`。

### 2.2 私有 JSON（private）

`LocalPrivateProvider` / 远端模式使用；按 `target_date` 匹配，也可显式 `org_date` 精确匹配。

必填：`target_date`, `load24`, `base24`；可选：`schema_version`, `org_date`, `actual_load24`,
`prior24`, `prior_eb24`, `prior_role_vol`, `prior_r1_used`, `market_price24`,
`market_volume24`, `meta`。单位口径同 2.1。

### 2.3 数据校验与标准跳过原因

`DataProvider.validate_session(key)` 返回 `SessionValidation`：

- `status ∈ {"usable", "skipped"}`
- `skip_reason` 为标准文案（如 `缺 load24（24 点负荷）`、`缺 base24（24 点中长期底仓）`、
  `缺 da_pred24（日前预测价）`、`缺 tick（ticks/hours 为空）`、
  `信号存在前视（as_of > 组织日）`、`不支持的数据 schema_version`）
- 前视策略：**fail-closed**，`as_of > org_date` 必跳过并在 `lookahead_violations` 记录。

## 3. Python API 标准

公共导出（`from ebbt import ...`；完整清单见 `ebbt interfaces`）：

- 模型：`SessionKey`, `SessionBundle`, `TickSeries`, `SessionValidation`
- 数据源：`DataProvider`, `LocalJSONProvider`, `LocalPrivateProvider`, `RemoteCommonProvider`,
  `CompositeProvider`, `RemoteError`
- 运行：`RunConfig`, `run_backtest`
- 策略：`StrategyAdapter`, `EventStrategy`, `OrderRequest`, `MarketSnapshot`, `Portfolio`,
  `SimBroker`, `get_strategy`, `list_strategies`, `register_strategy`, `register_event_strategy`
- 元信息：`__version__`, `SCHEMA_VERSION`, `interface_manifest()`

### 3.1 `DataProvider` 协议（runtime-checkable）

```python
class DataProvider(Protocol):
    def list_sessions(self, start_target=None, end_target=None,
                      start_org=None, end_org=None) -> list[SessionKey]: ...
    def validate_session(self, key: SessionKey) -> SessionValidation: ...
    def load_session(self, key: SessionKey) -> SessionBundle: ...
```

约定：只读；同参数 `list_sessions` 返回确定顺序；`validate_session` 不得返回 usable 后又加载失败；
`load_session` 返回完整 24 点数组与已按 `(ts, slot)` 全局排序的 `TickSeries`。

### 3.2 `StrategyAdapter`（会话级策略）

```python
class MyStrategy(StrategyAdapter):
    id = "my_strategy"               # 唯一标识
    display_name = "..."            # 人类可读
    version = "0.1.0"
    default_params = {"threshold": 5.0}
    allowed_params = {"threshold"}

    def run_session(self, bundle, params) -> list[dict]: ...
```

`run_backtest` 会调用 `normalize_params(params)` 校验/合并默认参数并调用 `reset()` 后逐场 `run_session`。
返回的每笔成交至少包含标准字段：
`org_date, target_date, month, hour(0..23), time_code(1..24), action("buy"|"sell"), rule,
ts, exec_px, amount_mwh, da_pred, actual_da, edge_vs_da, edge_vs_actual_da, reason`。

### 3.3 `EventStrategy`（逐 tick 策略）

```python
class MyEvent(EventStrategy):
    id = "my_event"
    default_params = {"depth_cap": True, "open_cooldown_sec": 0, "min_order_gap_sec": 0}
    allowed_params = set(default_params)
    def on_tick(self, event, snapshot, portfolio, params):
        return OrderRequest(slot=..., action="buy"|"sell", amount=..., rule=..., reason=...)
```

回调：`on_session_start(bundle, portfolio, params)` / `on_tick(...)` / `on_fill(trade, portfolio, params)` /
`on_session_end(bundle, portfolio, params)`。`on_tick` 可返回 `None`、单个 `OrderRequest` 或列表。

### 3.4 `RunConfig` 与 `run_backtest`

`RunConfig` 字段：`data_dir, strategy="v1", start_target, end_target, start_org, end_org, out_dir, params, provider`。
`run_backtest(config, verbose=True) -> dict` 返回 `summary` 字典（含 `_output_dir`）；
返回结构包含：

- 标识：`framework`, `framework_version`, `schema_version`, `run_id`, `created_at`,
  `strategy_id`, `strategy_version`, `engine`, `params`, `filters`
- 汇总：`total_orders`, `total_turnover_mwh`, `total_edge_vs_da`, `edge_per_mwh`,
  `total_edge_vs_actual_da`, `edge_vs_actual_per_mwh`, `actual_orders`, `actual_wins`,
  `win_rate_actual`, `win_rate_model`, `model_wins`, `buy_orders`, `sell_orders`
- 稳定性：`daily`, `stability`, `sharpe_daily`, `max_drawdown_actual`, `win_day_rate`,
  `profit_factor`
- 市场基准/alpha（仅一个 alpha，元/MWh）：`alpha`, `alpha_avg_daily`, `alpha_days`,
  `alpha_win_days`, `alpha_win_rate`, `alpha_sharpe_annualized`, `market_coverage_pct`；
  日度 `daily.csv` 含 `strategy_unit_edge`, `market_unit_edge`, `market_vwap`,
  `market_qty_mwh`, `market_coverage_pct`, `alpha`
- 分解：`rule_summary`, `monthly`, `rules_monthly`, `directions_monthly`, `overall`, `validation`
- `validation`：`universe_total`, `usable`, `tested`, `skipped`, `skip_reason_counts`,
  `lookahead_violations`, `window_warnings`, `warnings`, `errors`

## 4. CLI 标准

可执行：`ebbt`（`pip install .` 或 `pip install -e .` 后）。

| 命令 | 作用 | 标准输出 | 失败退出码 |
|---|---|---|---|
| `ebbt run` | 运行回测并写产物 | `--quiet` 时仅输出单个 JSON summary；默认含进度日志 | 1 |
| `ebbt validate` | 数据就绪度/前视校验 | 单个 JSON（含 `framework/framework_version/schema_version/usable/skipped/skip_reason_counts/lookahead_violations`） | 1（用法/读取错误） |
| `ebbt compare` | 对比两个 run | 默认 Markdown；`--json` 输出 JSON | 1 |
| `ebbt show` | 终端日稳定性/权益曲线 | 文本报告 | 1 |
| `ebbt chart` | 单标的日 Plotly HTML | 输出 HTML 文件绝对路径一行 | 1 |
| `ebbt interfaces` | 机器可读接口清单 | JSON | 0 |
| `ebbt strategies` | 列出策略 | 每行 `id: display_name @ version (params=[...])` | 0 |
| `ebbt build-native` | 预编译 C++ 内核 | `OK ...` / `FAIL ...` | 0 / 1 |
| `ebbt login/logout/whoami` | 远端只读凭据 | 文本 / JSON（whoami） | 0 / 1 |

通用参数：

- `--data-dir DIR`：本地完整场次（`DIR/sessions/*.json` 或 `DIR/*.json`）
- `--private-data DIR` + `--server URL --token TOKEN [--ca-bundle PATH]`：远端公共数据 + 本地私有数据
- `--start-target/--end-target/--start-org/--end-org`：日期过滤
- `--strategy-module FILE.py`（可重复）：加载自定义策略插件文件；文件内调用 `register_event_strategy` / `register_strategy` 后即可用 `--strategy <id>` 运行
- `--param KEY=VALUE`（可重复）：策略参数覆盖；未知参数报错
- `--out-dir DIR`：产物目录
- 退出码：`0` 成功；`1` 运行/IO/校验失败；`2` argparse 用法错误
- 机器可读约定：需要稳定 JSON 时优先使用 `ebbt interfaces`、`ebbt validate`、
  `ebbt run --quiet`、`ebbt compare --json`；错误信息写 stderr。

## 5. 标准产物

每次 `run` 写入 `--out-dir`：

| 文件 | 说明 |
|---|---|
| `summary.json` | 标准汇总（字段见 3.4；含 `daily`/`stability`） |
| `run_manifest.json` | 复现清单（见 `schemas/manifest.schema.json`：框架/策略/请求与生效参数/校验摘要/产物 sha256/复现命令） |
| `report.md` | 可读 Markdown 报告（含日稳定性章节与权益 SVG 引用） |
| `universe.csv` | 全部场次与就绪度/跳过原因/是否实测 |
| `sessions.csv` | 实测场次指标 |
| `trades.csv` | 标准成交明细（见 3.2 字段） |
| `rules.csv` / `monthly.csv` / `rules_monthly.csv` / `directions_monthly.csv` | 聚合明细 |
| `daily.csv` / `equity_curve.csv` / `equity_curve.svg` | 按标的日聚合、累计权益、回撤 |

> 市场基准 alpha（单一单位 alpha，元/MWh）：`e_mkt = Σ Q_mkt_h(DA_h−P_mkt_h)/ΣQ_mkt_h`
> （市场当日度电收益），`e_strat = 策略当日 edge / Q_strat`，`alpha = e_strat − e_mkt`。
> `market_price24 / market_volume24` 缺失时 alpha 为 null，不伪造数据。详见 `AI_GUIDE.md` 第 6 节。

## 6. 远端公共数据接口（可选）

鉴权：`Authorization: Bearer ebt_...`（只读 `common:read`）。

```text
GET /api/ebbt/common/me
GET /api/ebbt/common/sessions?start_target=&end_target=
GET /api/ebbt/common/calendar
GET /api/ebbt/common/session/{org}__{target}
GET /api/ebbt/common/ticks/{org}__{target}
```

约定：`/session/{org}__{target}` 返回 `advice24/hints24/da_pred24/actual_da24` 与场次窗口；
`/ticks/{org}__{target}` 返回 gzip JSON（`hours` 结构，字段同 2.1）。`401` 表示 token 缺失/失效；
`400` 表示前视或参数不合法。结果缓存于 `~/.cache/ebbt/remote/<server-hash>/`（`EBT_CACHE_DIR` 可覆盖）。

> 自定义因子策略：实现 `EventStrategy` 后调用 `register_event_strategy`，通过 `ebbt run --strategy-module <文件.py> --strategy <id> --param ...` 加载；最小数据要求详见 `AI_GUIDE.md` 第 5 节。

## 7. 兼容性与版本

- `SCHEMA_VERSION="1.0"` 约束数据契约与标准产物字段；新增可选字段不改变主版本，
  删除/改名/改语义必须提升版本并在 `CHANGELOG.md` 说明。
- `ebbt interfaces` 输出的 `version/schema_version/python_exports/schemas/artifacts/strategies`
  是自动化工具（含 AI Agent）应读取的机器可读清单。
