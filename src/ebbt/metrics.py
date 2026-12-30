# -*- coding: utf-8 -*-
"""统一指标口径（与既有 V1 回测兼容）。

定义：
  - 度电收益（元/MWh）= Σ Edge ÷ Σ 成交量(MWh)（按对应样本集）；
  - 胜率 = Edge > 0 的笔数 ÷ 有对账价的笔数；
  - 实际日前指标仅统计存在实际日前出清价（edge_vs_actual_da 非空）的成交；
  - 分月按标的日 YYYY-MM；分规则按 rule；分方向按 action；
  - 分规则×月/分方向×月为长表，便于直接透视。
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _edge_actual(t: dict[str, Any]) -> float | None:
    return _num(t.get("edge_vs_actual_da"))


def _edge_da(t: dict[str, Any]) -> float:
    return _num(t.get("edge_vs_da")) or 0.0


def _amount(t: dict[str, Any]) -> float:
    return _num(t.get("amount_mwh")) or 0.0


def _order_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    orders = len(trades)
    buy_orders = sum(1 for t in trades if str(t.get("action")) == "buy")
    sell_orders = orders - buy_orders
    turnover = sum(_amount(t) for t in trades)
    edge_da = sum(_edge_da(t) for t in trades)
    model_wins = sum(1 for t in trades if _edge_da(t) > 0)
    actual_trades = [t for t in trades if _edge_actual(t) is not None]
    actual_orders = len(actual_trades)
    actual_turnover = sum(_amount(t) for t in actual_trades)
    actual_edge = sum(_edge_actual(t) or 0.0 for t in actual_trades)
    actual_wins = sum(1 for t in actual_trades if (_edge_actual(t) or 0.0) > 0)
    return {
        "orders": orders,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "turnover_mwh": round(turnover, 3),
        "edge_vs_da": round(edge_da, 2),
        "edge_per_mwh": round(edge_da / turnover, 2) if turnover > 1e-9 else None,
        "model_wins": model_wins,
        "win_rate_model": round(model_wins / orders, 4) if orders else None,
        "actual_orders": actual_orders,
        "actual_turnover_mwh": round(actual_turnover, 3),
        "edge_vs_actual": round(actual_edge, 2) if actual_orders else None,
        "edge_vs_actual_per_mwh": (round(actual_edge / actual_turnover, 2)
                                   if actual_orders and actual_turnover > 1e-9 else None),
        "actual_wins": actual_wins,
        "win_rate_actual": round(actual_wins / actual_orders, 4) if actual_orders else None,
    }


def _rule_sort_key(rule: str) -> tuple[int, str]:
    text = str(rule or "")
    try:
        return (int(text.upper().lstrip("R")), text)
    except ValueError:
        return (999, text)


def session_rows(usable_avail: list[dict[str, Any]],
                 trades_by_key: dict[tuple[str, str], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for meta in usable_avail:
        org, tgt = str(meta["org_date"]), str(meta["target_date"])
        trs = trades_by_key.get((org, tgt), [])
        m = _order_metrics(trs)
        rows.append({
            "org_date": org,
            "target_date": tgt,
            "lag": int(meta.get("lag") or 0),
            "has_actual_da": bool(meta.get("has_actual_da")),
            "orders": m["orders"],
            "buy_orders": m["buy_orders"],
            "sell_orders": m["sell_orders"],
            "turnover_mwh": m["turnover_mwh"],
            "edge_vs_da": m["edge_vs_da"],
            "edge_per_mwh": m["edge_per_mwh"],
            "actual_orders": m["actual_orders"],
            "actual_turnover_mwh": m["actual_turnover_mwh"],
            "edge_vs_actual": m["edge_vs_actual"],
            "edge_vs_actual_per_mwh": m["edge_vs_actual_per_mwh"],
            "actual_wins": m["actual_wins"],
            "win_rate_actual": m["win_rate_actual"],
            "warnings": "; ".join(meta.get("warnings") or []),
        })
    rows.sort(key=lambda r: (r["org_date"], r["target_date"]))
    return rows



def _nums24(value: Any) -> list[float | None]:
    if not isinstance(value, list):
        return [None] * 24
    out: list[float | None] = []
    for i in range(24):
        out.append(_num(value[i]) if i < len(value) else None)
    return out


def build_market_baseline(sessions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """按标的日聚合市场基准曲线（market_price24 / market_volume24 为标准可选字段）。

    标准口径：`market_volume24` / `market_price24` 为该标的日全部场次合并后的
    全市场每时段总成交量（MWh）与成交量加权均价（元/MWh）；同一标的日多个
    T1/T2 场次共享同一份曲线，不重复累加。

    返回 {target_date: {market_qty_mwh, market_vwap, market_unit_edge_actual,
                        market_unit_edge_model, market_coverage_pct_actual,
                        market_coverage_pct_model, ...}}。
    `market_unit_edge = Σ_h Q_mkt_h × (DA_h − P_mkt_h) ÷ Σ_h Q_mkt_h`（采购口径，
    DA 高于能量块均价为正）；`market_price24` / `market_volume24` 缺失时为 None。
    """
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sess in sessions:
        tgt = str(sess.get("target_date") or "")
        if tgt:
            by_day[tgt].append(sess)
    out: dict[str, dict[str, Any]] = {}
    for day, recs in by_day.items():
        chosen = None
        for r in recs:
            mp = _nums24(r.get("market_price24"))
            mq = _nums24(r.get("market_volume24"))
            if any(v is not None for v in mp) or any(v is not None for v in mq):
                chosen = (mp, mq)
                break
        if chosen is None:
            continue
        mp, mq = chosen
        da_actual = [None] * 24
        da_model = [None] * 24
        for r in recs:
            for h in range(24):
                if da_actual[h] is None:
                    v = _nums24(r.get("actual_da24"))[h]
                    if v is not None:
                        da_actual[h] = v
                if da_model[h] is None:
                    v = _nums24(r.get("da_pred24"))[h]
                    if v is not None:
                        da_model[h] = v
        total_q = 0.0
        vwap_num = vwap_den = 0.0
        act_num = act_den = 0.0
        mod_num = mod_den = 0.0
        for h in range(24):
            q = mq[h]
            p = mp[h]
            if q is None or p is None or q <= 0:
                continue
            total_q += q
            vwap_num += q * p
            vwap_den += q
            if da_actual[h] is not None:
                act_num += q * (da_actual[h] - p)
                act_den += q
            if da_model[h] is not None:
                mod_num += q * (da_model[h] - p)
                mod_den += q
        out[day] = {
            "market_qty_mwh": round(total_q, 3) if total_q > 1e-9 else None,
            "market_vwap": round(vwap_num / vwap_den, 4) if vwap_den > 1e-9 else None,
            "market_unit_edge_actual": round(act_num / act_den, 4) if act_den > 1e-9 else None,
            "market_unit_edge_model": round(mod_num / mod_den, 4) if mod_den > 1e-9 else None,
            "market_coverage_pct_actual": round(act_den / total_q * 100.0, 2)
            if total_q > 1e-9 else None,
            "market_coverage_pct_model": round(mod_den / total_q * 100.0, 2)
            if total_q > 1e-9 else None,
        }
    return out


def build_daily(sessions: list[dict[str, Any]],
                trades: list[dict[str, Any]],
                markets: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """按标的日聚合日度盈亏与累计权益曲线（同一标的日 T1/T2 合并为一天）。

    - 日盈亏（actual_edge）= 当日 edge_vs_actual_da 之和；仅含实际日前价；
    - 累计权益以 0 为起点，按标的日升序累加；
    - 回撤 = 历史峰值 - 当前累计权益（元）；drawdown_pct 以峰值 >0 为分母。
    """
    trades_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sessions_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in trades:
        tgt = str(t.get("target_date") or "")
        if tgt:
            trades_by_day[tgt].append(t)
    for sess in sessions:
        tgt = str(sess.get("target_date") or "")
        if tgt:
            sessions_by_day[tgt].append(sess)
    days = sorted(set(trades_by_day) | set(sessions_by_day))
    out: list[dict[str, Any]] = []
    cum_actual = 0.0
    cum_da = 0.0
    cum_alpha_actual = 0.0
    cum_alpha_model = 0.0
    peak_actual = 0.0
    for day in days:
        trs = trades_by_day.get(day, [])
        sess = sessions_by_day.get(day, [])
        m = _order_metrics(trs)
        has_actual = any(bool(x.get("has_actual_da")) for x in sess)
        actual_trades = [t for t in trs if _edge_actual(t) is not None]
        if has_actual or actual_trades:
            day_actual: float | None = round(sum(_edge_actual(t) or 0.0 for t in actual_trades), 2)
        else:
            day_actual = None
        day_da = round(sum(_edge_da(t) for t in trs), 2)
        if day_actual is not None:
            cum_actual = round(cum_actual + day_actual, 2)
        cum_da = round(cum_da + day_da, 2)
        if day_actual is not None and cum_actual > peak_actual:
            peak_actual = cum_actual
        drawdown = round(max(0.0, peak_actual - cum_actual), 2) if peak_actual > 0 else 0.0
        drawdown_pct = round(drawdown / peak_actual, 4) if peak_actual > 0 else None
        mi = (markets or {}).get(day) or {}
        q = float(m["turnover_mwh"] or 0.0)
        strat_unit_actual = (day_actual / q) if (day_actual is not None and q > 1e-9) else None
        strat_unit_model = (day_da / q) if q > 1e-9 else None
        mkt_unit_actual = mi.get("market_unit_edge_actual")
        mkt_unit_model = mi.get("market_unit_edge_model")
        baseline_actual = (mkt_unit_actual * q) if (mkt_unit_actual is not None and q > 1e-9) else None
        baseline_model = (mkt_unit_model * q) if (mkt_unit_model is not None and q > 1e-9) else None
        alpha_actual = round(day_actual - baseline_actual, 2) if (day_actual is not None and baseline_actual is not None) else None
        alpha_model = round(day_da - baseline_model, 2) if baseline_model is not None else None
        alpha_unit_actual = round(alpha_actual / q, 4) if (alpha_actual is not None and q > 1e-9) else None
        alpha_unit_model = round(alpha_model / q, 4) if (alpha_model is not None and q > 1e-9) else None
        if alpha_actual is not None:
            cum_alpha_actual = round(cum_alpha_actual + alpha_actual, 2)
        if alpha_model is not None:
            cum_alpha_model = round(cum_alpha_model + alpha_model, 2)
        out.append({
            "target_date": day,
            "month": day[:7],
            "sessions": len(sess),
            "orders": m["orders"],
            "buy_orders": m["buy_orders"],
            "sell_orders": m["sell_orders"],
            "turnover_mwh": m["turnover_mwh"],
            "edge_vs_da": day_da,
            "edge_vs_actual": day_actual,
            "edge_vs_actual_per_mwh": m["edge_vs_actual_per_mwh"],
            "actual_orders": m["actual_orders"],
            "actual_wins": m["actual_wins"],
            "win_rate_actual": m["win_rate_actual"],
            "cumulative_edge_vs_da": cum_da,
            "cumulative_edge_vs_actual": cum_actual,
            "peak_edge_vs_actual": round(peak_actual, 2),
            "drawdown_actual": drawdown,
            "drawdown_pct": drawdown_pct,
            # ---- 市场基准与相对 alpha（每标的日；分母 Q_strat）----
            "strategy_unit_edge_actual": round(strat_unit_actual, 4) if strat_unit_actual is not None else None,
            "strategy_unit_edge_model": round(strat_unit_model, 4) if strat_unit_model is not None else None,
            "market_qty_mwh": mi.get("market_qty_mwh"),
            "market_vwap": mi.get("market_vwap"),
            "market_unit_edge_actual": mkt_unit_actual,
            "market_unit_edge_model": mkt_unit_model,
            "market_coverage_pct_actual": mi.get("market_coverage_pct_actual"),
            "market_coverage_pct_model": mi.get("market_coverage_pct_model"),
            "market_baseline_actual": round(baseline_actual, 2) if baseline_actual is not None else None,
            "market_baseline_model": round(baseline_model, 2) if baseline_model is not None else None,
            "alpha_actual": alpha_actual,
            "alpha_model": alpha_model,
            "alpha_unit_actual": alpha_unit_actual,
            "alpha_unit_model": alpha_unit_model,
            "cumulative_alpha_actual": cum_alpha_actual if alpha_actual is not None else None,
            "cumulative_alpha_model": cum_alpha_model if alpha_model is not None else None,
        })
    return out


def daily_stability(daily: list[dict[str, Any]]) -> dict[str, Any]:
    """日度稳定性指标：Sharpe/Sortino/最大回撤/连亏/盈利日占比等。

    注意：当前回测未定义初始资金，Sharpe 以「每日实际 Edge（元）」为日收益序列
    （无风险利率=0，252 交易日年化，样本标准差 ddof=1）。它反映日盈亏稳定性；
    如跨资金规模比较，应按相同资金基数或额外提供资金曲线收益率口径。
    """
    rows = [r for r in daily if r.get("edge_vs_actual") is not None]
    vals = [float(r["edge_vs_actual"]) for r in rows]
    n = len(vals)
    base = {
        "basis": "按标的日聚合（同标的日 T1/T2 合并）；日收益=当日实际日前 Edge(元)",
        "days": n,
        "sharpe_annualized": None,
        "sortino_annualized": None,
        "max_drawdown": 0.0,
        "max_drawdown_pct": None,
        "max_drawdown_start": None,
        "max_drawdown_end": None,
        "win_days": 0,
        "loss_days": 0,
        "flat_days": 0,
        "win_day_rate": None,
        "avg_daily_edge": None,
        "median_daily_edge": None,
        "std_daily_edge": None,
        "best_day": None,
        "worst_day": None,
        "profit_factor": None,
        "longest_loss_streak": 0,
        "longest_win_streak": 0,
        "annualized_edge_252": None,
        "calmar": None,
        "risk_free_rate": 0.0,
        "periods_per_year": 252,
        "alpha_days": 0,
        "alpha_win_days": 0,
        "alpha_win_rate": None,
        "alpha_total_actual": None,
        "alpha_total_model": None,
        "alpha_avg_daily_actual": None,
        "alpha_per_mwh_actual": None,
        "alpha_per_mwh_model": None,
        "alpha_sharpe_annualized": None,
    }
    if n == 0:
        return base
    mean = sum(vals) / n
    sv = sorted(vals)
    median = sv[n // 2] if n % 2 == 1 else (sv[n // 2 - 1] + sv[n // 2]) / 2.0
    var = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0.0
    std = math.sqrt(var)
    downside_sq = sum((min(v, 0.0)) ** 2 for v in vals) / n
    downside = math.sqrt(downside_sq)
    sharpe = (mean / std * math.sqrt(252.0)) if std > 1e-12 else None
    sortino = (mean / downside * math.sqrt(252.0)) if downside > 1e-12 else None
    win_days = sum(1 for v in vals if v > 0)
    loss_days = sum(1 for v in vals if v < 0)
    flat_days = n - win_days - loss_days
    pos_sum = sum(v for v in vals if v > 0)
    neg_sum = -sum(v for v in vals if v < 0)
    profit_factor = round(pos_sum / neg_sum, 4) if neg_sum > 1e-12 else None
    best_row = max(rows, key=lambda r: float(r["edge_vs_actual"]))
    worst_row = min(rows, key=lambda r: float(r["edge_vs_actual"]))
    # 最大回撤及起止日期（按标的日顺序）
    peak_val = 0.0
    peak_date = None
    max_dd = 0.0
    max_dd_pct = None
    dd_start = dd_end = None
    cur_loss = cur_win = max_loss = max_win = 0
    for r in rows:
        v = float(r["edge_vs_actual"])
        if v < 0:
            cur_loss += 1
            cur_win = 0
            max_loss = max(max_loss, cur_loss)
        elif v > 0:
            cur_win += 1
            cur_loss = 0
            max_win = max(max_win, cur_win)
        else:
            cur_loss = 0
            cur_win = 0
        cum = float(r["cumulative_edge_vs_actual"])
        if cum > peak_val:
            peak_val = cum
            peak_date = r["target_date"]
        dd = peak_val - cum if peak_val > 0 else 0.0
        if dd > max_dd + 1e-9:
            max_dd = dd
            max_dd_pct = dd / peak_val if peak_val > 0 else None
            dd_start = peak_date
            dd_end = r["target_date"]
    ann_edge = mean * 252.0
    calmar = (ann_edge / max_dd) if max_dd > 1e-12 else None
    a_rows = [r for r in daily if r.get("alpha_actual") is not None]
    a_vals = [float(r["alpha_actual"]) for r in a_rows]
    a_n = len(a_vals)
    a_win = sum(1 for v in a_vals if v > 0)
    a_turn = sum(float(r.get("turnover_mwh") or 0.0) for r in a_rows)
    a_sha = None
    if a_n > 1:
        am = sum(a_vals) / a_n
        av = sum((v - am) ** 2 for v in a_vals) / (a_n - 1)
        if av > 1e-12:
            a_sha = am / math.sqrt(av) * math.sqrt(252.0)
    a_model_vals = [float(r["alpha_model"]) for r in daily if r.get("alpha_model") is not None]
    a_model_turn = sum(float(r.get("turnover_mwh") or 0.0) for r in daily if r.get("alpha_model") is not None)
    base.update({
        "win_days": win_days,
        "loss_days": loss_days,
        "flat_days": flat_days,
        "win_day_rate": round(win_days / n, 4),
        "avg_daily_edge": round(mean, 2),
        "median_daily_edge": round(median, 2),
        "std_daily_edge": round(std, 2),
        "sharpe_annualized": round(sharpe, 4) if sharpe is not None else None,
        "sortino_annualized": round(sortino, 4) if sortino is not None else None,
        "max_drawdown": round(max_dd, 2),
        "max_drawdown_pct": round(max_dd_pct, 4) if max_dd_pct is not None else None,
        "max_drawdown_start": dd_start,
        "max_drawdown_end": dd_end,
        "best_day": {"date": best_row["target_date"], "edge": best_row["edge_vs_actual"]},
        "worst_day": {"date": worst_row["target_date"], "edge": worst_row["edge_vs_actual"]},
        "profit_factor": profit_factor,
        "longest_loss_streak": max_loss,
        "longest_win_streak": max_win,
        "annualized_edge_252": round(ann_edge, 2),
        "calmar": round(calmar, 4) if calmar is not None else None,
        "alpha_days": a_n,
        "alpha_win_days": a_win,
        "alpha_win_rate": round(a_win / a_n, 4) if a_n else None,
        "alpha_total_actual": round(sum(a_vals), 2) if a_n else None,
        "alpha_total_model": round(sum(a_model_vals), 2) if a_model_vals else None,
        "alpha_avg_daily_actual": round(sum(a_vals) / a_n, 2) if a_n else None,
        "alpha_per_mwh_actual": round(sum(a_vals) / a_turn, 4) if a_turn > 1e-9 else None,
        "alpha_per_mwh_model": round(sum(a_model_vals) / a_model_turn, 4) if a_model_turn > 1e-9 else None,
        "alpha_sharpe_annualized": round(a_sha, 4) if a_sha is not None else None,
    })
    return base

def aggregate(trades: list[dict[str, Any]], sessions: list[dict[str, Any]],
              markets: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    overall = _order_metrics(trades)
    # 实际对账场次：可用场次中有实际日前价（无论是否有成交）
    overall["actual_sessions"] = sum(1 for s in sessions if s.get("has_actual_da"))
    overall["sessions_tested"] = len(sessions)

    # 规则
    by_rule: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in trades:
        by_rule[str(t.get("rule") or "?")].append(t)
    rule_summary = []
    for rule in sorted(by_rule, key=_rule_sort_key):
        m = _order_metrics(by_rule[rule])
        rule_summary.append({
            "rule": rule,
            "orders": m["orders"],
            "amount_mwh": m["turnover_mwh"],
            "edge_vs_da": m["edge_vs_da"],
            "degree_return_da": m["edge_per_mwh"],
            "actual_orders": m["actual_orders"],
            "actual_amount_mwh": m["actual_turnover_mwh"],
            "actual_wins": m["actual_wins"],
            "win_rate_actual": m["win_rate_actual"],
            "win_rate_model": m["win_rate_model"],
            "edge_vs_actual": m["edge_vs_actual"],
            "degree_return_actual": m["edge_vs_actual_per_mwh"],
        })

    # 月度
    months = sorted({str(s["target_date"])[:7] for s in sessions}
                    | {str(t.get("target_date") or "")[:7] for t in trades if t.get("target_date")})
    monthly = []
    for month in months:
        trs = [t for t in trades if str(t.get("target_date") or "")[:7] == month]
        sess_m = [s for s in sessions if str(s["target_date"])[:7] == month]
        m = _order_metrics(trs)
        monthly.append({
            "month": month,
            "sessions": len(sess_m),
            "actual_sessions": sum(1 for s in sess_m if s.get("has_actual_da")),
            **m,
        })

    # 规则 × 月（长表）
    rules_monthly = []
    for month in months:
        for rule in sorted({str(t.get("rule") or "?") for t in trades
                            if str(t.get("target_date") or "")[:7] == month}, key=_rule_sort_key):
            trs = [t for t in trades if str(t.get("target_date") or "")[:7] == month
                   and str(t.get("rule") or "?") == rule]
            m = _order_metrics(trs)
            rules_monthly.append({
                "month": month, "rule": rule,
                "orders": m["orders"], "amount_mwh": m["turnover_mwh"],
                "edge_vs_da": m["edge_vs_da"], "degree_return_da": m["edge_per_mwh"],
                "actual_orders": m["actual_orders"],
                "actual_amount_mwh": m["actual_turnover_mwh"],
                "actual_wins": m["actual_wins"],
                "win_rate_actual": m["win_rate_actual"],
                "edge_vs_actual": m["edge_vs_actual"],
                "degree_return_actual": m["edge_vs_actual_per_mwh"],
            })

    # 方向 × 月（长表）
    directions_monthly = []
    for month in months:
        for action in ("buy", "sell"):
            trs = [t for t in trades if str(t.get("target_date") or "")[:7] == month
                   and str(t.get("action")) == action]
            if not trs:
                continue
            m = _order_metrics(trs)
            directions_monthly.append({
                "month": month, "action": action,
                "orders": m["orders"], "amount_mwh": m["turnover_mwh"],
                "edge_vs_da": m["edge_vs_da"], "degree_return_da": m["edge_per_mwh"],
                "actual_orders": m["actual_orders"],
                "actual_amount_mwh": m["actual_turnover_mwh"],
                "actual_wins": m["actual_wins"],
                "win_rate_actual": m["win_rate_actual"],
                "edge_vs_actual": m["edge_vs_actual"],
                "degree_return_actual": m["edge_vs_actual_per_mwh"],
            })

    daily = build_daily(sessions, trades, markets)
    stability = daily_stability(daily)
    baseline_actual_total = sum(float(r.get("market_baseline_actual"))
                                for r in daily if r.get("market_baseline_actual") is not None)
    baseline_model_total = sum(float(r.get("market_baseline_model"))
                               for r in daily if r.get("market_baseline_model") is not None)
    cov_days = [r for r in daily if r.get("market_coverage_pct_actual") is not None]
    per_mwh_cov = (sum(float(r.get("market_coverage_pct_actual") or 0.0) for r in cov_days) / len(cov_days)
                   if cov_days else None)
    summary = {
        **overall,
        "rule_summary": rule_summary,
        "monthly": monthly,
        "rules_monthly": rules_monthly,
        "directions_monthly": directions_monthly,
        "daily": daily,
        "stability": stability,
        # 扁平别名，便于 compare_runs / 外部读取
        "sharpe_daily": stability.get("sharpe_annualized"),
        "max_drawdown_actual": stability.get("max_drawdown"),
        "win_day_rate": stability.get("win_day_rate"),
        "profit_factor": stability.get("profit_factor"),
        # ---- 相对市场 alpha（标的日聚合；Q_strat 分母）----
        "market_alpha_days": stability.get("alpha_days"),
        "market_alpha_win_days": stability.get("alpha_win_days"),
        "market_alpha_win_rate": stability.get("alpha_win_rate"),
        "market_alpha_total_actual": stability.get("alpha_total_actual"),
        "market_alpha_total_model": stability.get("alpha_total_model"),
        "market_alpha_per_mwh_actual": stability.get("alpha_per_mwh_actual"),
        "market_alpha_per_mwh_model": stability.get("alpha_per_mwh_model"),
        "market_alpha_sharpe_annualized": stability.get("alpha_sharpe_annualized"),
        "market_baseline_total_actual": round(baseline_actual_total, 2) if cov_days else None,
        "market_baseline_total_model": round(baseline_model_total, 2) if cov_days else None,
        "market_coverage_pct": round(per_mwh_cov, 2) if per_mwh_cov is not None else None,
    }
    return summary
