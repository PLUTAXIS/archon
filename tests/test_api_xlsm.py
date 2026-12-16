from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from archon.api.main import app
from archon.contracts.extract import VbaModule


def test_audit_accepts_xlsm_and_scores_vba() -> None:
    fixture = Path("tests/fixtures/golden_input.xlsx").read_bytes()
    fake_vba = [
        VbaModule(
            name="Module1",
            type="standard",
            source="Sub Run()\nOn Error Resume Next\nCells(i, 1).Value = 1\nEnd Sub",
            sha256="a" * 64,
            line_count=4,
        )
    ]

    client = TestClient(app)
    with patch("archon.ingest.xlsx.extract_vba", return_value=(fake_vba, [])):
        resp = client.post(
            "/audit",
            files={
                "file": (
                    "macro_model.xlsm",
                    fixture,
                    "application/vnd.ms-excel.sheet.macroEnabled.12",
                )
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["vba_module_count"] == 1
    assert body["vba_modules"][0]["name"] == "Module1"
    vba_axis = next(a for a in body["risk_scorecard"]["axes"] if a["id"] == "vba")
    signals = {c["signal"]: c["count"] for c in vba_axis["contributions"]}
    assert signals["vba_module"] == 1
    assert signals["vba_write"] == 1
    assert signals["vba_dynamic_write"] == 1
    assert signals["vba_error_suppression"] == 1


def test_audit_rejects_unsupported_extension() -> None:
    client = TestClient(app)
    resp = client.post(
        "/audit",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400
