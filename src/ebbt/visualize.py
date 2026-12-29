# -*- coding: utf-8 -*-
"""单标的日回测逐时点可视化（Backtrader 风格）。

生成一个自包含 HTML：
  - 24 个时点（time_code 1-24）小图；T1/T2 两个组织日场次按时间顺序首尾相接，
    以场次边界分隔（不叠加），显示盘口 ask/bid 中价趋势；
  - 每个场次对应 da_pred 虚线、实际日前价点线；
  - ▲买入 / ▼卖出标记 + 规则标签；hover 显示数量/成交价/触发盘口/原因/Edge；
  - 点击任意时点小图可弹出放大图；
  - 底部成交明细表。

用法：
  ebbt chart --dir ./my_run --target-date 2026-12-28 --data-dir ./my_sessions
"""
from __future__ import annotations

import html
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ebbt.providers.local_json import LocalJSONProvider

BJT = timezone(timedelta(hours=8))
_SESSION_COLORS = ["#2563EB", "#0891B2", "#D97706", "#7C3AED", "#0D9488"]
_GAP_MIN = 7.0


def _clean_num(x: Any) -> float | None:
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _parse_hhmm(day: str, hhmm: str) -> float | None:
    try:
        h, m = str(hhmm).split(":")[:2]
        dt = datetime.strptime(f"{day} {int(h):02d}:{int(m):02d}", "%Y-%m-%d %H:%M")
        return dt.replace(tzinfo=BJT).timestamp()
    except Exception:
        return None


def _downsample_idx(n: int, max_points: int = 240) -> np.ndarray:
    if n <= max_points:
        return np.arange(n)
    return np.unique(np.linspace(0, n - 1, max_points).astype(int))


def _fmt(v: Any, nd: int = 2, signed: bool = False) -> str:
    x = _clean_num(v)
    if x is None:
        return "—"
    return f"{x:+,.{nd}f}" if signed else f"{x:,.{nd}f}"


def make_chart(
    run_dir: str | Path,
    target_date: str,
    *,
    out_html: str | Path | None = None,
    provider: Any = None,
    data_dir: str | Path | None = None,
) -> Path:
    """读取回测 run 目录 + DataProvider，输出单日逐时点价格/买卖点 HTML。"""
    import plotly.graph_objects as go
    import plotly.io as pio

    run_dir = Path(run_dir)
    target_date = str(target_date)
    trades_path = run_dir / "trades.csv"
    if not trades_path.is_file():
        raise FileNotFoundError(f"缺 trades.csv：{trades_path}")
    trades = pd.read_csv(trades_path, dtype={"target_date": str, "org_date": str})
    tgt = trades[trades["target_date"] == target_date].copy() if "target_date" in trades.columns else trades.iloc[0:0].copy()

    if provider is None:
        if not data_dir:
            mf_path = run_dir / "run_manifest.json"
            if mf_path.is_file():
                try:
                    mf = json.loads(mf_path.read_text(encoding="utf-8"))
                    data_dir = (mf.get("inputs") or {}).get("data_dir") or None
                except Exception:
                    data_dir = None
        if not data_dir or str(data_dir) == "remote":
            raise ValueError("chart 需要 --data-dir 或 provider（manifest 未记录本地 data_dir）")
        provider = LocalJSONProvider(str(data_dir))

    keys = provider.list_sessions(start_target=target_date, end_target=target_date)
    key_by_org: dict[str, Any] = {}
    for key in sorted(keys, key=lambda k: (k.org_date, k.target_date)):
        key_by_org.setdefault(key.org_date, key)
    sessions = sorted(key_by_org)
    if not sessions:
        raise ValueError(f"找不到 {target_date} 的场次数据（provider={provider}）")

    actual_map: dict[int, float | None] = {h: None for h in range(24)}
    sess_meta: dict[str, dict[str, Any]] = {}
    for org in sessions:
        bundle = provider.load_session(key_by_org[org])
        for h in range(min(24, len(bundle.actual_da24))):
            val = _clean_num(bundle.actual_da24[h])
            if val is not None and actual_map[h] is None:
                actual_map[h] = val

    for _, r in tgt.iterrows():
        h = int(r.get("hour")) if pd.notna(r.get("hour")) else None
        if h is not None and 0 <= h < 24 and actual_map[h] is None:
            actual_map[h] = _clean_num(r.get("actual_da"))

    for org in sessions:
        bundle = provider.load_session(key_by_org[org])
        start_hm = str(bundle.session_start or "").strip()
        end_hm = str(bundle.session_end or "").strip()
        ticks = bundle.ticks
        start_ts = _parse_hhmm(org, start_hm) if start_hm else None
        if start_ts is None and ticks.n_events:
            start_ts = float(np.min(ticks.ts))
        end_ts = _parse_hhmm(org, end_hm) if end_hm else None
        hours: dict[int, list[dict[str, Any]]] = {}
        max_rel = 0.0
        for i in range(ticks.n_events):
            tv = _clean_num(ticks.ts[i])
            a = _clean_num(ticks.ask1[i])
            b = _clean_num(ticks.bid1[i])
            hh = int(ticks.slot[i])
            if tv is None or a is None or b is None or a <= 0 or b <= 0:
                continue
            mid_ab = (a + b) / 2.0
            if (a - b) > max(20.0, 0.05 * mid_ab):
                continue
            if start_ts is not None and tv < start_ts - 5:
                continue
            if end_ts is not None and tv > end_ts + 5:
                continue
            if 0 <= hh < 24:
                hours.setdefault(hh, []).append({"ts": tv, "ask1": a, "bid1": b})
                if start_ts is not None:
                    max_rel = max(max_rel, (tv - start_ts) / 60.0)
        for arr in hours.values():
            arr.sort(key=lambda x: float(x["ts"]))
        if max_rel <= 1e-6:
            max_rel = 10.0
        da_pred = [_clean_num(v) for v in (list(bundle.da_pred24 or []) + [None] * 24)[:24]]
        if all(x is None for x in da_pred):
            for _, r in tgt[tgt["org_date"].astype(str) == org].iterrows():
                h = int(r.get("hour")) if pd.notna(r.get("hour")) else -1
                if 0 <= h < 24 and pd.notna(r.get("da_pred")):
                    da_pred[h] = _clean_num(r.get("da_pred"))
        sess_meta[org] = {
            "start_ts": float(start_ts or 0.0),
            "max_rel": float(max_rel),
            "hours": hours,
            "da_pred": da_pred,
        }

    # T1 → T2 首尾拼接（保留一个小间隔和边界线）
    offset: dict[str, float] = {}
    cur = 0.0
    boundaries: list[float] = []
    for j, org in enumerate(sessions):
        offset[org] = cur
        dur = sess_meta[org]["max_rel"]
        if j < len(sessions) - 1:
            boundaries.append(cur + dur + _GAP_MIN / 2.0)
        cur += dur + _GAP_MIN
    total_x = max(cur - _GAP_MIN, 1.0)

    # 每个场次只放一个中心 x 刻度标签（T1 12-25 / T2 12-26），避免密集时间标签重叠
    base_tickvals = [offset[org] + sess_meta[org]["max_rel"] / 2.0 for org in sessions]
    base_ticktext = [f"T{j + 1} {org[5:]}" for j, org in enumerate(sessions)]

    # 每个时点的交易标记
    trades_by_slot: dict[int, list[dict[str, Any]]] = {h: [] for h in range(24)}
    for _, r in tgt.iterrows():
        h = int(r.get("hour")) if pd.notna(r.get("hour")) else -1
        if 0 <= h < 24:
            trades_by_slot[h].append(r.to_dict())

    def slot_label(h: int) -> str:
        return f"tc{h + 1:02d} · {h:02d}:00–{h + 1:02d}:00"

    def make_slot_traces(h: int) -> tuple[list[Any], list[float], list[float], float | None]:
        """返回 (traces, x_tickvals, x_ticktext, ymin/ymax via list)。"""
        traces: list[Any] = []
        yvals: list[float] = []
        tickvals: list[float] = []
        ticktext: list[str] = []
        for j, org in enumerate(sessions):
            meta = sess_meta[org]
            ticks = meta["hours"].get(h) or []
            if not ticks:
                continue
            rel = [(float(t["ts"]) - meta["start_ts"]) / 60.0 for t in ticks]
            mid = [(_clean_num(t["ask1"]) + _clean_num(t["bid1"])) / 2.0 for t in ticks]
            idx = _downsample_idx(len(rel))
            xline = [offset[org] + rel[i] for i in idx]
            yline = [mid[i] for i in idx]
            yvals.extend(yline)
            traces.append(go.Scatter(
                x=xline, y=yline, mode="lines", name=f"T{j + 1} {org[5:]} 中价",
                line=dict(width=2.6, color=_SESSION_COLORS[j % len(_SESSION_COLORS)]),
                opacity=0.95, showlegend=False, hoverinfo="skip",
            ))
            # da_pred 场次虚线
            dp = meta["da_pred"][h]
            if dp is not None:
                traces.append(go.Scatter(
                    x=[offset[org], offset[org] + meta["max_rel"]], y=[dp, dp],
                    mode="lines", line=dict(width=1.2, dash="dash",
                                            color=_SESSION_COLORS[j % len(_SESSION_COLORS)]),
                    opacity=0.45, showlegend=False, hoverinfo="skip",
                ))
        ad = actual_map.get(h)
        if ad is not None:
            traces.append(go.Scatter(
                x=[0, total_x], y=[ad, ad], mode="lines",
                line=dict(width=1.2, dash="dot", color="#111827"), opacity=0.65,
                showlegend=False, hoverinfo="skip",
            ))
        # 场次边界竖线（用显式 y 范围，兼容 subplot / modal）
        if yvals and boundaries:
            ymin_b, ymax_b = min(yvals), max(yvals)
            if ymax_b - ymin_b < 1e-6:
                ymax_b = ymin_b + 1.0
            for bx in boundaries:
                traces.append(go.Scatter(
                    x=[bx, bx], y=[ymin_b, ymax_b], mode="lines",
                    line=dict(width=1, dash="dash", color="#94a3b8"), opacity=0.85,
                    showlegend=False, hoverinfo="skip",
                ))
        # 买卖点
        slot_trades = trades_by_slot[h]
        for action, symbol, color, label in [
            ("buy", "triangle-up", "#15803D", "买入"),
            ("sell", "triangle-down", "#B91C1C", "卖出"),
        ]:
            pts = []
            for r in slot_trades:
                if str(r.get("action")) != action:
                    continue
                org = str(r.get("org_date") or "")
                if org not in sess_meta:
                    continue
                ts = _clean_num(r.get("ts"))
                px = _clean_num(r.get("exec_px"))
                if ts is None or px is None:
                    continue
                xm = offset[org] + (ts - sess_meta[org]["start_ts"]) / 60.0
                hover = (
                    f"<b>{r.get('rule') or ''} · {org}</b><br>"
                    f"tc{int(r.get('time_code') or h + 1):02d}｜数量 {_fmt(r.get('amount_mwh'), 1)} MWh<br>"
                    f"成交 {_fmt(r.get('exec_px'), 2)}｜触发 {_fmt(r.get('trigger_px'), 2)}｜ask {_fmt(r.get('ask1'), 2)} / bid {_fmt(r.get('bid1'), 2)}<br>"
                    f"da_pred {_fmt(r.get('da_pred'), 2)}｜实际日前 {_fmt(r.get('actual_da'), 2)}<br>"
                    f"Edge {_fmt(r.get('edge_vs_actual_da'), 2, True)} 元<br>{r.get('reason') or ''}"
                )
                pts.append((xm, px, str(r.get("rule") or ""), hover))
                yvals.append(px)
            if not pts:
                continue
            traces.append(go.Scatter(
                x=[p[0] for p in pts], y=[p[1] for p in pts],
                mode="markers+text", text=[p[2] for p in pts],
                textposition="top center", textfont=dict(size=10, color=color),
                marker=dict(symbol=symbol, size=11, color=color, line=dict(width=1.2, color="#ffffff")),
                hovertext=[p[3] for p in pts], hovertemplate="%{hovertext}<extra></extra>",
                showlegend=False,
            ))
        return traces, list(base_tickvals), list(base_ticktext), yvals

    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    fig = make_subplots(
        rows=6, cols=4,
        subplot_titles=[
            f"{slot_label(h)} · {len(trades_by_slot[h])}笔 / "
            f"{sum(_clean_num(r.get('edge_vs_actual_da')) or 0.0 for r in trades_by_slot[h]):+.0f}元"
            for h in range(24)
        ],
        vertical_spacing=0.045, horizontal_spacing=0.045,
    )
    slot_payload: dict[str, Any] = {}
    for h in range(24):
        row, col = h // 4 + 1, h % 4 + 1
        traces, tickvals, ticktext, yvals = make_slot_traces(h)
        for tr in traces:
            fig.add_trace(tr, row=row, col=col)
        yrange = None
        if yvals:
            ymin, ymax = min(yvals), max(yvals)
            span = ymax - ymin
            if span < 1e-6:
                ymin, ymax, span = ymin - 0.5, ymax + 0.5, 1.0
            # 纵坐标自适应：只按价格曲线 + 成交点缩放，不被远处实际日前/da_pred 拉扁
            pad = max(span * 0.16, 1.0)
            yrange = [round(ymin - pad, 2), round(ymax + pad, 2)]
            fig.update_yaxes(range=yrange, row=row, col=col)
        # 放大用 figure JSON（同一份 traces）
        slot_payload[str(h + 1)] = {
            "title": slot_label(h),
            "traces": [json.loads(tr.to_json()) for tr in traces],
            "tickvals": tickvals,
            "ticktext": ticktext,
            "xrange": [0, total_x * 1.02],
            "yrange": yrange,
        }

    fig.update_xaxes(range=[0, total_x * 1.02], tickfont=dict(size=9), tickangle=0, gridcolor="#EEF2F7")
    fig.update_yaxes(tickfont=dict(size=9), gridcolor="#EEF2F7", title_text="元/MWh", title_font=dict(size=9))
    # 只有最下面一行显示 x 时间标签
    for c in range(1, 5):
        fig.update_xaxes(showticklabels=False, row=1, col=c)
        fig.update_xaxes(showticklabels=False, row=2, col=c)
        fig.update_xaxes(showticklabels=False, row=3, col=c)
        fig.update_xaxes(showticklabels=False, row=4, col=c)
        fig.update_xaxes(showticklabels=False, row=5, col=c)
        fig.update_xaxes(title_text="场次内时间（分钟，T1 → T2 连续）", row=6, col=c,
                         title_font=dict(size=9))
    # 把每个时点自己的 tickvals/ticktext 写到最后一行的对应 subplot
    for h in range(20, 24):
        row, col = h // 4 + 1, h % 4 + 1
        sp = slot_payload[str(h + 1)]
        fig.update_xaxes(tickvals=sp["tickvals"], ticktext=sp["ticktext"], row=row, col=col)

    total_edge = float(sum((_clean_num(r.get("edge_vs_actual_da")) or 0.0) for r in tgt.to_dict("records")))
    total_mwh = float(sum((_clean_num(r.get("amount_mwh")) or 0.0) for r in tgt.to_dict("records")))
    n_orders = len(tgt)
    wins = int(sum(1 for r in tgt.to_dict("records")
                   if (_clean_num(r.get("edge_vs_actual_da")) or 0.0) > 0))
    win_rate = (wins / n_orders * 100.0) if n_orders else 0.0

    fig.update_layout(
        height=1620, width=1650, margin=dict(l=48, r=22, t=70, b=42),
        hovermode="closest", plot_bgcolor="#ffffff", paper_bgcolor="#ffffff", showlegend=False,
        title=dict(text=f"能量块回测逐时点价格趋势与买卖点（T1→T2 连续）· {target_date}",
                   x=0.01, font=dict(size=17)),
    )
    plot_html = pio.to_html(
        fig, full_html=False, include_plotlyjs=True, div_id="main-chart",
        config={"displaylogo": False, "responsive": True, "scrollZoom": True},
    )

    # 交易明细表
    rows_html = []
    for i, r in tgt.sort_values(["org_date", "ts", "time_code"]).reset_index(drop=True).iterrows():
        action = str(r.get("action") or "")
        cls = "buy" if action == "buy" else "sell"
        act_cn = "买入" if action == "buy" else "卖出"
        rows_html.append(
            f"<tr class='{cls}'><td>{i + 1}</td><td>{html.escape(str(r.get('org_date') or ''))}</td>"
            f"<td>{html.escape(str(r.get('tick_time') or ''))}</td>"
            f"<td>tc{int(r.get('time_code') or 0):02d}</td><td>{act_cn}</td>"
            f"<td>{html.escape(str(r.get('rule') or ''))}</td>"
            f"<td>{_fmt(r.get('amount_mwh'), 1)}</td><td>{_fmt(r.get('exec_px'), 2)}</td>"
            f"<td>{_fmt(r.get('da_pred'), 2)}</td><td>{_fmt(r.get('actual_da'), 2)}</td>"
            f"<td>{_fmt(r.get('edge_vs_actual_da'), 2, True)}</td>"
            f"<td class='reason'>{html.escape(str(r.get('reason') or ''))}</td></tr>"
        )
    table_html = ("<table><thead><tr><th>#</th><th>组织日</th><th>tick时间</th><th>时点</th>"
                  "<th>方向</th><th>规则</th><th>数量MWh</th><th>成交价</th><th>da_pred</th>"
                  "<th>实际日前</th><th>Edge(元)</th><th>触发原因</th></tr></thead><tbody>"
                  + "".join(rows_html) + "</tbody></table>") if rows_html else "<p class='muted'>该日无成交记录。</p>"

    legend_items = []
    for j, org in enumerate(sessions):
        c = _SESSION_COLORS[j % len(_SESSION_COLORS)]
        legend_items.append(
            f"<span class='lg'><i class='ln' style='border-color:{c}'></i>T{j + 1} {org[5:]} 中价</span>"
            f"<span class='lg'><i class='ln dash' style='border-color:{c}'></i>da_pred</span>"
        )
    legend_items.extend([
        "<span class='lg'><i class='ln dot'></i>实际日前价</span>",
        "<span class='lg'><b style='color:#15803D'>▲</b> 买入点</span>",
        "<span class='lg'><b style='color:#B91C1C'>▼</b> 卖出点</span>",
    ])
    legend_html = "".join(legend_items)

    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>能量块回测 {target_date}</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif; background:#F6F8FB; color:#111827; }}
  .wrap {{ max-width:1720px; margin:0 auto; padding:20px 24px 36px; }}
  h1 {{ margin:0 0 4px; font-size:24px; }}
  .sub {{ color:#5B6678; font-size:13px; margin-bottom:14px; }}
  .kpis {{ display:flex; gap:12px; flex-wrap:wrap; margin-bottom:12px; }}
  .kpi {{ background:#fff; border:1px solid #DCE3EC; border-radius:8px; padding:10px 16px; min-width:150px; box-shadow:0 1px 2px rgba(0,0,0,.03); }}
  .kpi .lab {{ font-size:12px; color:#5B6678; }}
  .kpi .val {{ font-size:20px; font-weight:650; margin-top:2px; }}
  .card {{ background:#fff; border:1px solid #DCE3EC; border-radius:8px; padding:8px 10px 4px; margin-bottom:18px; box-shadow:0 1px 2px rgba(0,0,0,.03); overflow-x:auto; }}
  .legend-bar {{ display:flex; gap:18px; flex-wrap:wrap; font-size:12px; color:#334155; margin:0 0 8px; padding:8px 12px; background:#fff; border:1px solid #DCE3EC; border-radius:8px; }}
  .lg {{ display:inline-flex; align-items:center; gap:5px; }}
  .ln {{ display:inline-block; width:24px; height:0; border-top:2px solid #2563EB; }}
  .ln.dash {{ border-top-style:dashed; }}
  .ln.dot {{ border-top-style:dotted; border-color:#111827; }}
  .legend-note {{ font-size:12px; color:#5B6678; margin:0 2px 10px; }}
  table {{ border-collapse:collapse; width:100%; font-size:12px; }}
  th, td {{ border-bottom:1px solid #DCE3EC; padding:6px 8px; text-align:right; white-space:nowrap; }}
  th {{ background:#F1F5FA; font-weight:600; position:sticky; top:0; }}
  td:nth-child(2),td:nth-child(3),td:nth-child(4),td:nth-child(5),td:nth-child(6),td.reason {{ text-align:left; }}
  tr.buy td:nth-child(5) {{ color:#15803D; font-weight:600; }}
  tr.sell td:nth-child(5) {{ color:#B91C1C; font-weight:600; }}
  td.reason {{ max-width:520px; white-space:normal; color:#475569; }}
  .muted {{ color:#5B6678; }}
  #main-chart {{ cursor:pointer; }}
  .modal {{ display:none; position:fixed; inset:0; background:rgba(17,24,39,.55); z-index:9999; align-items:center; justify-content:center; padding:22px; box-sizing:border-box; }}
  .modal.open {{ display:flex; }}
  .modal-card {{ width:min(1250px,96vw); height:min(760px,92vh); background:#fff; border-radius:10px; box-shadow:0 20px 60px rgba(0,0,0,.35); display:flex; flex-direction:column; overflow:hidden; }}
  .modal-head {{ display:flex; align-items:center; justify-content:space-between; padding:10px 16px; border-bottom:1px solid #DCE3EC; font-size:15px; font-weight:650; }}
  .modal-close {{ border:0; background:#F1F5FA; border-radius:6px; padding:6px 12px; cursor:pointer; font-size:13px; }}
  #zoom-chart {{ flex:1; min-height:0; width:100%; padding:4px 8px 8px; box-sizing:border-box; }}
</style></head><body><div class="wrap">
<h1>能量块回测 · 逐时点价格趋势（T1 → T2 连续）+ 买卖点</h1>
<div class="sub">标的日 {target_date} ｜ 场次：{', '.join(html.escape(s) for s in sessions)} ｜ T1/T2 按组织日先后首尾拼接，竖虚线为场次分界；点击任意小图可放大查看</div>
<div class="kpis">
  <div class="kpi"><div class="lab">成交笔数</div><div class="val">{n_orders}</div></div>
  <div class="kpi"><div class="lab">成交量</div><div class="val">{total_mwh:,.1f} MWh</div></div>
  <div class="kpi"><div class="lab">实际日前 Edge</div><div class="val" style="color:{'#15803D' if total_edge >= 0 else '#B91C1C'}">{total_edge:+,.2f} 元</div></div>
  <div class="kpi"><div class="lab">度电 Edge</div><div class="val">{total_edge / total_mwh:+,.2f} 元/MWh</div></div>
  <div class="kpi"><div class="lab">笔胜率</div><div class="val">{win_rate:.1f}%</div></div>
</div>
<div class="legend-bar">{legend_html}</div>
<div class="legend-note">提示：点击任意时点小图 → 弹出放大图；悬停三角可看规则、数量、成交价、触发盘口、da_pred、实际日前价、Edge 与完整触发原因。</div>
<div class="card">{plot_html}</div>
<h2 style="font-size:17px;margin:6px 0 8px">成交明细（{n_orders} 笔）</h2>
<div class="card">{table_html}</div>
<p class="muted" style="font-size:12px">注：图中标记为回测引擎实际触发的成交意图；被门控拦截或未触发的信号不在 trades.csv 中。价格线为盘口 ask/bid 中价（5s tick 归档，最多 240 点降采样展示）。</p>
</div>
<div id="zoom-modal" class="modal"><div class="modal-card">
  <div class="modal-head"><span id="zoom-title">时点放大</span><button class="modal-close" id="zoom-close">关闭</button></div>
  <div id="zoom-chart"></div>
</div></div>
<script>
const SLOT_DATA = {json.dumps(slot_payload, ensure_ascii=False, separators=(",", ":"))};
const mainDiv = document.getElementById('main-chart');
const modal = document.getElementById('zoom-modal');
const zoomDiv = document.getElementById('zoom-chart');
let zoomOpen = false;
function openZoom(tc) {{
  const sp = SLOT_DATA[String(tc)];
  if (!sp) return;
  document.getElementById('zoom-title').textContent = sp.title + '（点击小图放大）';
  const layout = {{
    height: 640, margin: {{l:58,r:24,t:26,b:48}},
    paper_bgcolor:'#fff', plot_bgcolor:'#fff', showlegend:false,
    hovermode:'closest',
    xaxis: {{ title:'场次内时间（分钟，T1 → T2 连续）', range: sp.xrange,
             tickmode:'array', tickvals: sp.tickvals, ticktext: sp.ticktext,
             gridcolor:'#EEF2F7', tickfont:{{size:11}} }},
    yaxis: Object.assign({{ title:'元/MWh', gridcolor:'#EEF2F7', tickfont:{{size:11}} }},
                         sp.yrange ? {{ range: sp.yrange, autorange: false }} : {{ autorange: true }}),
  }};
  modal.classList.add('open'); zoomOpen = true;
  zoomDiv.innerHTML = '';
  setTimeout(function() {{
    layout.autosize = true;
    Plotly.newPlot(zoomDiv, sp.traces, layout, {{displaylogo:false, responsive:true, scrollZoom:true}})
      .then(function() {{ Plotly.Plots.resize(zoomDiv); }});
  }}, 30);
}}
document.getElementById('zoom-close').addEventListener('click', () => {{ modal.classList.remove('open'); zoomOpen=false; }});
modal.addEventListener('click', (ev) => {{ if (ev.target === modal) {{ modal.classList.remove('open'); zoomOpen=false; }} }});
document.addEventListener('keydown', (ev) => {{ if (ev.key === 'Escape' && zoomOpen) {{ modal.classList.remove('open'); zoomOpen=false; }} }});
if (mainDiv) {{
  mainDiv.addEventListener('click', function(ev) {{
    const fl = mainDiv._fullLayout;
    if (!fl || !fl._size) return;
    const rect = mainDiv.getBoundingClientRect();
    const sx = fl._size.l, sy = fl._size.t, sw = fl._size.w, sh = fl._size.h;
    const clientX = ev.clientX - rect.left;
    const clientY = ev.clientY - rect.top;
    const px = (clientX - sx) / sw;
    const py = 1 - (clientY - sy) / sh;
    if (px < 0 || px > 1 || py < 0 || py > 1) return;
    const xs = Object.keys(fl).filter(k => /^xaxis\\d*$/.test(k)).map(k => fl[k]);
    const ys = Object.keys(fl).filter(k => /^yaxis\\d*$/.test(k)).map(k => fl[k]);
    const cols = [...new Set(xs.map(a => +a.domain[0].toFixed(4)))].sort((a,b)=>a-b);
    const rows = [...new Set(ys.map(a => +a.domain[0].toFixed(4)))].sort((a,b)=>a-b);
    let ci = -1, ri = -1;
    for (let i=0; i<cols.length; i++) {{
      const lo = cols[i], hi = (i+1<cols.length ? cols[i+1] : 1);
      if (px >= lo - 0.005 && px <= hi + 0.005) {{ ci = i; break; }}
    }}
    for (let i=0; i<rows.length; i++) {{
      const lo = rows[i], hi = (i+1<rows.length ? rows[i+1] : 1);
      if (py >= lo - 0.005 && py <= hi + 0.005) {{ ri = i; break; }}
    }}
    if (ci < 0 || ri < 0) return;
    const tc = (rows.length - 1 - ri) * cols.length + ci + 1;
    if (tc >= 1 && tc <= 24) openZoom(tc);
  }});
}}
</script>
</body></html>"""
    if out_html is None:
        out_html = run_dir / f"chart_{target_date}.html"
    out_path = Path(out_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")
    return out_path


__all__ = ["make_chart"]
