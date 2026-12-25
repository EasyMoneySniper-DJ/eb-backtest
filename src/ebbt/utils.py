# -*- coding: utf-8 -*-
"""通用小工具：0.1 MWh 取整、时段集合解析、时间解析/格式化。"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

BJT = timezone(timedelta(hours=8))
EPS = 1e-9


def floor1(value: float) -> float:
    """向下取整到 0.1（交易申报 1 位小数口径）。"""
    if not (value > 0):
        return 0.0
    return int(float(value) * 10 + 1e-6) / 10.0


def parse_hour_set(raw: Any, default: str = "10-15") -> set[int]:
    """解析时段集合：支持 "10-15" / "10,11,12" / [10, 11] / "none"；返回 time_code 1..24。"""
    if raw is None or raw == "":
        raw = default
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in ("none", "off", "0", "false"):
            return set()
        items: list[Any] = [x for x in text.replace("，", ",").split(",") if x.strip()]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        return set()
    out: set[int] = set()
    for item in items:
        text = str(item).strip()
        if not text:
            continue
        m = re.match(r"^(\d{1,2})\s*[-~至]\s*(\d{1,2})$", text)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            for n in range(a, b + 1):
                if 1 <= n <= 24:
                    out.add(n)
            continue
        if text.isdigit():
            n = int(text)
            if 1 <= n <= 24:
                out.add(n)
    return out


def parse_ts(value: Any) -> float:
    """解析 tick 时间戳：epoch 秒（int/float）或 ISO 字符串（无时区按北京时间）。"""
    if value is None or value == "":
        raise ValueError("tick 缺 ts")
    if isinstance(value, (int, float)):
        f = float(value)
        if not math.isfinite(f):
            raise ValueError(f"非法 ts：{value!r}")
        return f
    text = str(value).strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", text):
        return float(text)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BJT)
        return dt.timestamp()
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt).replace(tzinfo=BJT).timestamp()
            except ValueError:
                continue
    raise ValueError(f"无法解析 ts：{value!r}")


def to_bjt(ts: float) -> datetime:
    return datetime.fromtimestamp(float(ts), BJT)
