# ebbt — 轻量事件驱动能量块回测库

`ebbt` 是一个面向售电公司/电力交易团队的轻量回测库：参考 Backtrader 的
**DataFeed → Strategy → Broker → Analyzer** 思路，但不引入其完整框架；底层行情回放与内置参考策略提供
可选的 **C++17 原生内核**加速（无编译器时自动退回纯 Python 实现）。

> 许可证：**PolyForm Noncommercial License 1.0.0**（非商业使用；商业用途需另行取得授权，见 `LICENSE`）。
> 仓库结构：`src/ebbt`（库源码） / `tests`（pytest） / `examples`（合成数据与自定义策略示例） / `.github/workflows/ci.yml`（pytest + C++ 编译 + wheel 构建）。

## 特性

- **事件驱动**：24 时点 5s tick 按 `ts` 全局排序回放，统一 snapshot；避免旧式“按时点顺序回放”的时间倒退问题；
- **通用数据接口**：`DataProvider` 协议 + 自带 `LocalJSONProvider`（场次 JSON 目录，任何公司只需按 schema 导入自己的数据）；
- **策略可插拔**：
  - 会话级 `StrategyAdapter`（一次拿整场，适合向量化/快速模拟）；
  - 逐 tick 的 `EventStrategy`（`on_tick` 返回 `OrderRequest`，Backtrader 风格，适合自定义策略）；
  - 内置参考策略 `v1`（能量块 R1–R8 规则，参数可调）；
- **模拟经纪商**：按当前卖1/买1即时成交，默认受盘口量/额度约束（`depth_cap` 可关闭），0.1 MWh 取整；
- **标准化产物**：`summary.json` / `run_manifest.json`（配置、参数、校验、产物 sha256、复现命令）/
  `report.md` / CSV 明细；
- **数据校验**：缺字段/空 tick/前视（`as_of > 组织日`）自动剔除并记录原因；
- **性能**：内置 `v1` 支持 C++ 原生内核（约 10× 于纯 Python 参考实现核心循环），首次使用自动编译；
- **对比**：`ebbt compare --a runA --b runB` 输出总体/分规则/分月差异。

## 安装

```bash
# 在独立仓库中
pip install .

# 开发模式
pip install -e ".[dev]"
pytest
```

依赖：Python >= 3.10、`numpy`。C++ 加速可选：需要 `clang++` / `g++`（不强制，缺失自动退回 Python）。

## 数据格式（LocalJSONProvider）

默认扫描 `<data-dir>/sessions/*.json`（没有 `sessions/` 子目录时扫描 `<data-dir>/*.json`）。
每个 JSON 描述一个“组织日 → 标的日”场次：

```json
{
  "org_date": "2026-12-21",
  "target_date": "2026-12-24",
  "session_start": "14:00",
  "session_end": "16:00",
  "load24": [12.1, "24 个数字（MWh/小时）"],
  "base24": [6.0, "24 个数字（中长期底仓 MWh/小时）"],
  "prior24": [0.0, "可选：前场能量块净持仓 24 点，默认 0"],
  "prior_role_vol": {"1": 0.0, "2": 0.0},
  "da_pred24": [401.2, "24 个数字/ null（日前预测价，用于 Edge 评估）"],
  "actual_da24": [399.5, "可选：24 个数字/ null（实际日前价）"],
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

字段说明：

| 字段 | 必填 | 说明 |
|---|---|---|
| `org_date` / `target_date` | 是 | 组织日/标的日 `YYYY-MM-DD`；stub 文件名也可包含 `org__target` |
| `load24` / `base24` | 是 | 24 个时段负荷预测 / 中长期底仓（MWh/小时） |
| `da_pred24` | 是（v1） | 24 点日前预测价；`null` 表示该时点无预测；用于 `edge_vs_da` |
| `ticks` / `hours` | 是 | tick 列表（`time_code` 1..24 或 `slot` 0..23）或 `hours: [{hour:0..23,ticks:[...]}]` |
| `actual_da24` | 否 | 实际日前价；缺失时成交不计入实际对账指标 |
| `advice24` | 否 | `"buy"` / `"sell"` / `""`；内置 v1 使用 |
| `prior24` / `prior_role_vol` | 否 | 前场持仓/前场买卖量，默认 0 |
| `meta.as_of`（或顶层 `as_of`） | 否 | 信号可得日；若晚于 `org_date` 会被判前视并跳过 |
| `session_start` / `session_end` | 否 | 场次时间窗；为空时以首笔 tick 为开盘且不设上界 |

tick 兼容别名：`sale_price1/salePrice1→ask1`、`buy_price1/buyPrice1→bid1`、
`sale_amount1→ask1_vol`、`buy_amount1→bid1_vol`、`buyEnergyLimit→buy_limit`、
`sellEnergyLimit→sell_limit`、`bidEffectiveNum→bid_eff`、`tradeRole→trade_role`。
`ts` 支持 epoch 秒或 ISO 字符串（无时区按北京时间）。

其他公司只需实现 `ebbt.providers.base.DataProvider`（三个方法：
`list_sessions` / `validate_session` / `load_session`）即可接入自己的数据库/CSV/API，
不需要改回测引擎。

## 命令行

```bash
# 1. 校验数据（就绪度/前视/跳过原因）
ebbt validate --data-dir ./my_sessions

# 2. 生成合成示例数据（仅用于试跑）
python examples/make_synthetic_dataset.py ./demo_data

# 3. 运行内置 V1 参考策略（默认参数）
ebbt run --data-dir ./demo_data --strategy v1 --out-dir ./run_default

# 参数覆盖（如 R5 阈值 10、R7 买1低于预测≥5）
ebbt run --data-dir ./demo_data --strategy v1 \
  --param r5_threshold=10 --param r7_bid_discount=5 --out-dir ./run_exp

# 4. A/B 对比
ebbt compare --a ./run_default --b ./run_exp --out ./compare_out

# 5. 预编译 C++ 内核（可选）
ebbt build-native
```

## Python API

```python
from ebbt import RunConfig, run_backtest, LocalJSONProvider

summary = run_backtest(RunConfig(
    data_dir="my_sessions",
    strategy="v1",
    start_target="2026-09-01",
    end_target="2026-12-24",
    out_dir="runs/v1_default",
    params={"r5_threshold": 10, "r7_bid_discount": 5},
))
print(summary["total_edge_vs_actual_da"], summary["edge_vs_actual_per_mwh"])
```

自定义数据源：

```python
from ebbt import run_backtest
from ebbt import RunConfig
from ebbt.providers.base import DataProvider
from ebbt.models import SessionBundle, SessionKey, SessionValidation

class MyProvider:
    def list_sessions(self, start_target=None, end_target=None, start_org=None, end_org=None):
        ...
    def validate_session(self, key: SessionKey) -> SessionValidation:
        ...
    def load_session(self, key: SessionKey) -> SessionBundle:
        ...

provider = MyProvider()
summary = run_backtest(RunConfig(data_dir="(custom)", strategy="v1",
                                 provider=provider, out_dir="runs/my"))
```

## 自定义逐 tick 策略（EventStrategy）

```python
from ebbt import RunConfig, run_backtest, OrderRequest
from ebbt.strategies import EventStrategy, register_event_strategy

class DipBuy(EventStrategy):
    id = "dip_buy"
    default_params = {"dip": 3.0, "amount": 1.0, "depth_cap": True,
                      "open_cooldown_sec": 120, "min_order_gap_sec": 10}
    allowed_params = set(default_params)

    def reset(self):
        self._done = set()

    def on_session_start(self, bundle, portfolio, params):
        self._done = set()
        self._da = list(bundle.da_pred24)

    def on_tick(self, event, snapshot, portfolio, params):
        slot = int(event["slot"])
        if slot in self._done or self._da[slot] is None:
            return None
        if event["ask1"] <= float(self._da[slot]) - float(params["dip"]):
            self._done.add(slot)
            return OrderRequest(slot=slot, action="buy",
                                amount=float(params["amount"]),
                                rule="DIP", reason="ask below forecast")
        return None

register_event_strategy(DipBuy())
run_backtest(RunConfig(data_dir="my_sessions", strategy="dip_buy"))
```

示例文件：`examples/custom_strategy.py`；运行：
`python examples/custom_strategy.py ./demo_data`。

事件循环细节：
- 每个 tick 到达时先更新对应时点 `MarketSnapshot`（未到达时点不可见，避免未来函数）；
- `on_tick` 返回 `None` / 单个 `OrderRequest` / 列表；
- 默认 `depth_cap=True`：单笔数量受 `ask1_vol/bid1_vol` 与 `buy_limit/sell_limit` 限制；
- 可选 `open_cooldown_sec`（开盘冷却）与 `min_order_gap_sec`（全局成交间隔）；
- 启动/结束/成交回调：`on_session_start` / `on_fill` / `on_session_end`。

## 内置参考策略 V1

默认参数（与内部实盘策略一致）：

| 参数 | 默认 | 说明 |
|---|---:|---|
| `r5_threshold` | 5.0 | R5 反向价差阈值（元/MWh） |
| `r7_bid_discount` | 0.0 | R7 中性偏买额外要求买1低于预测的幅度 |
| `neutral_skip_hours` | `"10-15"` | 中性买卖 R7/R8 不生效时段 |
| `r5_skip_hours` | `"10-15"` | 反向 R5 不生效时段 |
| `disabled_rules` | `[]` | 关闭指定规则，如 `"R3"` / `"R3,R7"` |
| `depth_cap` | `true` | 是否按盘口量/额度限制单笔量 |
| `allow_refill` | `true` | 同场同时点同方向是否允许分批补单 |
| `open_cooldown_sec` | 120 | 开盘冷却秒数 |
| `order_gap_sec` | 10 | 两次申报最小间隔秒数 |
| `strong_buy_amount` | 30.0 | R1 单笔强买上限（MWh） |

规则 R1–R8 细节见 `src/ebbt/v1_engine.py` 模块文档（与内部策略同口径；不含内部 R9 研究规则）。

## 远程公共数据模式（登录我方服务器）

其他售电公司不需要自备 tick / 交易日历 / 实际日前价 / 预测日前价 / advice24：
只需一个只读 API Token + 自己的私有数据（底仓 `base24`、预测用电 `load24`、可选实际用电 `actual_load24`）。

### 1. 管理员发放 API Token（按公司）

在服务器上执行（或在管理员本机通过 SSH）：

```bash
cd /home/ubuntu/gcl_app
venv/bin/python3 tools/console_server/ebbt_tokens.py create \
  --company partner_co --name "某售电公司回测"
# 输出 token 仅显示一次，服务端只保存 SHA-256；把 ebt_xxx 安全发给对应公司
# 吊销：... ebbt_tokens.py revoke --token-id tok_xxx
```

管理员 HTTP API（需管理员 `admin_secret` 签名/登录）：
`POST /api/ebbt/admin/tokens`（`{"company": "...", "name": "..."}`）、
`GET /api/ebbt/admin/tokens`、`POST /api/ebbt/admin/tokens/revoke`。

### 2. 公司侧登录并回测

```bash
# 登录（保存到 ~/.config/ebbt/credentials.json，权限 600）
ebbt login --server https://1.15.103.145/console \
  --token ebt_xxxxxxxxxxxxxxxx
# 包内已附带 gcl-ca.crt 作为额外信任根；如服务器证书更换可用 --ca-bundle <path> 覆盖

ebbt whoami   # 显示公司/权限范围
ebbt logout   # 清除本地凭据

# 本地私有数据：每份 JSON 只需自己的底仓/预测用电/实际用电
# ./my_company/private/2026-12-24.json 或 ./my_company/2026-12-24.json
ebbt run --private-data ./my_company \
  --start-target 2026-09-01 --end-target 2026-12-24 \
  --strategy v1 --out-dir ./run_my_company
```

私有数据 JSON 格式（按 `target_date` 匹配；也可写 `org_date` 精确匹配）：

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

### 3. 远程公共数据 API（只读，Bearer Token）

```text
GET /api/ebbt/common/me                      # Token 所属公司/权限
GET /api/ebbt/common/sessions?start_target=&end_target=
GET /api/ebbt/common/calendar
GET /api/ebbt/common/session/{org}__{target} # advice24/hints24/da_pred24/actual_da24/场次窗口
GET /api/ebbt/common/ticks/{org}__{target}   # 5s tick gzip JSON
```

服务端公共数据目录：`/home/ubuntu/gcl_app/数据/output/公共/eb_auto/backfill/`
（`boundary/` 364 场、`timesfm/` 364 场、`ticks/` 364 场、`actual_da/` 177 个标的日）。
Token 默认 scope=`common:read`，只能读取上述公共数据，不能调用上传/注册/写接口。
库端会把公共数据缓存在 `~/.cache/ebbt/remote/<server-hash>/`（可用 `EBT_CACHE_DIR` 覆盖），
重复运行不重复下载 tick/场次元数据。

## 输出产物

每次 `run` 在 `--out-dir` 生成：

- `summary.json`：总体 / 分规则 / 分月 / 规则×月 / 方向×月 + `validation`
- `run_manifest.json`：参数（请求+生效）、数据目录、校验统计、产物 sha256、复现命令
- `report.md`：可读报告
- `universe.csv`：全部场次就绪度/跳过原因/是否实测
- `sessions.csv`、`trades.csv`、`rules.csv`、`monthly.csv`、`rules_monthly.csv`、`directions_monthly.csv`

指标口径：
- `edge_vs_da` = 相对 `da_pred` 的价差收益（买入 `(da_pred - 成交价) × 量`；卖出 `(成交价 - da_pred) × 量`）；汇总 `edge_per_mwh = Σedge / Σ量`；
- `edge_vs_actual_da` 用 `actual_da24`，缺失时不计入实际对账；
- 实际胜率 = `edge_vs_actual_da > 0` 笔数 / 有实际价的笔数；
- 0.1 MWh 向下取整；即时按对手价成交。

## 原生 C++ 内核（可选）

- 源文件：`src/ebbt/native/core.cpp`（随包分发）；
- 缓存目录：`$EBT_NATIVE_CACHE` 或 `~/.cache/ebbt/`；首次运行/源码更新自动编译；
- 编译器：`CXX` 环境变量或 `clang++/g++/c++`；
- 编译失败/无编译器：自动退回 `v1_engine.run_v1_session_py`，结果逐字段一致；
- 预编译：`ebbt build-native`。

## 发布与开发检查

```bash
cd packages/ebbt
pytest -q
python -m pip wheel . --no-deps -w dist
# 确认 wheel 内含 ebbt/native/core.cpp，且不包含任何数据/凭据
unzip -l dist/eb_backtest-*.whl
```

- 本目录不包含内部 `config`、云端接口、TDengine 凭据、真实业务数据或内部 API token；
- 远程模式凭据仅存放用户本机 `~/.config/ebbt/credentials.json`（600）或环境变量，库代码不含任何 token；
- 许可证为 **PolyForm Noncommercial 1.0.0**（非商业）；公开仓库建议名 `eb-backtest`；
- ⚠ 若其他售电公司要把库用于商业经营/盈利，PolyForm Noncommercial 不允许，需要另签商业授权或采用双许可；
- 如需把内部实盘适配器/策略作为私有扩展，建议另建私有插件仓库通过
  `DataProvider` / `StrategyAdapter` 接入，而不是合入公共库。
