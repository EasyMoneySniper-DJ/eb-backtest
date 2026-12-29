# -*- coding: utf-8 -*-
"""生成小型合成场次数据集（不含任何真实业务数据），用于演示/测试 ebbt。"""
from __future__ import annotations

import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BJT = timezone(timedelta(hours=8))


def _ts(org_date: str, h: int, m: int, s: int = 0) -> float:
    y, mo, d = (int(x) for x in org_date.split("-"))
    return datetime(y, mo, d, h, m, s, tzinfo=BJT).timestamp()


def make_session_doc(org_date: str, target_date: str, seed: int = 1) -> dict:
    rnd = random.Random(seed)
    # 以 2026-12 风格价格生成，保证 V1 规则有触发
    load = [round(12.0 + 4.0 * math.sin((h - 6) / 24 * 2 * math.pi), 3) for h in range(24)]
    base = [round(6.0 + 1.0 * math.sin((h - 6) / 24 * 2 * math.pi), 3) for h in range(24)]
    da = []
    advice = []
    hints = []
    for h in range(24):
        # 午间偏低，早晚偏高
        p = 420.0 + 20.0 * math.sin((h - 8) / 24 * 2 * math.pi) + rnd.uniform(-2, 2)
        if h in (0, 1, 2, 3, 4, 5, 21, 22, 23):
            adv, hint = "buy", "低风贴水关注"
        elif h in (9, 10, 11, 12, 13):
            adv, hint = "sell", "强风熔断"
        elif h in (17, 18, 19):
            adv, hint = "buy", "低风贴水关注"
        else:
            adv, hint = "", "中性"
        da.append(round(p, 2))
        advice.append(adv)
        hints.append(hint)
    ticks = []
    # 5s 盘口，覆盖 14:00-15:00（示例仅 60 分钟，足够触发与分批）
    start = _ts(org_date, 14, 0, 0)
    for step in range(720):  # 每 5 秒
        ts = start + step * 5
        # 每个事件只更新一个时点；轮转 24 槽，制造跨时点交错事件
        slot = step % 24
        h = slot
        base_mid = da[h] + 6.0 * math.sin(step / 37.0 + h * 0.4)
        ask1 = round(base_mid + 0.5, 1)
        bid1 = round(base_mid - 0.5, 1)
        ticks.append({
            "ts": ts,
            "time_code": slot + 1,
            "ask1": ask1,
            "bid1": bid1,
            "ask1_vol": 4.0 + (step % 5) * 0.3,
            "bid1_vol": 5.0 + (step % 4) * 0.2,
            "buy_limit": 20.0,
            "sell_limit": 20.0,
            "bid_eff": 1,
            "trade_role": "",
        })
    actual = [round(x + rnd.uniform(-3, 3), 2) for x in da]
    return {
        "schema_version": "1.0",
        "org_date": org_date,
        "target_date": target_date,
        "session_start": "14:00",
        "session_end": "16:00",
        "load24": load,
        "base24": base,
        "prior24": [0.0] * 24,
        "prior_role_vol": {"1": 0.0, "2": 0.0},
        "da_pred24": da,
        "advice24": advice,
        "signals24": [f"sig-{h}" for h in range(24)],
        "hints24": hints,
        "actual_da24": actual,
        "ticks": ticks,
        "meta": {"as_of": org_date, "synthetic": True},
    }


def make_synthetic_dataset(root: str | Path, count: int = 4) -> list[Path]:
    root = Path(root)
    sdir = root / "sessions"
    sdir.mkdir(parents=True, exist_ok=True)
    # 连续几个标的日：org 提前 2~3 天
    pairs = [
        ("2026-12-21", "2026-12-24"),
        ("2026-12-22", "2026-12-24"),
        ("2026-12-22", "2026-12-25"),
        ("2026-12-23", "2026-12-25"),
        ("2026-12-23", "2026-12-26"),
    ][:count]
    paths = []
    for i, (org, tgt) in enumerate(pairs):
        doc = make_session_doc(org, tgt, seed=i + 1)
        p = sdir / f"{org}__{tgt}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        paths.append(p)
    return paths


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="生成 ebbt 合成测试数据集")
    ap.add_argument("out_dir", nargs="?", default="synthetic_data")
    ap.add_argument("--count", type=int, default=4)
    args = ap.parse_args(argv)
    paths = make_synthetic_dataset(args.out_dir, args.count)
    print(f"已生成 {len(paths)} 个场次文件：{Path(args.out_dir).resolve() / 'sessions'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
