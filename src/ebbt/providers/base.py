# -*- coding: utf-8 -*-
"""数据提供方接口：其他售电公司/数据源只需实现这两组方法即可接入回测。"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from ebbt.models import SessionBundle, SessionKey, SessionValidation


@runtime_checkable
class DataProvider(Protocol):
    """标准数据提供方协议（只读；runtime-checkable）。

    实现 3 个方法即可接入：list_sessions / validate_session / load_session。
    方法签名、SessionKey/SessionValidation/SessionBundle 字段见 INTERFACES.md。
    """

    def list_sessions(self, start_target: str | None = None, end_target: str | None = None,
                      start_org: str | None = None, end_org: str | None = None) -> list[SessionKey]:
        ...

    def validate_session(self, key: SessionKey) -> SessionValidation:
        ...

    def load_session(self, key: SessionKey) -> SessionBundle:
        ...
