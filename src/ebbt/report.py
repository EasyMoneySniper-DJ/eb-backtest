# -*- coding: utf-8 -*-
"""标准产物写出与运行对比。

标准产物（输出目录内）：
  summary.json          聚合指标（总体/规则/月度/规则×月/方向×月）+ 校验摘要
  run_manifest.json     运行配置、参数、数据路径、校验摘要、产物 sha256、复现命令
  report.md             Markdown 报告（总览 + 规则 + 月度 + 校验/限定）
  universe.csv          全部日历场次及其就绪度/跳过原因（审计清单）
  sessions.csv          实际测试场次的逐场指标
  trades.csv            成交明细（含 edge_vs_da / edge_vs_actual_da）
  rules.csv / monthly.csv / rules_monthly.csv / directions_monthly.csv
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ebbt.version import __version__ as FRAMEWORK_VERSION

FRAMEWORK_NAME = "ebbt"

BJT = timezone(timedelta(hours=8))

TRADE_COLUMNS = [
    "org_date", "trade_date", "target_date", "month", "session_start", "session_end",
    "window_source", "hour", "time_code", "tick_time", "ts", "signal", "advice",
    "action", "rule", "da_pred", "ask1", "bid1", "trigger_px", "exec_px",
    "spread_at_trigger", "amount_mwh", "position_before", "position_after",
    "total_position_before", "total_position_after", "load_mwh", "base_mwh",
    "position_ratio_before", "position_ratio_after", "edge_vs_da", "actual_da",
    "edge_vs_actual_da", "reason", "strategy_id", "strategy_version",
]

SESSION_COLUMNS = [
    "org_date", "target_date", "lag", "has_actual_da", "orders", "buy_orders", "sell_orders",
    "turnover_mwh", "edge_vs_da", "edge_per_mwh", "actual_orders", "actual_turnover_mwh",
    "edge_vs_actual", "edge_vs_actual_per_mwh", "actual_wins", "win_rate_actual", "warnings",
]

RULE_COLUMNS = [
    "rule", "orders", "amount_mwh", "edge_vs_da", "degree_return_da",
    "actual_orders", "actual_amount_mwh", "actual_wins", "win_rate_actual",
    "win_rate_model", "edge_vs_actual", "degree_return_actual",
]

MONTHLY_COLUMNS = [
    "month", "sessions", "actual_sessions", "orders", "buy_orders", "sell_orders",
    "turnover_mwh", "edge_vs_da", "edge_per_mwh", "model_wins", "win_rate_model",
    "actual_orders", "actual_turnover_mwh", "edge_vs_actual", "edge_vs_actual_per_mwh",
    "actual_wins", "win_rate_actual",
]

RULE_MONTHLY_COLUMNS = [
    "month", "rule", "orders", "amount_mwh", "edge_vs_da", "degree_return_da",
    "actual_orders", "actual_amount_mwh", "actual_wins", "win_rate_actual",
    "edge_vs_actual", "degree_return_actual",
]

DIRECTION_MONTHLY_COLUMNS = [
    "month", "action", "orders", "amount_mwh", "edge_vs_da", "degree_return_da",
    "actual_orders", "actual_amount_mwh", "actual_wins", "win_rate_actual",
    "edge_vs_actual", "degree_return_actual",
]

UNIVERSE_COLUMNS = [
    "org_date", "target_date", "lag", "status", "tested", "skip_reason",
    "has_ticks", "has_boundary", "has_timesfm", "has_load24", "has_base24",
    "has_actual_da", "boundary_as_of", "timesfm_as_of", "window_start", "window_end",
]

DAILY_COLUMNS = [
    "target_date", "month", "sessions", "orders", "buy_orders", "sell_orders",
    "turnover_mwh", "edge_vs_da", "edge_vs_actual", "edge_vs_actual_per_mwh",
    "actual_orders", "actual_wins", "win_rate_actual",
    "cumulative_edge_vs_da", "cumulative_edge_vs_actual", "peak_edge_vs_actual",
    "drawdown_actual", "drawdown_pct",
    "strategy_unit_edge_actual", "strategy_unit_edge_model",
    "market_qty_mwh", "market_vwap", "market_unit_edge_actual", "market_unit_edge_model",
    "market_coverage_pct_actual", "market_coverage_pct_model",
    "market_baseline_actual", "market_baseline_model",
    "alpha_actual", "alpha_model", "alpha_unit_actual", "alpha_unit_model",
    "cumulative_alpha_actual", "cumulative_alpha_model",
]

EQUITY_COLUMNS = [
    "target_date", "edge_vs_actual", "cumulative_edge_vs_actual",
    "edge_vs_da", "cumulative_edge_vs_da", "drawdown_actual", "drawdown_pct",
    "alpha_actual", "cumulative_alpha_actual", "alpha_model", "cumulative_alpha_model",
]


def _now_iso() -> str:
    return datetime.now(BJT).isoformat(timespec="seconds")


def _write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if columns is None:
        columns = []
        seen: set[str] = set()
        for row in rows:
            for key in row:
                if key not in seen:
                    seen.add(key)
                    columns.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in columns})


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fmt2(v: Any, signed: bool = False) -> str:
    if v is None or v == "":
        return "-"
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{x:+.2f}" if signed else f"{x:.2f}"


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return out



def _write_equity_svg(path: Path, daily: list[dict[str, Any]]) -> None:
    """生成不依赖第三方库的累计收益 SVG（实际日前 Edge vs 模型 Edge）。"""
    rows = [r for r in (daily or []) if r.get("target_date")]
    width, height = 960, 420
    left, right, top, bottom = 78, 24, 36, 52
    plot_w = width - left - right
    plot_h = height - top - bottom
    if not rows:
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
            '<text x="24" y="40" font-family="sans-serif" font-size="16">暂无日度权益数据</text></svg>',
            encoding="utf-8",
        )
        return
    vals_a = [float(r.get("cumulative_edge_vs_actual") or 0.0) for r in rows]
    vals_m = [float(r.get("cumulative_edge_vs_da") or 0.0) for r in rows]
    allv = vals_a + vals_m + [0.0]
    lo, hi = min(allv), max(allv)
    if hi - lo < 1e-9:
        hi = lo + 1.0
    pad = (hi - lo) * 0.08
    lo -= pad
    hi += pad
    n = len(rows)
    def px(i: int) -> float:
        return left + (plot_w * (i / (n - 1) if n > 1 else 0.0))
    def py(v: float) -> float:
        return top + (hi - v) / (hi - lo) * plot_h
    def poly(vals: list[float]) -> str:
        return " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(vals))
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{left}" y="24" font-family="sans-serif" font-size="16" fill="#111827">累计 Edge 曲线（按标的日聚合）</text>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height - bottom}" stroke="#9ca3af" stroke-width="1"/>',
        f'<line x1="{left}" y1="{height - bottom}" x2="{width - right}" y2="{height - bottom}" stroke="#9ca3af" stroke-width="1"/>',
    ]
    # y ticks
    for frac in (0.0, 0.5, 1.0):
        val = lo + (hi - lo) * frac
        y = py(val)
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#6b7280">{val:,.0f}</text>')
    # zero line
    y0 = py(0.0)
    lines.append(f'<line x1="{left}" y1="{y0:.1f}" x2="{width - right}" y2="{y0:.1f}" stroke="#6b7280" stroke-width="1" stroke-dasharray="4 3"/>')
    # x ticks (up to 5)
    tick_idx = sorted({0, n - 1} | {int(round(n * k / 4.0)) for k in range(1, 4) if n > 1})
    for idx in tick_idx:
        if 0 <= idx < n:
            x = px(idx)
            lines.append(f'<line x1="{x:.1f}" y1="{height - bottom}" x2="{x:.1f}" y2="{height - bottom + 4}" stroke="#9ca3af"/>')
            label = str(rows[idx].get("target_date") or "")[5:]
            lines.append(f'<text x="{x:.1f}" y="{height - bottom + 20}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#6b7280">{label}</text>')
    # lines
    lines.append(f'<polyline fill="none" stroke="#cbd5e1" stroke-width="2" points="{poly(vals_m)}"/>')
    lines.append(f'<polyline fill="none" stroke="#2563eb" stroke-width="2.5" points="{poly(vals_a)}"/>')
    # legend / final summary
    last_a = vals_a[-1]
    last_m = vals_m[-1]
    lines.append(f'<line x1="{width - 300}" y1="{top + 4}" x2="{width - 280}" y2="{top + 4}" stroke="#2563eb" stroke-width="2.5"/>')
    lines.append(f'<text x="{width - 274}" y="{top + 8}" font-family="sans-serif" font-size="12" fill="#111827">实际日前 Edge 累计 ({last_a:,.0f})</text>')
    lines.append(f'<line x1="{width - 300}" y1="{top + 22}" x2="{width - 280}" y2="{top + 22}" stroke="#cbd5e1" stroke-width="2"/>')
    lines.append(f'<text x="{width - 274}" y="{top + 26}" font-family="sans-serif" font-size="12" fill="#6b7280">模型口径 Edge 累计 ({last_m:,.0f})</text>')
    lines.append('</svg>')
    path.write_text("\n".join(lines), encoding="utf-8")

def write_run_artifacts(
    out_dir: Path,
    *,
    summary: dict[str, Any],
    manifest: dict[str, Any],
    trades: list[dict[str, Any]],
    sessions: list[dict[str, Any]],
    universe: list[dict[str, Any]],
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ---- CSV ----
    _write_csv(out_dir / "universe.csv", universe, UNIVERSE_COLUMNS)
    _write_csv(out_dir / "sessions.csv", sessions, SESSION_COLUMNS)
    _write_csv(out_dir / "trades.csv", trades, TRADE_COLUMNS)
    _write_csv(out_dir / "rules.csv", summary.get("rule_summary") or [], RULE_COLUMNS)
    _write_csv(out_dir / "monthly.csv", summary.get("monthly") or [], MONTHLY_COLUMNS)
    _write_csv(out_dir / "rules_monthly.csv", summary.get("rules_monthly") or [], RULE_MONTHLY_COLUMNS)
    _write_csv(out_dir / "directions_monthly.csv",
               summary.get("directions_monthly") or [], DIRECTION_MONTHLY_COLUMNS)
    daily = summary.get("daily") or []
    _write_csv(out_dir / "daily.csv", daily, DAILY_COLUMNS)
    # 权益曲线 CSV 仅保留核心列
    equity_rows = [{k: r.get(k) for k in EQUITY_COLUMNS} for r in daily]
    _write_csv(out_dir / "equity_curve.csv", equity_rows, EQUITY_COLUMNS)
    _write_equity_svg(out_dir / "equity_curve.svg", daily)

    # ---- summary.json ----
    _write_json(out_dir / "summary.json", summary)

    # ---- report.md ----
    md: list[str] = [
        "# 能量块标准化回测报告",
        "",
        f"- 框架：{FRAMEWORK_NAME} v{FRAMEWORK_VERSION}",
        f"- 策略：{summary.get('strategy_id')} @ {summary.get('strategy_version')}（engine={summary.get('engine', 'legacy')}）",
        f"- 生成时间：{summary.get('created_at')}",
        f"- 区间：标的日 {summary.get('filters', {}).get('start_target')} ~ "
        f"{summary.get('filters', {}).get('end_target')}",
        f"- 场次：日历 {summary.get('universe_total')} → 可回测 {summary.get('sessions_tested')} "
        f"（跳过 {summary.get('sessions_skipped')}）",
        f"- 信号/数据目录：`{manifest.get('inputs', {}).get('signal_dir', '')}`",
        "",
        "## 总体指标",
        "",
    ]
    md += _table(
        ["指标", "数值"],
        [
            ["总委托 / 成交笔数", summary.get("total_orders", 0)],
            ["总成交量 (MWh)", _fmt2(summary.get("total_turnover_mwh"))],
            ["Edge vs TimesFM (元)", _fmt2(summary.get("total_edge_vs_da"))],
            ["Edge vs TimesFM 度电 (元/MWh)", _fmt2(summary.get("edge_per_mwh"))],
            ["实际日前 Edge (元)", _fmt2(summary.get("total_edge_vs_actual_da"))],
            ["实际日前度电 (元/MWh)", _fmt2(summary.get("edge_vs_actual_per_mwh"))],
            ["实际对账笔数 / 胜率",
             f"{summary.get('actual_orders', 0)} / "
             f"{(summary.get('win_rate_actual') or 0) * 100:.2f}%"
             if summary.get("actual_orders") else "0 / -"],
            ["模型口径胜率",
             f"{(summary.get('win_rate_model') or 0) * 100:.2f}%" if summary.get("win_rate_model") is not None else "-"],
        ],
    )
    md += ["", "## 分规则", ""]
    rule_rows = []
    for r in summary.get("rule_summary") or []:
        rule_rows.append([
            r.get("rule"), r.get("orders"), _fmt2(r.get("amount_mwh")),
            _fmt2(r.get("edge_vs_da")), _fmt2(r.get("degree_return_da"), True),
            r.get("actual_orders"),
            _fmt2(r.get("edge_vs_actual")),
            _fmt2(r.get("degree_return_actual"), True),
            f"{(r.get('win_rate_actual') or 0) * 100:.1f}%"
            if r.get("win_rate_actual") is not None else "-",
        ])
    md += _table(
        ["规则", "笔数", "量MWh", "Edge da", "度电 da", "对账笔数", "实际Edge", "实际度电", "实际胜率"],
        rule_rows,
    )
    md += ["", "## 分月", ""]
    month_rows = []
    for r in summary.get("monthly") or []:
        month_rows.append([
            r.get("month"), r.get("sessions"), r.get("orders"), _fmt2(r.get("turnover_mwh")),
            _fmt2(r.get("edge_vs_actual")), _fmt2(r.get("edge_vs_actual_per_mwh"), True),
            f"{(r.get('win_rate_actual') or 0) * 100:.1f}%"
            if r.get("win_rate_actual") is not None else "-",
            _fmt2(r.get("edge_per_mwh"), True),
        ])
    md += _table(
        ["月份", "场次", "笔数", "量MWh", "实际Edge", "实际度电", "胜率", "vsTF度电"],
        month_rows,
    )
    st = summary.get("stability") or {}
    if st:
        md += [
            "", "## 日稳定性与累计收益", "",
            f"> 口径：{st.get('basis', '')}；Sharpe/Sortino 无风险利率=0，252 交易日年化，样本标准差 ddof=1。",
            "",
        ]
        md += _table(
            ["指标", "数值"],
            [
                ["日度样本数", st.get("days", 0)],
                ["盈利日 / 亏损日 / 平盘日",
                 f"{st.get('win_days', 0)} / {st.get('loss_days', 0)} / {st.get('flat_days', 0)}"],
                ["盈利日占比",
                 f"{(st.get('win_day_rate') or 0) * 100:.1f}%" if st.get("win_day_rate") is not None else "-"],
                ["日均 / 中位日盈亏 (元)",
                 f"{_fmt2(st.get('avg_daily_edge'), True)} / {_fmt2(st.get('median_daily_edge'), True)}"],
                ["日盈亏标准差 (元)", _fmt2(st.get("std_daily_edge"))],
                ["Sharpe（年化，日盈亏）", _fmt2(st.get("sharpe_annualized"))],
                ["Sortino（年化，日盈亏）", _fmt2(st.get("sortino_annualized"))],
                ["最大回撤 (元)", _fmt2(st.get("max_drawdown"))],
                ["最大回撤/峰值",
                 f"{(st.get('max_drawdown_pct') or 0) * 100:.2f}%" if st.get("max_drawdown_pct") is not None else "-"],
                ["最大回撤区间",
                 f"{st.get('max_drawdown_start') or '-'} ~ {st.get('max_drawdown_end') or '-'}"],
                ["Profit Factor", _fmt2(st.get("profit_factor"))],
                ["最长连亏 / 连盈 (日)",
                 f"{st.get('longest_loss_streak', 0)} / {st.get('longest_win_streak', 0)}"],
                ["最佳 / 最差单日 (元)",
                 f"{_fmt2((st.get('best_day') or {}).get('edge'), True)} ({(st.get('best_day') or {}).get('date', '-')}) / "
                 f"{_fmt2((st.get('worst_day') or {}).get('edge'), True)} ({(st.get('worst_day') or {}).get('date', '-')})"],
            ],
        )
        md += [
            "", "![累计 Edge 曲线](equity_curve.svg)", "",
            "曲线数据见 `daily.csv` / `equity_curve.csv`（按标的日聚合，含累计权益与回撤）。",
        ]
        if st.get("alpha_days"):
            md += [
                "", "### 相对市场 alpha（标的日聚合，分母 Q_strat）", "",
                f"> 市场基准 = 标的日全市场总成交量加权均价相对 DA 的单位收益；"
                f"alpha = 策略当日收益 − 市场单位收益 × 策略当日成交量。",
                "",
            ]
            md += _table(
                ["指标", "数值"],
                [
                    ["有市场基准天数", st.get("alpha_days", 0)],
                    ["alpha 盈利日 / 占比",
                     f"{st.get('alpha_win_days', 0)} / "
                     f"{(st.get('alpha_win_rate') or 0) * 100:.1f}%"],
                    ["实际 alpha 合计 (元)", _fmt2(st.get("alpha_total_actual"), True)],
                    ["实际 alpha 度电 (元/MWh)", _fmt2(st.get("alpha_per_mwh_actual"), True)],
                    ["模型 alpha 合计 (元)", _fmt2(st.get("alpha_total_model"), True)],
                    ["模型 alpha 度电 (元/MWh)", _fmt2(st.get("alpha_per_mwh_model"), True)],
                    ["alpha Sharpe（年化）", _fmt2(st.get("alpha_sharpe_annualized"))],
                ],
            )
    val = summary.get("validation") or {}
    md += [
        "", "## 数据校验与限定", "",
        f"- 数据就绪度：日历 {val.get('universe_total')} 场，可用 {val.get('usable')}，"
        f"实测 {val.get('tested')}，跳过 {val.get('skipped')}",
        f"- 跳过原因：`{json.dumps(val.get('skip_reason_counts') or {}, ensure_ascii=False)}`",
        f"- 前视守卫：{val.get('as_of_policy', 'as_of <= 组织日')}；违规 {len(val.get('lookahead_violations') or [])} 条",
        f"- tick 时段告警（仅告警不截断）：{len(val.get('window_warnings') or [])} 条",
        "- 成交假设：盘口归档按卖1/买1当笔价格全额成交，不含十档深度/手续费/冲击成本；",
        "  成交数量按 0.1 MWh 向下取整；开盘冷却与挂单间隔遵循策略口径。",
        "- 仓位口径：仓位% = (中长期底仓 + 能量块净持仓) / 负荷预测；100% = 总持仓等于负荷预测。",
    ]
    if val.get("window_warnings"):
        md.append("- 时段告警明细见 `sessions.csv` 的 `warnings` 列。")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # ---- manifest（含产物 sha256）----
    artifact_names = [
        "summary.json", "report.md", "universe.csv", "sessions.csv", "trades.csv",
        "rules.csv", "monthly.csv", "rules_monthly.csv", "directions_monthly.csv",
        "daily.csv", "equity_curve.csv", "equity_curve.svg",
    ]
    artifacts = {}
    for name in artifact_names:
        p = out_dir / name
        if p.is_file():
            artifacts[name] = {"bytes": p.stat().st_size, "sha256": _sha256_file(p)}
    manifest = dict(manifest)
    manifest["artifacts"] = artifacts
    manifest["generated_at"] = _now_iso()
    _write_json(out_dir / "run_manifest.json", manifest)
    return manifest


def compare_runs(dir_a: str | Path, dir_b: str | Path, out_dir: str | Path | None = None) -> dict[str, Any]:
    """对比两个标准回测目录的 summary.json，输出总体/分规则/分月差异。"""
    pa, pb = Path(dir_a), Path(dir_b)
    sa = json.loads((pa / "summary.json").read_text(encoding="utf-8"))
    sb = json.loads((pb / "summary.json").read_text(encoding="utf-8"))
    keys = [
        "sessions_tested", "total_orders", "total_turnover_mwh", "total_edge_vs_da",
        "edge_per_mwh", "total_edge_vs_actual_da", "edge_vs_actual_per_mwh",
        "actual_orders", "actual_wins", "win_rate_actual", "win_rate_model",
        "sharpe_daily", "max_drawdown_actual", "win_day_rate", "profit_factor",
        "market_alpha_total_actual", "market_alpha_per_mwh_actual",
        "market_alpha_win_rate", "market_coverage_pct",
    ]
    overall = []
    for k in keys:
        a, b = sa.get(k), sb.get(k)
        delta = None
        if a is None and b is None:
            delta = 0.0
        elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
            delta = round(b - a, 4)
        overall.append({"metric": k, "a": a, "b": b, "delta": delta})

    def _index(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
        return {str(r.get(key)): r for r in rows or []}

    ra, rb = _index(sa.get("rule_summary"), "rule"), _index(sb.get("rule_summary"), "rule")
    rules = []
    for rule in sorted(set(ra) | set(rb)):
        x, y = ra.get(rule) or {}, rb.get(rule) or {}
        def _d(field: str) -> Any:
            v1v, v2v = x.get(field), y.get(field)
            return round(v2v - v1v, 4) if isinstance(v1v, (int, float)) and isinstance(v2v, (int, float)) else None
        rules.append({
            "rule": rule,
            "orders_a": x.get("orders"), "orders_b": y.get("orders"), "orders_delta": _d("orders"),
            "amount_a": x.get("amount_mwh"), "amount_b": y.get("amount_mwh"), "amount_delta": _d("amount_mwh"),
            "edge_actual_a": x.get("edge_vs_actual"), "edge_actual_b": y.get("edge_vs_actual"),
            "edge_actual_delta": _d("edge_vs_actual"),
            "degree_actual_a": x.get("degree_return_actual"),
            "degree_actual_b": y.get("degree_return_actual"),
            "degree_actual_delta": _d("degree_return_actual"),
        })
    ma, mb = _index(sa.get("monthly"), "month"), _index(sb.get("monthly"), "month")
    monthly = []
    for month in sorted(set(ma) | set(mb)):
        x, y = ma.get(month) or {}, mb.get(month) or {}
        def _dm(field: str) -> Any:
            v1v, v2v = x.get(field), y.get(field)
            return round(v2v - v1v, 4) if isinstance(v1v, (int, float)) and isinstance(v2v, (int, float)) else None
        monthly.append({
            "month": month,
            "orders_a": x.get("orders"), "orders_b": y.get("orders"), "orders_delta": _dm("orders"),
            "edge_actual_a": x.get("edge_vs_actual"), "edge_actual_b": y.get("edge_vs_actual"),
            "edge_actual_delta": _dm("edge_vs_actual"),
            "degree_actual_a": x.get("edge_vs_actual_per_mwh"),
            "degree_actual_b": y.get("edge_vs_actual_per_mwh"),
            "degree_actual_delta": _dm("edge_vs_actual_per_mwh"),
        })
    comp = {
        "a": {"dir": str(pa), "strategy": sa.get("strategy_id"), "params": sa.get("params"),
              "created_at": sa.get("created_at")},
        "b": {"dir": str(pb), "strategy": sb.get("strategy_id"), "params": sb.get("params"),
              "created_at": sb.get("created_at")},
        "overall": overall,
        "rules": rules,
        "monthly": monthly,
        "generated_at": _now_iso(),
    }
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        _write_json(od / "comparison.json", comp)
        _write_csv(od / "comparison_overall.csv", overall)
        _write_csv(od / "comparison_rules.csv", rules)
        _write_csv(od / "comparison_monthly.csv", monthly)
    return comp


def comparison_markdown(comp: dict[str, Any]) -> str:
    lines = [
        "# 回测对比",
        "",
        f"- A：`{comp['a']['dir']}`（{comp['a'].get('strategy')}）",
        f"- B：`{comp['b']['dir']}`（{comp['b'].get('strategy')}）",
        "",
        "## 总体",
        "",
    ]
    lines += _table(["指标", "A", "B", "差异"],
                    [[r["metric"], r["a"], r["b"], r["delta"]] for r in comp["overall"]])
    lines += ["", "## 分规则", ""]
    lines += _table(
        ["规则", "笔数A", "笔数B", "实际Edge A", "实际Edge B", "Edge差异", "实际度电A", "实际度电B", "度电差异"],
        [[r["rule"], r["orders_a"], r["orders_b"], r["edge_actual_a"], r["edge_actual_b"],
          r["edge_actual_delta"], r["degree_actual_a"], r["degree_actual_b"], r["degree_actual_delta"]]
         for r in comp["rules"]],
    )
    lines += ["", "## 分月", ""]
    lines += _table(
        ["月份", "笔数A", "笔数B", "实际Edge A", "实际Edge B", "Edge差异", "实际度电A", "实际度电B", "度电差异"],
        [[r["month"], r["orders_a"], r["orders_b"], r["edge_actual_a"], r["edge_actual_b"],
          r["edge_actual_delta"], r["degree_actual_a"], r["degree_actual_b"], r["degree_actual_delta"]]
         for r in comp["monthly"]],
    )
    return "\n".join(lines) + "\n"
