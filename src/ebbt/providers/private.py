# -*- coding: utf-8 -*-
"""本地私有数据源：其他售电公司只需提供自己的底仓/预测用电/实际用电。

支持目录扫描（`<root>/private/*.json` 或 `<root>/sessions/*.json` 或 `<root>/*.json`），
每份 JSON 描述某标的日（可选限定组织日）的私有数据：
    {
      "org_date": "2026-12-21",        // 可选；缺省则该 target_date 适用于所有组织日
      "target_date": "2026-12-24",     // 必填
      "load24": [...24 个数字...],       // 必填：预测用电（MWh/小时）
      "base24": [...24 个数字...],       // 必填：中长期底仓（MWh/小时）
      "actual_load24": [...24 个数字...],// 可选：实际用电（MWh/小时）
      "prior24": [...24 个数字...],      // 可选：前场能量块净持仓
      "prior_role_vol": {"1": 0, "2": 0} // 可选：上一场买卖量
    }
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ebbt.models import SessionBundle, SessionKey


class LocalPrivateProvider:
    MISSING_REASON = "缺私有数据（base24 / load24）"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        for sub in ("private", "sessions"):
            if (self.root / sub).is_dir():
                self.base_dir = self.root / sub
                break
        else:
            self.base_dir = self.root
        self._index: dict[tuple[str, str], Path] = {}
        self._target_index: dict[str, Path] = {}
        self._cache: dict[SessionKey, dict[str, Any]] = {}
        self._scan()

    def _scan(self) -> None:
        for path in sorted(self.base_dir.glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(doc, dict):
                continue
            tgt = str(doc.get("target_date") or "").strip()
            if not tgt:
                stem = path.stem
                if "__" in stem:
                    _, tgt = stem.split("__", 1)
                else:
                    tgt = stem
            if len(tgt) != 10:
                continue
            org = str(doc.get("org_date") or "").strip()
            if len(org) == 10:
                self._index[(org, tgt)] = path
            else:
                self._target_index[tgt] = path

    def _path_for(self, key: SessionKey) -> Path | None:
        return self._index.get((key.org_date, key.target_date)) or self._target_index.get(key.target_date)

    def _doc_for(self, key: SessionKey) -> dict[str, Any] | None:
        path = self._path_for(key)
        if path is None:
            return None
        cached = self._cache.setdefault(path, None)  # type: ignore[arg-type]
        if isinstance(cached, dict):
            return cached
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return None
        self._cache[path] = doc
        return doc

    def validate_private(self, key: SessionKey) -> tuple[bool, str]:
        try:
            doc = self._doc_for(key)
        except Exception as exc:  # noqa: BLE001
            return False, f"私有数据解析失败：{exc}"
        if not isinstance(doc, dict):
            return False, self.MISSING_REASON
        sv = doc.get("schema_version")
        if sv is not None and str(sv).strip() not in ("1.0", "1"):
            return False, f"不支持的私有数据 schema_version：{sv}"
        load = doc.get("load24")
        base = doc.get("base24")
        if not isinstance(load, list) or len(load) != 24 or not any(v is not None for v in load):
            return False, "私有数据缺 load24（预测用电 24 点）"
        if not isinstance(base, list) or len(base) != 24 or not any(v is not None for v in base):
            return False, "私有数据缺 base24（中长期底仓 24 点）"
        return True, ""

    def load_private(self, key: SessionKey) -> dict[str, Any]:
        doc = self._doc_for(key)
        if not isinstance(doc, dict):
            raise FileNotFoundError(f"缺私有数据：{key.org_date}->{key.target_date}")
        return doc

    def load_session(self, key: SessionKey) -> SessionBundle:
        raise NotImplementedError("LocalPrivateProvider 只提供私有数据，请用 CompositeProvider 与公共数据源合并")
