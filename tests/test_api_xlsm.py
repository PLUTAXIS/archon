from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException, UploadFile

from archon.api.main import audit_workbook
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

    upload = UploadFile(file=BytesIO(fixture), filename="macro_model.xlsm")
    with patch("archon.ingest.xlsx.extract_vba", return_value=(fake_vba, [])):
        body = asyncio.run(audit_workbook(upload))

    assert body["vba_module_count"] == 1
    assert body["vba_modules"][0]["name"] == "Module1"
    signals = {
        c["signal"]: c["count"]
        for axis in body["risk_scorecard"]["axes"]
        for c in axis["contributions"]
    }
    assert signals["vba_module"] == 1
    assert signals["vba_write"] == 1
    assert signals["vba_dynamic_write"] == 1
    assert signals["vba_error_suppression"] == 1


def test_audit_rejects_unsupported_extension() -> None:
    upload = UploadFile(file=BytesIO(b"hello"), filename="notes.txt")
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(audit_workbook(upload))
    assert exc_info.value.status_code == 400
