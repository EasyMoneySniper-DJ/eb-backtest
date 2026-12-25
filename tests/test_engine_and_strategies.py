# -*- coding: utf-8 -*-
import copy

from make_synthetic_dataset import make_session_doc
from ebbt import OrderRequest, SessionBundle, SessionKey, TickSeries
from ebbt.engine import run_event_session, session_window_meta
from ebbt.strategies import EventStrategy, get_strategy
from ebbt import v1_engine


def _bundle_from_doc(doc):
    from ebbt.ticks import normalize_ticks
    return SessionBundle(
        key=SessionKey(doc["org_date"], doc["target_date"],
                       (__import__("datetime").datetime.strptime(doc["target_date"], "%Y-%m-%d")
                        - __import__("datetime").datetime.strptime(doc["org_date"], "%Y-%m-%d")).days),
        session_start=doc["session_start"], session_end=doc["session_end"],
        load24=doc["load24"], base24=doc["base24"], prior24=doc["prior24"],
        da_pred24=doc["da_pred24"], advice24=doc["advice24"],
        actual_da24=doc["actual_da24"], signals24=doc["signals24"],
        hints24=doc["hints24"], prior_role_vol=doc["prior_role_vol"],
        ticks=normalize_ticks({"ticks": doc["ticks"]}),
    )


class _FirstTickBuy(EventStrategy):
    id = "test_first_tick_buy"
    default_params = {"depth_cap": True, "open_cooldown_sec": 0, "min_order_gap_sec": 0}
    allowed_params = set(default_params)

    def reset(self):
        self._done = set()

    def on_tick(self, event, snapshot, portfolio, params):
        slot = int(event["slot"])
        if slot not in getattr(self, "_done", set()):
            if not hasattr(self, "_done"):
                self._done = set()
            self._done.add(slot)
            return OrderRequest(slot=slot, action="buy", amount=5.0, rule="T", reason="demo")
        return None


def test_generic_event_engine_broker_and_depth_cap():
    doc = make_session_doc("2026-12-21", "2026-12-24", seed=7)
    bundle = _bundle_from_doc(doc)
    strat = _FirstTickBuy()
    strat.reset()
    params = strat.normalize_params({})
    trades = run_event_session(bundle, strat, params)
    assert trades, "应产生模拟成交"
    tr = trades[0]
    # 首个事件 slot0/1；数量受 ask_vol（示例约 4.0~5.2）与 5.0 限制，且 0.1 取整
    assert tr["action"] == "buy" and tr["amount_mwh"] >= 0.1
    assert tr["amount_mwh"] <= 5.0
    assert tr["exec_px"] > 0 and tr["rule"] == "T"
    assert tr["strategy_id"] == "test_first_tick_buy"
    # 无深度约束：5.0 应全部成交（若盘口量不足则被 depth_cap 截断）
    strat2 = _FirstTickBuy()
    strat2.reset()
    params_no_depth = dict(params, depth_cap=False)
    trades2 = run_event_session(bundle, strat2, params_no_depth)
    assert trades2[0]["amount_mwh"] == 5.0
    assert trades2[0]["position_after"] == trades2[0]["position_before"] + 5.0


def test_v1_native_python_parity_and_run_session():
    doc = make_session_doc("2026-12-21", "2026-12-24", seed=3)
    bundle = _bundle_from_doc(doc)
    adapter = get_strategy("v1")
    params = adapter.normalize_params({})
    py_trades = v1_engine.run_v1_session_py(bundle, params)
    all_trades = adapter.run_session(bundle, params)
    assert len(py_trades) == len(all_trades) and len(py_trades) > 0
    stripped = [{k: v for k, v in t.items()
                 if k not in ("strategy_id", "strategy_version")} for t in all_trades]
    assert py_trades == stripped
    # 若本机 C++ 编译器可用，native 必须与 Python 参考实现逐字段一致
    from ebbt import native
    if native.available():
        native_trades = native.run_v1_session(bundle, params)
        assert native_trades == py_trades


def test_session_window_meta_cooldown_and_fallback():
    # 正常日历：首笔 tick 在 14:00，冷却 120s → eligible_from = 14:02
    doc = make_session_doc("2026-12-21", "2026-12-24", seed=1)
    bundle = _bundle_from_doc(doc)
    meta = session_window_meta(bundle, 120.0)
    assert meta["window_source"] == "交易日历"
    # 若全部 tick 都在日历开盘前（如 09:00 场次被日历写 14:00），回退首笔 tick
    bundle2 = copy.deepcopy(bundle)
    bundle2.ticks.ts = bundle2.ticks.ts - 5 * 3600  # 前移 5 小时到 09:00
    meta2 = session_window_meta(bundle2, 120.0)
    assert meta2["window_source"].startswith("首笔tick兜底")
