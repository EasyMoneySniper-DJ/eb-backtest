# -*- coding: utf-8 -*-
"""终端展示：回测日稳定性、累计 Edge 曲线（Braille）与最近日明细。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_BRAILLE_DOTS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def _fmt(v: Any, signed: bool = False) -> str:
    if v is None or v == "":
        return "-"
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{x:+,.2f}" if signed else f"{x:,.2f}"


def _fmt0(v: Any, signed: bool = False) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "-"
    return f"{x:+,.0f}" if signed else f"{x:,.0f}"


def braille_chart(rows: list[dict[str, Any]], *, cols: int = 78, rows_h: int = 15,
                  value_key: str = "cumulative_edge_vs_actual",
                  date_key: str = "target_date",
                  title: str = "累计实际日前 Edge") -> str:
    """用 Unicode Braille 在终端绘制累计权益折线（无第三方依赖）。"""
    pts = [(str(r.get(date_key) or ""), float(r.get(value_key) or 0.0)) for r in rows]
    if not pts:
        return f"{title}：暂无数据"
    cols = max(20, int(cols))
    rows_h = max(6, int(rows_h))
    dot_w, dot_h = cols * 2, rows_h * 4
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        hi = lo + 1.0
    span = hi - lo
    # 上下各留一点余量
    pad = span * 0.06
    lo -= pad
    hi += pad
    span = hi - lo
    canvas = [[0] * cols for _ in range(rows_h)]

    def to_dot(i: int, v: float) -> tuple[int, int]:
        if len(pts) == 1:
            x = dot_w // 2
        else:
            x = int(round(i * (dot_w - 1) / (len(pts) - 1)))
        y = int(round((hi - v) / span * (dot_h - 1)))
        x = max(0, min(dot_w - 1, x))
        y = max(0, min(dot_h - 1, y))
        return x, y

    def plot_dot(x: int, y: int) -> None:
        cx, cy = x // 2, y // 4
        bit = _BRAILLE_DOTS[y % 4][x % 2]
        canvas[cy][cx] |= bit

    prev = None
    for i, (_, v) in enumerate(pts):
        cur = to_dot(i, v)
        if prev is not None:
            x0, y0 = prev
            x1, y1 = cur
            steps = max(abs(x1 - x0), abs(y1 - y0), 1)
            for s in range(steps + 1):
                x = int(round(x0 + (x1 - x0) * s / steps))
                y = int(round(y0 + (y1 - y0) * s / steps))
                plot_dot(x, y)
        else:
            plot_dot(*cur)
        prev = cur

    # 网格线：0 轴（若在范围内）
    if lo <= 0.0 <= hi:
        y0 = int(round((hi - 0.0) / span * (dot_h - 1)))
        for x in range(0, dot_w, 2):
            cx, cy = x // 2, y0 // 4
            canvas[cy][cx] |= _BRAILLE_DOTS[y0 % 4][0]

    lines: list[str] = []
    label_w = 10
    for r in range(rows_h):
        if r == 0:
            ylbl = _fmt0(hi)
        elif r == rows_h // 2:
            ylbl = _fmt0((hi + lo) / 2)
        elif r == rows_h - 1:
            ylbl = _fmt0(lo)
        else:
            ylbl = ""
        line = "".join(chr(0x2800 + b) if b else " " for b in canvas[r])
        lines.append(f"{ylbl:>{label_w}} ┤{line}")
    axis = " " * label_w + " └" + "─" * cols
    lines.append(axis)
    n = len(pts)
    # x 轴标签首/中/尾，按 cols 定位
    labels = [" "] * cols
    indices = [0, n // 2, n - 1] if n > 1 else [0]
    for idx in indices:
        txt = pts[idx][0][5:] if len(pts[idx][0]) >= 10 else pts[idx][0]
        pos = 0 if n == 1 else int(round(idx * (cols - 1) / (n - 1)))
        pos = max(0, min(cols - len(txt), pos))
        # 避免重叠：如果覆盖了已有非空字符则跳过
        if any(ch != " " for ch in labels[pos:pos + len(txt)]):
            continue
        for j, ch in enumerate(txt):
            labels[pos + j] = ch
    lines.append(" " * label_w + "  " + "".join(labels))
    lines.append(" " * label_w + f"  {title}（{pts[0][0]} ~ {pts[-1][0]}）")
    return "\n".join(lines)


def load_run(out_dir: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    d = Path(out_dir)
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    daily = summary.get("daily")
    if not isinstance(daily, list):
        p = d / "daily.csv"
        if p.is_file():
            import csv
            with p.open(encoding="utf-8-sig") as fh:
                daily = list(csv.DictReader(fh))
            for r in daily:
                for k in ("edge_vs_actual", "cumulative_edge_vs_actual", "drawdown_actual"):
                    if r.get(k) not in (None, ""):
                        r[k] = float(r[k])
        else:
            daily = []
    return summary, daily


def render_report(out_dir: str | Path, *, cols: int = 78, rows_h: int = 15,
                  recent: int = 8) -> str:
    summary, daily = load_run(out_dir)
    st = summary.get("stability") or {}
    filt = summary.get("filters") or {}
    lines: list[str] = []
    lines.append("╔" + "═" * 84 + "╗")
    lines.append("║ 能量块回测 · 日稳定性与累计收益".ljust(75) + " ║")
    lines.append("╚" + "═" * 84 + "╝")
    lines.append(f"目录      : {out_dir}")
    lines.append(f"策略      : {summary.get('strategy_id')} @ {summary.get('strategy_version')} "
                 f"({summary.get('engine')} / {summary.get('engine_backend')})")
    lines.append(f"区间      : {filt.get('start_target')} ~ {filt.get('end_target')} · "
                 f"场次 {summary.get('sessions_tested')} · 标的日 {st.get('days', len(daily))}")
    lines.append(f"实际Edge  : {_fmt(summary.get('total_edge_vs_actual_da'), True)} 元  "
                 f"({_fmt(summary.get('edge_vs_actual_per_mwh'), True)} 元/MWh)  "
                 f"笔数 {summary.get('actual_orders')}  胜率 {(summary.get('win_rate_actual') or 0) * 100:.2f}%")
    lines.append("")
    lines.append("── 日稳定性指标 ──────────────────────────────────────────────────────────────")
    lines.append(f"  盈利日 / 亏损日 : {st.get('win_days', 0)} / {st.get('loss_days', 0)}   "
                 f"盈利日占比 {(st.get('win_day_rate') or 0) * 100:.1f}%")
    lines.append(f"  日均 / 中位     : {_fmt(st.get('avg_daily_edge'), True)} / "
                 f"{_fmt(st.get('median_daily_edge'), True)} 元    标准差 {_fmt(st.get('std_daily_edge'))} 元")
    lines.append(f"  Sharpe / Sortino: {_fmt(st.get('sharpe_annualized'))} / "
                 f"{_fmt(st.get('sortino_annualized'))}  (年化, 日盈亏, rf=0)")
    md = st.get("max_drawdown")
    mdp = st.get("max_drawdown_pct")
    lines.append(f"  最大回撤        : {_fmt(md)} 元"
                 + (f" ({mdp * 100:.2f}%)" if isinstance(mdp, (int, float)) else "")
                 + f"  {st.get('max_drawdown_start') or '-'} ~ {st.get('max_drawdown_end') or '-'}")
    if st.get("alpha_days"):
        lines.append(f"  市场 alpha      : 合计 {_fmt(st.get('alpha_total_actual'), True)} 元  "
                     f"({_fmt(st.get('alpha_per_mwh_actual'), True)} 元/MWh)  "
                     f"盈利日 {(st.get('alpha_win_days') or 0)}/{st.get('alpha_days')} "
                     f"({(st.get('alpha_win_rate') or 0) * 100:.1f}%)")
    lines.append(f"  Profit Factor   : {_fmt(st.get('profit_factor'))}   "
                 f"最长连亏/连盈 {st.get('longest_loss_streak', 0)} / {st.get('longest_win_streak', 0)} 日")
    bd, wd = st.get("best_day") or {}, st.get("worst_day") or {}
    lines.append(f"  最佳 / 最差单日 : {_fmt(bd.get('edge'), True)} ({bd.get('date', '-')}) / "
                 f"{_fmt(wd.get('edge'), True)} ({wd.get('date', '-')})")
    lines.append("")
    lines.append("── 累计收益曲线（按标的日）───────────────────────────────────────────────────")
    lines.append(braille_chart(daily, cols=cols, rows_h=rows_h))
    lines.append("")
    lines.append("── 最近日明细 ───────────────────────────────────────────────────────────────")
    lines.append(f"  {'日期':<10} {'笔数':>5} {'成交量':>8} {'日Edge':>12} {'累计Edge':>13} {'回撤':>10}")
    for r in daily[-max(1, int(recent)):]:
        lines.append(
            f"  {str(r.get('target_date', '')):<10} {int(float(r.get('orders') or 0)):>5d} "
            f"{float(r.get('turnover_mwh') or 0):>8.1f} "
            f"{_fmt(r.get('edge_vs_actual'), True):>12} "
            f"{_fmt(r.get('cumulative_edge_vs_actual'), True):>13} "
            f"{_fmt(r.get('drawdown_actual')):>10}"
        )
    lines.append("")
    lines.append("── 最差 5 个标的日 ──────────────────────────────────────────────────────────")
    worst = sorted(daily, key=lambda r: float(r.get("edge_vs_actual") or 0.0))[:5]
    for r in worst:
        lines.append(
            f"  {r.get('target_date')}  {_fmt(r.get('edge_vs_actual'), True):>12} 元  "
            f"累计 {_fmt(r.get('cumulative_edge_vs_actual'), True):>12} 元  "
            f"笔数 {int(float(r.get('orders') or 0))}"
        )
    return "\n".join(lines)
