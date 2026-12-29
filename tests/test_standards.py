# -*- coding: utf-8 -*-
"""v0.2.1: standard interface contracts, JSON schemas and schema_version guards."""
from __future__ import annotations

import json

import pytest

from make_synthetic_dataset import make_synthetic_dataset, make_session_doc
from ebbt import DataProvider, LocalJSONProvider, SCHEMA_VERSION, run_backtest, RunConfig
from ebbt.interfaces import SCHEMA_DIR, interface_manifest


def test_schema_files_and_provider_protocol(tmp_path):
    assert SCHEMA_VERSION == "1.0"
    for name in ("session.schema.json", "private.schema.json", "manifest.schema.json"):
        p = SCHEMA_DIR / name
        assert p.is_file(), p
        doc = json.loads(p.read_text(encoding="utf-8"))
        assert doc["$schema"].startswith("https://json-schema.org/")
    make_synthetic_dataset(tmp_path, count=1)
    prov = LocalJSONProvider(tmp_path)
    assert isinstance(prov, DataProvider)


def test_session_and_private_schemas_validate_examples(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    session_schema = json.loads((SCHEMA_DIR / "session.schema.json").read_text(encoding="utf-8"))
    private_schema = json.loads((SCHEMA_DIR / "private.schema.json").read_text(encoding="utf-8"))
    doc = make_session_doc("2026-12-21", "2026-12-24", seed=1)
    assert doc["schema_version"] == "1.0"
    jsonschema.validate(doc, session_schema)
    priv = {
        "schema_version": "1.0", "target_date": "2026-12-24",
        "load24": [12.0] * 24, "base24": [6.0] * 24,
    }
    jsonschema.validate(priv, private_schema)


def test_manifest_schema_and_summary_schema_version(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    make_synthetic_dataset(tmp_path / "data", count=2)
    out = tmp_path / "run"
    summary = run_backtest(RunConfig(data_dir=tmp_path / "data", out_dir=out), verbose=False)
    assert summary["schema_version"] == SCHEMA_VERSION
    mf = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert mf["schema_version"] == SCHEMA_VERSION
    schema = json.loads((SCHEMA_DIR / "manifest.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(mf, schema)


def test_unknown_schema_version_skipped_fail_closed(tmp_path):
    make_synthetic_dataset(tmp_path, count=1)
    prov = LocalJSONProvider(tmp_path)
    key = prov.list_sessions()[0]
    p = prov._files[key]
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["schema_version"] = "9.9"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    prov2 = LocalJSONProvider(tmp_path)
    val = prov2.validate_session(key)
    assert val.status == "skipped" and "schema_version" in val.skip_reason


def test_interfaces_cli_manifest(capsys):
    from ebbt.cli import main
    assert main(["interfaces"]) == 0
    m = json.loads(capsys.readouterr().out)
    assert m["framework"] == "ebbt"
    assert m["schema_version"] == SCHEMA_VERSION
    assert "interfaces" in m["cli_commands"]
    assert {"session", "private", "manifest"} <= set(m["schemas"])
    assert "daily.csv" in m["artifacts"] and "equity_curve.svg" in m["artifacts"]
    assert any(s["id"] == "v1" for s in m["strategies"])


def test_interface_manifest_has_schema_files():
    m = interface_manifest()
    assert m["schema_version"] == SCHEMA_VERSION
    for rel in m["schemas"].values():
        assert (SCHEMA_DIR.parents[1] / rel).is_file() or (SCHEMA_DIR / rel.split("/")[-1]).is_file()
