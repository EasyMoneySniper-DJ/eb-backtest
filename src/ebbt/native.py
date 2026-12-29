# -*- coding: utf-8 -*-
"""可选 C++ 原生事件内核（ctypes，无第三方扩展依赖）。

- 源文件：`ebbt/native/core.cpp`（随包分发）
- 构建产物：`$EBT_NATIVE_CACHE` 或 `~/.cache/ebbt/libebbt_core.{dylib,so}`，首次使用/源码更新自动编译
- 无编译器或编译失败时：`available()` 返回 False，V1 自动退回纯 Python 参考实现
"""
from __future__ import annotations

import ctypes
import math
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from ebbt.models import SessionBundle
from ebbt.utils import to_bjt  # noqa: F401
from ebbt import v1_engine as v1e

NATIVE_DIR = Path(__file__).resolve().parent / "native"
SOURCE = NATIVE_DIR / "core.cpp"
_LIB_NAME = "libebbt_core.dylib" if sys.platform == "darwin" else "libebbt_core.so"
_LOCK = threading.Lock()
_LIB: ctypes.CDLL | None = None
_LOAD_ERR = ""
_TRIED = False


class EbbtTrade(ctypes.Structure):
    _fields_ = [
        ("slot", ctypes.c_int32),
        ("action", ctypes.c_int32),
        ("rule", ctypes.c_int32),
        ("ts", ctypes.c_double),
        ("exec_px", ctypes.c_double),
        ("amount", ctypes.c_double),
        ("position_before", ctypes.c_double),
        ("position_after", ctypes.c_double),
        ("total_before", ctypes.c_double),
        ("total_after", ctypes.c_double),
        ("load", ctypes.c_double),
        ("base", ctypes.c_double),
        ("da_pred", ctypes.c_double),
        ("actual_da", ctypes.c_double),
        ("ask1", ctypes.c_double),
        ("bid1", ctypes.c_double),
        ("edge_vs_da", ctypes.c_double),
        ("edge_vs_actual", ctypes.c_double),
    ]


def _cache_dir() -> Path:
    env = os.environ.get("EBT_NATIVE_CACHE", "").strip()
    base = Path(env).expanduser() if env else (Path.home() / ".cache" / "ebbt")
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base
    except OSError:
        alt = Path(os.environ.get("TMPDIR", "/tmp")) / "ebbt_native_cache"
        alt.mkdir(parents=True, exist_ok=True)
        return alt


def _compiler() -> str | None:
    for cand in (os.environ.get("CXX"), "clang++", "g++", "c++"):
        if cand and shutil.which(cand):
            return cand
    return None


def _configure(lib: ctypes.CDLL) -> None:
    dptr = ctypes.POINTER(ctypes.c_double)
    iptr = ctypes.POINTER(ctypes.c_int32)
    trade_ptr = ctypes.POINTER(EbbtTrade)
    lib.ebbt_run_v1_session.restype = ctypes.c_int32
    lib.ebbt_run_v1_session.argtypes = [
        ctypes.c_int32,               # n_events
        dptr,                         # ts
        iptr,                         # slot
        dptr, dptr, dptr, dptr,       # ask, bid, ask_vol, bid_vol
        dptr, dptr, dptr,             # buy_limit, sell_limit, bid_eff
        iptr,                         # trade_role
        dptr, dptr, dptr, dptr, dptr, dptr,  # load/base/prior/prior_r1/da/actual
        iptr,                         # advice
        iptr,                         # disabled_rules
        iptr,                         # neutral_skip
        iptr,                         # r5_skip
        ctypes.c_int32,               # skip_trade_mask
        dptr,                         # prior_role_vol
        ctypes.c_double,              # eligible_from_ts
        ctypes.c_double,              # end_ts
        ctypes.c_double,              # r5_threshold
        ctypes.c_double,              # r7_bid_discount
        ctypes.c_double,              # strong_buy_amount
        ctypes.c_double,              # order_gap_sec
        ctypes.c_double,              # max_spread_abs
        ctypes.c_double,              # max_spread_pct
        ctypes.c_int32,               # depth_cap
        ctypes.c_int32,               # allow_refill
        ctypes.c_int32,               # max_trades
        trade_ptr,                    # out_trades
    ]


def build_native(force: bool = False) -> tuple[bool, str]:
    """编译 C++ 内核（源码未更新且产物存在时跳过）。"""
    global _LIB, _LOAD_ERR, _TRIED
    with _LOCK:
        _TRIED = True
        _LIB = None
        _LOAD_ERR = ""
        if not SOURCE.is_file():
            _LOAD_ERR = f"缺少源文件 {SOURCE}"
            return False, _LOAD_ERR
        bin_path = _cache_dir() / _LIB_NAME
        if force or (not bin_path.is_file()) or bin_path.stat().st_mtime < SOURCE.stat().st_mtime:
            cxx = _compiler()
            if not cxx:
                _LOAD_ERR = "未找到 C++ 编译器（clang++/g++/c++）；将使用 Python 参考实现"
                return False, _LOAD_ERR
            tmp = bin_path.with_name(bin_path.name + f".{os.getpid()}.tmp")
            cmd = [cxx, "-O3", "-std=c++17", "-shared", "-fPIC", str(SOURCE), "-o", str(tmp)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                _LOAD_ERR = f"编译失败：{proc.stderr.strip()[:400]}"
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                return False, _LOAD_ERR
            try:
                tmp.replace(bin_path)
            except OSError as exc:
                _LOAD_ERR = f"写入构建产物失败：{exc}"
                return False, _LOAD_ERR
        try:
            lib = ctypes.CDLL(str(bin_path))
            lib.ebbt_core_version.restype = ctypes.c_int32
            lib.ebbt_trade_size.restype = ctypes.c_int32
            if int(lib.ebbt_trade_size()) != ctypes.sizeof(EbbtTrade):
                raise RuntimeError("struct size mismatch with native core")
            _configure(lib)
            _LIB = lib
            return True, f"native ok: {bin_path} (v{lib.ebbt_core_version()})"
        except Exception as exc:  # noqa: BLE001
            _LOAD_ERR = f"加载失败：{type(exc).__name__}: {exc}"
            _LIB = None
            return False, _LOAD_ERR


def available() -> bool:
    global _TRIED
    if _LIB is not None:
        return True
    if _TRIED and _LOAD_ERR:
        return False
    ok, _ = build_native(force=False)
    return ok


def load_error() -> str:
    return _LOAD_ERR


def run_v1_session(bundle: SessionBundle, params: dict[str, Any], *,
                   max_trades: int = 8192) -> list[dict[str, Any]]:
    if not available():
        raise RuntimeError(f"native unavailable: {_LOAD_ERR}")
    lib = _LIB
    assert lib is not None
    arr = v1e.build_session_arrays(bundle, params)
    meta = v1e.session_meta(bundle, arr, params)
    if arr.n_events == 0:
        return []

    def _c_d(a: Any):
        return a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))

    def _c_i(a: Any):
        return a.ctypes.data_as(ctypes.POINTER(ctypes.c_int32))

    out = (EbbtTrade * max_trades)()
    n = int(lib.ebbt_run_v1_session(
        ctypes.c_int32(int(arr.n_events)),
        _c_d(arr.ev_ts), _c_i(arr.ev_slot),
        _c_d(arr.ev_ask), _c_d(arr.ev_bid),
        _c_d(arr.ev_ask_vol), _c_d(arr.ev_bid_vol),
        _c_d(arr.ev_buy_limit), _c_d(arr.ev_sell_limit),
        _c_d(arr.ev_bid_eff), _c_i(arr.ev_trade_role),
        _c_d(arr.load24), _c_d(arr.base24), _c_d(arr.prior24),
        _c_d(arr.prior_r1_used), _c_d(arr.da_pred), _c_d(arr.actual_da),
        _c_i(arr.advice), _c_i(arr.disabled_rules),
        _c_i(arr.neutral_skip), _c_i(arr.r5_skip),
        ctypes.c_int32(v1e.hour_mask_param(params.get("skip_trade_hours"))),
        _c_d(arr.prior_role_vol),
        float(meta["eligible_from_ts"]), float(meta["end_ts"]),
        float(params.get("r5_threshold", 5.0)),
        float(params.get("r7_bid_discount", 0.0)),
        float(params.get("strong_buy_amount", 30.0)),
        float(params.get("order_gap_sec", 10)),
        float(params.get("max_spread_abs", 0.0) or 0.0),
        float(params.get("max_spread_pct", 0.0) or 0.0),
        1 if params.get("depth_cap", True) else 0,
        1 if params.get("allow_refill", True) else 0,
        int(max_trades), ctypes.cast(out, ctypes.POINTER(EbbtTrade)),
    ))
    if n < 0:
        raise RuntimeError(f"native kernel error {n}")
    fills: list[dict[str, Any]] = []
    for i in range(n):
        t = out[i]
        fills.append({
            "slot": int(t.slot), "action": int(t.action), "rule": int(t.rule),
            "ts": float(t.ts), "exec_px": float(t.exec_px), "amount": float(t.amount),
            "position_before": float(t.position_before), "position_after": float(t.position_after),
            "total_before": float(t.total_before), "total_after": float(t.total_after),
            "load": float(t.load), "base": float(t.base), "da_pred": float(t.da_pred),
            "actual_da": None if math.isnan(float(t.actual_da)) else float(t.actual_da),
            "ask1": float(t.ask1), "bid1": float(t.bid1),
            "edge_vs_da": float(t.edge_vs_da),
            "edge_vs_actual": None if math.isnan(float(t.edge_vs_actual)) else float(t.edge_vs_actual),
        })
    return [v1e.fill_to_trade(f, bundle, params, meta) for f in fills]


if __name__ == "__main__":
    ok, msg = build_native(force=True)
    print(("OK " if ok else "FAIL ") + msg)
    raise SystemExit(0 if ok else 1)
