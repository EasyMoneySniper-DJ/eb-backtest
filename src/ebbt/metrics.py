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


def aggregate(trades: list[dict[str, Any]], sessions: list[dict[str, Any]]) -> dict[str, Any]:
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

    summary = {
        **overall,
        "rule_summary": rule_summary,
        "monthly": monthly,
        "rules_monthly": rules_monthly,
        "directions_monthly": directions_monthly,
    }
    return summary
