# -*- coding: utf-8 -*-
"""远端公共数据 Provider（登录我方服务器，按 API Token 只读拉取公共回测数据）。

公共数据范围：交易日历/场次、5s tick、边界建议 advice24、TimesFM 预测价、实际日前价。
本地私有数据（底仓/预测用电/实际用电）由 `LocalPrivateProvider` 提供，通过 `CompositeProvider` 合并。
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ebbt import credentials as cred_mod
from ebbt.models import SessionBundle, SessionKey, SessionValidation
from ebbt.ticks import normalize_ticks

SKIP_REMOTE_UNAVAILABLE = "远端公共数据不可用"


class RemoteError(RuntimeError):
    pass


class RemoteCommonProvider:
    """通过 Bearer API Token 访问 `/api/ebbt/common/*` 的只读公共数据 Provider。"""

    def __init__(self, server_url: str | None = None, token: str | None = None, *,
                 ca_bundle: str | None = None, cache_dir: str | Path | None = None,
                 timeout: float = 60.0, cache_ttl_sec: float = 300.0) -> None:
        creds = cred_mod.load_credentials()
        self.server_url = str(server_url or creds.get("server_url") or "").strip().rstrip("/")
        self.token = str(token or creds.get("token") or "").strip()
        self.ca_bundle = str(ca_bundle if ca_bundle is not None else (creds.get("ca_bundle") or "")).strip()
        if not self.server_url:
            raise RemoteError("缺少服务器地址：请先 ebbt login --server ... --token ... 或传 server_url")
        if not self.token:
            raise RemoteError("缺少 API Token：请先 ebbt login ... 或传 token")
        if cache_dir is None:
            env_cache = os.environ.get("EBT_CACHE_DIR", "").strip()
            if env_cache:
                base = Path(env_cache).expanduser() / "remote"
            else:
                base = Path.home() / ".cache" / "ebbt" / "remote"
            tag = hashlib.sha256(self.server_url.encode("utf-8")).hexdigest()[:12]
            cache_dir = base / tag
        self.cache_dir = Path(cache_dir).expanduser()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = float(timeout)
        self.cache_ttl_sec = float(cache_ttl_sec)
        self._sessions: list[dict[str, Any]] | None = None
        self._meta_cache: dict[str, dict[str, Any]] = {}
        self._ssl_ctx = self._make_ssl_context()

    def _make_ssl_context(self) -> ssl.SSLContext | None:
        if not self.server_url.lower().startswith("https://"):
            return None
        ctx = ssl.create_default_context()
        if self.ca_bundle:
            path = Path(self.ca_bundle).expanduser()
            if not path.is_file():
                raise RemoteError(f"CA 证书不存在：{path}")
            ctx.load_verify_locations(cafile=str(path))
            return ctx
        # 随包附带 GCL 自签 CA（仅作为额外信任根叠加到系统根证书，不替换）
        bundled = Path(__file__).resolve().parents[1] / "gcl-ca.crt"
        if bundled.is_file():
            try:
                ctx.load_verify_locations(cafile=str(bundled))
            except Exception:
                pass
        return ctx

    def _request(self, path: str, *, params: dict[str, Any] | None = None,
                 raw: bool = False) -> Any:
        url = self.server_url + path
        if params:
            q = {k: str(v) for k, v in params.items() if v is not None and str(v) != ""}
            if q:
                url += "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "ebbt/0.1",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._ssl_ctx) as resp:
                body = resp.read()
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode("utf-8")).get("error") or e.reason
            except Exception:
                detail = e.reason
            raise RemoteError(f"服务器返回 HTTP {e.code}：{detail}") from None
        except urllib.error.URLError as e:
            raise RemoteError(f"无法连接服务器 {self.server_url}：{e.reason}") from None
        if raw:
            return body
        try:
            doc = json.loads(body.decode("utf-8"))
        except Exception:
            raise RemoteError("服务器返回非 JSON 响应") from None
        if not isinstance(doc, dict) or doc.get("ok") is False:
            raise RemoteError((doc or {}).get("error") or "服务器返回失败")
        return doc.get("data")

    # 远端只读公共元数据 -----------------------------------------------------
    def me(self) -> dict[str, Any]:
        return self._request("/api/ebbt/common/me")

    def _sessions_file(self) -> Path:
        return self.cache_dir / "sessions.json"

    def _load_sessions(self, start_target: str | None = None, end_target: str | None = None,
                       start_org: str | None = None, end_org: str | None = None) -> list[dict[str, Any]]:
        params = {"start_target": start_target, "end_target": end_target,
                  "start_org": start_org, "end_org": end_org}
        try:
            data = self._request("/api/ebbt/common/sessions", params=params)
            rows = data.get("sessions") if isinstance(data, dict) else data
            if not isinstance(rows, list):
                raise RemoteError("远端 sessions 返回格式异常")
            if not any(params.values()):
                self._sessions_file().write_text(
                    json.dumps({"fetched_at": time.time(), "sessions": rows},
                               ensure_ascii=False, indent=2),
                    encoding="utf-8")
            return rows
        except RemoteError:
            cache = self._sessions_file()
            if cache.is_file() and not any(params.values()):
                try:
                    doc = json.loads(cache.read_text(encoding="utf-8"))
                    if isinstance(doc.get("sessions"), list):
                        return doc["sessions"]
                except Exception:
                    pass
            raise

    def list_sessions(self, start_target: str | None = None, end_target: str | None = None,
                      start_org: str | None = None, end_org: str | None = None) -> list[SessionKey]:
        rows = self._load_sessions(start_target, end_target, start_org, end_org)
        self._sessions = rows
        out = []
        for r in rows:
            org = str(r.get("org_date") or "")
            tgt = str(r.get("target_date") or "")
            if not org or not tgt:
                continue
            try:
                lag = int(r.get("lag"))
            except (TypeError, ValueError):
                from datetime import datetime
                lag = (datetime.strptime(tgt, "%Y-%m-%d") - datetime.strptime(org, "%Y-%m-%d")).days
            out.append(SessionKey(org, tgt, lag))
        return out

    def _session_row(self, key: SessionKey) -> dict[str, Any] | None:
        if self._sessions is None:
            self._sessions = self._load_sessions()
        for r in self._sessions:
            if str(r.get("org_date")) == key.org_date and str(r.get("target_date")) == key.target_date:
                return r
        return None

    def validate_session(self, key: SessionKey) -> SessionValidation:
        val = SessionValidation(key=key)
        row = self._session_row(key)
        if row is None:
            val.status = "skipped"
            val.skip_reason = "远端无该场次"
            return val
        val.has_ticks = bool(row.get("has_ticks"))
        val.has_boundary = bool(row.get("has_boundary"))
        val.has_timesfm = bool(row.get("has_timesfm"))
        val.has_da_pred = val.has_boundary and val.has_timesfm
        val.has_actual_da = bool(row.get("has_actual_da"))
        if not val.has_ticks:
            val.status = "skipped"; val.skip_reason = "远端缺 tick 归档"; return val
        if not val.has_boundary:
            val.status = "skipped"; val.skip_reason = "远端缺边界建议 advice24"; return val
        if not val.has_timesfm:
            val.status = "skipped"; val.skip_reason = "远端缺 TimesFM 预测价"; return val
        return val

    def _meta_path(self, key: SessionKey) -> Path:
        d = self.cache_dir / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key.org_date}__{key.target_date}.json"

    def session_meta(self, key: SessionKey, *, refresh: bool = False) -> dict[str, Any]:
        k = f"{key.org_date}__{key.target_date}"
        if not refresh and k in self._meta_cache:
            return self._meta_cache[k]
        path = self._meta_path(key)
        if not refresh and path.is_file():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(doc, dict):
                    self._meta_cache[k] = doc
                    return doc
            except Exception:
                pass
        data = self._request(f"/api/ebbt/common/session/{k}")
        if not isinstance(data, dict):
            raise RemoteError(f"远端场次元数据格式异常：{k}")
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self._meta_cache[k] = data
        return data

    def _ticks_file(self, key: SessionKey) -> Path:
        d = self.cache_dir / "ticks"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key.org_date}__{key.target_date}.json.gz"

    def load_ticks(self, key: SessionKey, *, refresh: bool = False) -> Any:
        path = self._ticks_file(key)
        if refresh or not path.is_file():
            raw = self._request(f"/api/ebbt/common/ticks/{key.org_date}__{key.target_date}", raw=True)
            path.write_bytes(raw)
        raw = path.read_bytes()
        if raw[:2] == b"\x1f\x8b":
            doc = json.loads(gzip.decompress(raw).decode("utf-8"))
        else:
            doc = json.loads(raw.decode("utf-8"))
        return normalize_ticks(doc)

    def load_session(self, key: SessionKey) -> SessionBundle:
        meta = self.session_meta(key)
        if not meta.get("has_ticks"):
            raise RemoteError(f"远端场次缺少 tick：{key.org_date}__{key.target_date}")
        ticks = self.load_ticks(key)
        def _list24(name: str, default: Any = None) -> list[Any]:
            v = meta.get(name)
            if not isinstance(v, list):
                return [default] * 24
            return (list(v) + [default] * 24)[:24]
        return SessionBundle(
            key=key,
            session_start=str(meta.get("session_start") or ""),
            session_end=str(meta.get("session_end") or ""),
            load24=[0.0] * 24,
            base24=[0.0] * 24,
            prior24=[0.0] * 24,
            da_pred24=_list24("da_pred24", None),
            advice24=[str(x or "") for x in _list24("advice24", "")],
            actual_da24=_list24("actual_da24", None),
            actual_load24=[None] * 24,
            signals24=[str(x or "") for x in _list24("signals24", "")],
            hints24=[str(x or "") for x in _list24("hints24", "")],
            market_price24=_list24("market_price24", None),
            market_volume24=_list24("market_volume24", None),
            ticks=ticks,
            meta={"remote": True, "source_key": f"{key.org_date}__{key.target_date}",
                  "boundary_as_of": meta.get("boundary_as_of", ""),
                  "timesfm_as_of": meta.get("timesfm_as_of", "")},
        )
