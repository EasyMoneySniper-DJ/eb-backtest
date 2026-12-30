# -*- coding: utf-8 -*-
"""公共数据（服务器）+ 本地私有数据（底仓/用电）合并 Provider。"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from ebbt.models import SessionBundle, SessionKey, SessionValidation
from ebbt.providers.base import DataProvider
from ebbt.providers.private import LocalPrivateProvider


class CompositeProvider:
    """把 RemoteCommonProvider（tick/日历/价格/advice）与本地私有数据合并成完整回测数据。"""

    def __init__(self, common: DataProvider, private: Any) -> None:
        self.common = common
        self.private = private

    def list_sessions(self, start_target: str | None = None, end_target: str | None = None,
                      start_org: str | None = None, end_org: str | None = None) -> list[SessionKey]:
        return self.common.list_sessions(start_target=start_target, end_target=end_target,
                                          start_org=start_org, end_org=end_org)

    def validate_session(self, key: SessionKey) -> SessionValidation:
        val = self.common.validate_session(key)
        if val.status == "skipped":
            return val
        if hasattr(self.private, "validate_private"):
            ok, reason = self.private.validate_private(key)
            if not ok:
                val.status = "skipped"
                val.skip_reason = reason
                return val
        elif hasattr(self.private, "validate_session"):
            pval = self.private.validate_session(key)
            if pval.status == "skipped":
                val.status = "skipped"
                val.skip_reason = pval.skip_reason or "私有数据缺失"
                return val
        # 私有数据提供 load24/base24 后，完整就绪条件以私有校验为准
        val.has_load24 = True
        val.has_base24 = True
        return val

    def load_session(self, key: SessionKey) -> SessionBundle:
        bundle = self.common.load_session(key)
        if isinstance(self.private, LocalPrivateProvider) or hasattr(self.private, "load_private"):
            doc = self.private.load_private(key)
        else:
            p_bundle = self.private.load_session(key)
            doc = {
                "load24": p_bundle.load24,
                "base24": p_bundle.base24,
                "actual_load24": p_bundle.actual_load24,
                "prior24": p_bundle.prior24,
                "prior_role_vol": p_bundle.prior_role_vol,
                "meta": p_bundle.meta,
            }
        load24 = [float(v or 0.0) for v in (doc.get("load24") or [0.0] * 24)[:24]]
        base24 = [float(v or 0.0) for v in (doc.get("base24") or [0.0] * 24)[:24]]
        if len(load24) < 24 or len(base24) < 24:
            raise ValueError("私有数据 load24/base24 必须为 24 点数组")
        actual_load = bundle.actual_load24
        if isinstance(doc.get("actual_load24"), list):
            actual_load = [float(v) if v is not None else None
                           for v in (list(doc["actual_load24"]) + [None] * 24)[:24]]
        prior24 = bundle.prior24
        if isinstance(doc.get("prior24"), list):
            prior24 = [float(v or 0.0) for v in (list(doc["prior24"]) + [0.0] * 24)[:24]]
        elif isinstance(doc.get("prior_eb24"), list):
            prior24 = [float(v or 0.0) for v in (list(doc["prior_eb24"]) + [0.0] * 24)[:24]]
        prior_role = bundle.prior_role_vol
        if isinstance(doc.get("prior_role_vol"), dict):
            try:
                prior_role = {
                    "1": float(doc["prior_role_vol"].get("1") or doc["prior_role_vol"].get(1) or 0.0),
                    "2": float(doc["prior_role_vol"].get("2") or doc["prior_role_vol"].get(2) or 0.0),
                }
            except Exception:
                pass
        market_price = bundle.market_price24
        if isinstance(doc.get("market_price24"), list):
            market_price = [float(v) if v is not None else None
                            for v in (list(doc["market_price24"]) + [None] * 24)[:24]]
        market_vol = bundle.market_volume24
        if isinstance(doc.get("market_volume24"), list):
            market_vol = [float(v) if v is not None else None
                          for v in (list(doc["market_volume24"]) + [None] * 24)[:24]]
        return replace(bundle, load24=load24, base24=base24, actual_load24=actual_load,
                       prior24=prior24, prior_role_vol=prior_role,
                       market_price24=market_price, market_volume24=market_vol)
