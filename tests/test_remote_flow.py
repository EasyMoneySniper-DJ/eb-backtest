# -*- coding: utf-8 -*-
import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest

from make_synthetic_dataset import make_session_doc
from ebbt import CompositeProvider, LocalPrivateProvider, RemoteCommonProvider, RemoteError
from ebbt import RunConfig, run_backtest
from ebbt.cli import main as cli_main


def _gzip_json(obj) -> bytes:
    return gzip.compress(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def _make_mock_server():
    sessions = []
    docs = {}
    for org, tgt, seed in [("2026-12-21", "2026-12-24", 1),
                           ("2026-12-22", "2026-12-24", 2),
                           ("2026-12-22", "2026-12-25", 3)]:
        key = f"{org}__{tgt}"
        docs[key] = make_session_doc(org, tgt, seed=seed)
        sessions.append({"key": key, "org_date": org, "target_date": tgt,
                         "has_ticks": True, "has_boundary": True,
                         "has_timesfm": True, "has_actual_da": True})
    requests_log = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _check(self):
            auth = self.headers.get("Authorization", "")
            if auth != "Bearer ebt_test_token":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"bad token"}')
                return False
            return True

        def do_GET(self):
            requests_log.append(self.path)
            if not self._check():
                return
            path = urlparse(self.path).path
            if path == "/api/ebbt/common/me":
                body = {"ok": True, "data": {"company": "demo_company", "token_id": "tok_test",
                                             "scopes": ["common:read"]}}
                raw = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/ebbt/common/sessions":
                body = {"ok": True, "data": {"total": len(sessions), "sessions": sessions}}
            elif path.startswith("/api/ebbt/common/session/"):
                key = path.rsplit("/", 1)[-1]
                doc = docs.get(key)
                if doc is None:
                    self.send_response(404); self.end_headers(); return
                body = {"ok": True, "data": {
                    "key": key, "org_date": doc["org_date"], "target_date": doc["target_date"],
                    "session_start": doc["session_start"], "session_end": doc["session_end"],
                    "advice24": doc["advice24"], "hints24": doc["hints24"],
                    "signals24": doc["signals24"], "da_pred24": doc["da_pred24"],
                    "actual_da24": doc["actual_da24"], "has_ticks": True,
                    "has_boundary": True, "has_timesfm": True, "has_actual_da": True,
                }}
            elif path.startswith("/api/ebbt/common/ticks/"):
                key = path.rsplit("/", 1)[-1]
                doc = docs.get(key)
                if doc is None:
                    self.send_response(404); self.end_headers(); return
                raw = _gzip_json({"ticks": doc["ticks"]})
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.end_headers()
                self.wfile.write(raw)
                return
            else:
                self.send_response(404); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, docs, requests_log


def _write_private(root: Path, docs: dict):
    root.mkdir(parents=True, exist_ok=True)
    seen = set()
    for doc in docs.values():
        tgt = doc["target_date"]
        if tgt in seen:
            continue
        seen.add(tgt)
        (root / f"{tgt}.json").write_text(json.dumps({
            "target_date": tgt,
            "load24": doc["load24"],
            "base24": doc["base24"],
            "actual_load24": [round(x * 0.98, 3) for x in doc["load24"]],
        }, ensure_ascii=False), encoding="utf-8")


def test_remote_login_composite_and_backtest(tmp_path, monkeypatch, capsys):
    server, docs, requests_log = _make_mock_server()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("EBT_CREDENTIALS_FILE", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("EBT_CACHE_DIR", str(tmp_path / "cache"))
    try:
        assert cli_main(["login", "--server", base_url, "--token", "ebt_test_token"]) == 0
        out = capsys.readouterr().out
        assert "登录成功" in out and "demo_company" in out
        assert (tmp_path / "credentials.json").is_file()

        # whoami / remote provider via saved credentials + env
        assert cli_main(["whoami"]) == 0
        assert "demo_company" in capsys.readouterr().out

        private_dir = tmp_path / "private"
        _write_private(private_dir, docs)
        common = RemoteCommonProvider()
        provider = CompositeProvider(common, LocalPrivateProvider(private_dir))
        keys = provider.list_sessions("2026-12-01", "2026-12-31")
        assert len(keys) == 3
        for k in keys:
            assert provider.validate_session(k).status == "usable"
        summary = run_backtest(RunConfig(
            strategy="v1", provider=provider, out_dir=tmp_path / "run",
            params={"r5_threshold": 10, "r7_bid_discount": 5},
        ), verbose=False)
        assert summary["sessions_tested"] == 3
        assert summary["total_orders"] > 0
        assert summary["strategy_id"] == "v1"

        # 第二次运行应命中本地缓存（不重复拉 tick/session 元数据）
        n_before = len(requests_log)
        provider2 = CompositeProvider(RemoteCommonProvider(), LocalPrivateProvider(private_dir))
        run_backtest(RunConfig(strategy="v1", provider=provider2,
                               out_dir=tmp_path / "run2",
                               params={"r5_threshold": 10, "r7_bid_discount": 5}),
                     verbose=False)
        # 仅 sessions 列表一次（缓存未复用 list？）不应再拉 session/ticks
        new_paths = requests_log[n_before:]
        assert not any("/ticks/" in p for p in new_paths)
        assert not any("/session/" in p for p in new_paths)

        # 无效 token → 401
        with pytest.raises(RemoteError) as ei:
            RemoteCommonProvider(base_url, "wrong_token").me()
        assert "401" in str(ei.value)
    finally:
        server.shutdown()
        server.server_close()


def test_composite_reports_missing_private_data(tmp_path):
    from ebbt import LocalJSONProvider
    # 用纯本地模拟 common：LocalJSONProvider 需要完整 bundle；这里验证 private 缺失校验
    private_dir = tmp_path / "private_empty"
    private_dir.mkdir()
    from ebbt.models import SessionKey
    priv = LocalPrivateProvider(private_dir)
    ok, reason = priv.validate_private(SessionKey("2026-12-21", "2026-12-24", 3))
    assert not ok and "私有数据" in reason
