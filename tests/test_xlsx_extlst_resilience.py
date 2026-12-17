from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from fastapi import UploadFile
import openpyxl

from archon.api.main import audit_workbook
from archon.ingest.xlsx import extract

SPREADSHEETML_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
GOLDEN = Path("tests/fixtures/golden_input.xlsx")


def _inject_pattern_fill_child(src_xlsx: Path, dst_xlsx: Path, child_xml: str) -> None:
    """Copy src_xlsx to dst_xlsx while injecting child_xml into the first <patternFill>."""
    with (
        zipfile.ZipFile(src_xlsx, "r") as zin,
        zipfile.ZipFile(dst_xlsx, "w", compression=zipfile.ZIP_DEFLATED) as zout,
    ):
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename.lower() == "xl/styles.xml":
                root = ET.fromstring(data)
                pf = root.find(f".//{{{SPREADSHEETML_NS}}}patternFill")
                assert pf is not None, "Expected <patternFill> in golden fixture styles.xml"
                pf.append(ET.fromstring(child_xml))
                ET.register_namespace("", SPREADSHEETML_NS)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(info.filename, data)


class TestXlsxExtLstResilience(unittest.TestCase):
    def test_extract_and_audit_recover_from_patternfill_extlst(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "with_extlst.xlsx"
            _inject_pattern_fill_child(
                GOLDEN,
                broken,
                f'<extLst xmlns="{SPREADSHEETML_NS}"><ext uri="{{00000000-0000-0000-0000-000000000000}}"/></extLst>',
            )

            with self.assertRaisesRegex(TypeError, "extLst"):
                openpyxl.load_workbook(BytesIO(broken.read_bytes()), read_only=True, data_only=False)

            baseline = extract(GOLDEN)
            recovered = extract(broken)
            self.assertEqual(len(recovered.sheets), len(baseline.sheets))
            self.assertEqual(
                [(c.sheet, c.address, c.formula) for c in recovered.cells],
                [(c.sheet, c.address, c.formula) for c in baseline.cells],
            )

            baseline_body = asyncio.run(
                audit_workbook(UploadFile(file=BytesIO(GOLDEN.read_bytes()), filename="golden.xlsx"))
            )
            recovered_body = asyncio.run(
                audit_workbook(UploadFile(file=BytesIO(broken.read_bytes()), filename="with_extlst.xlsx"))
            )
            self.assertEqual(recovered_body["status"], "success")
            self.assertEqual(recovered_body["formula_count"], baseline_body["formula_count"])
            self.assertEqual(recovered_body["risk_scorecard"], baseline_body["risk_scorecard"])

    def test_extract_falls_back_to_minimal_stylesheet_on_other_style_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "with_unknown_fill_child.xlsx"
            _inject_pattern_fill_child(
                GOLDEN,
                broken,
                f'<unexpectedFillTag xmlns="{SPREADSHEETML_NS}"/>',
            )

            with self.assertRaisesRegex(TypeError, "unexpectedFillTag"):
                openpyxl.load_workbook(BytesIO(broken.read_bytes()), read_only=True, data_only=False)

            baseline = extract(GOLDEN)
            recovered = extract(broken)
            self.assertEqual(
                [(c.sheet, c.address, c.formula) for c in recovered.cells],
                [(c.sheet, c.address, c.formula) for c in baseline.cells],
            )
