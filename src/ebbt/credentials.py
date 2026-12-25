# -*- coding: utf-8 -*-
"""库登录凭据存储（API Token）。

路径：`$EBT_CREDENTIALS_FILE` 或 `~/.config/ebbt/credentials.json`（权限 600）。
环境变量覆盖：`EBT_SERVER` / `EBT_TOKEN` / `EBT_CA_BUNDLE` / `EBT_CACHE_DIR`。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def credentials_path() -> Path:
    env = os.environ.get("EBT_CREDENTIALS_FILE", "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".config" / "ebbt" / "credentials.json"


def load_credentials() -> dict[str, Any]:
    path = credentials_path()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                data.update(doc)
        except Exception:
            pass
    for env_key, field in (("EBT_SERVER", "server_url"), ("EBT_TOKEN", "token"),
                           ("EBT_CA_BUNDLE", "ca_bundle")):
        val = os.environ.get(env_key, "").strip()
        if val:
            data[field] = val
    return data


def save_credentials(server_url: str, token: str, ca_bundle: str = "") -> Path:
    path = credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"server_url": str(server_url).strip().rstrip("/"),
           "token": str(token).strip(), "ca_bundle": str(ca_bundle or "").strip()}
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def clear_credentials() -> bool:
    path = credentials_path()
    if path.is_file():
        try:
            path.unlink()
            return True
        except OSError:
            return False
    return False
