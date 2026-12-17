from __future__ import annotations

import json
import random
from pathlib import Path
from uuid import UUID

import blake3

from archon.api.main import MAX_SCANNED_CELLS
from archon.contracts.extract import RawExtract
from archon.ingest.xlsx import extract
from archon.pipeline import run_audit
from archon.risk.scorecard import score_workbook

FIXTURE = Path("tests/fixtures/golden_input.xlsx")
RUNS = 20


def _build_rows_and_score(raw: RawExtract, workbook_id: UUID) -> dict:
    """Mirror archon/api/main.py's exact row-building, audit, and scorecard logic."""
    rows: list[tuple[str, str, str]] = []
    for cell in raw.cells[:MAX_SCANNED_CELLS]:
        if cell.formula:
            rows.append((cell.sheet, cell.address, cell.formula))
        elif cell.cached_value is not None:
            text = str(cell.cached_value)
            rows.append((cell.sheet, cell.address, "'" + text if text.startswith("=") else text))

    analysis = run_audit(rows, workbook_id)

    vba_modules = raw.vba_modules
    vba_source_all = "\n".join(m.source for m in vba_modules)
    hidden_sheets = sum(1 for s in raw.sheets if s.visibility == "hidden")
    very_hidden_sheets = sum(1 for s in raw.sheets if s.visibility == "veryHidden")
    cross_sheet_links = sum(1 for _s, _a, f in rows if f.startswith("=") and "!" in f)
    total_formulas = analysis["summary"]["formula_cells"]
    unverified = analysis["summary"]["unverified_clusters"]
    unexplained_pct = round(100 * unverified / total_formulas) if total_formulas else 0
    flagged_block_score = sum(
        e["risk_score"]
        for sec in analysis["report"]["sections"]
        if sec["kind"] == "risk"
        for e in sec["entries"]
    )

    signal_counts = {
        "override_bug": analysis["summary"]["override_bugs"],
        "cycle": analysis["summary"]["cycles"],
        "flagged_block_score": flagged_block_score,
        "vba_module": len(vba_modules),
        "vba_100_lines": sum(1 for m in vba_modules if m.line_count >= 100),
        "vba_write": vba_source_all.count("Cells(") + vba_source_all.count("Range("),
        "vba_dynamic_write": sum(
            1
            for m in vba_modules
            for line in m.source.splitlines()
            if ("Cells(" in line or "Range(" in line)
            and any(v in line for v in ("i,", "i)", "j,", "j)", " i ", " j "))
        ),
        "vba_error_suppression": vba_source_all.lower().count("on error resume next"),
        "external_link": len(raw.external_links),
        "cross_sheet_link": cross_sheet_links,
        "hidden_sheet": hidden_sheets,
        "very_hidden_sheet": very_hidden_sheets,
        "unexplained_pct": unexplained_pct,
    }

    risk_scorecard = score_workbook(signal_counts)
    return {
        "analysis": analysis,
        "risk_scorecard": risk_scorecard,
    }


def test_full_pipeline_byte_identical_across_20_runs() -> None:
    content = FIXTURE.read_bytes()
    workbook_id = UUID(bytes=blake3.blake3(content).digest(length=16))

    outputs: list[bytes] = []
    for _ in range(RUNS):
        raw = extract(FIXTURE)
        payload = {
            "extract": raw.model_dump(mode="json"),
            **_build_rows_and_score(raw, workbook_id),
        }
        outputs.append(json.dumps(payload, separators=(",", ":")).encode("utf-8"))

    baseline = outputs[0]
    for idx, out in enumerate(outputs[1:], start=2):
        assert out == baseline, f"Run {idx} differed from run 1"


def test_full_pipeline_order_independent_on_shuffled_cells_and_sheets() -> None:
    content = FIXTURE.read_bytes()
    workbook_id = UUID(bytes=blake3.blake3(content).digest(length=16))

    raw = extract(FIXTURE)
    baseline = json.dumps(_build_rows_and_score(raw, workbook_id), separators=(",", ":")).encode("utf-8")

    rng = random.Random(42)
    for trial in range(5):
        shuffled_cells = list(raw.cells)
        shuffled_sheets = list(raw.sheets)
        rng.shuffle(shuffled_cells)
        rng.shuffle(shuffled_sheets)
        shuffled_raw = raw.model_copy(update={"cells": shuffled_cells, "sheets": shuffled_sheets})

        out = json.dumps(_build_rows_and_score(shuffled_raw, workbook_id), separators=(",", ":")).encode("utf-8")
        assert out == baseline, f"Shuffled trial {trial + 1} differed from baseline"
