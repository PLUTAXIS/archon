import os
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID
from zipfile import BadZipFile

import blake3
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from openpyxl.utils.cell import range_boundaries
from openpyxl.utils.exceptions import InvalidFileException
from starlette.middleware.cors import CORSMiddleware

from archon.ingest.xlsx import extract
from archon.pipeline import run_audit
from archon.risk.scorecard import score_workbook

app = FastAPI(
    title="ARCHON API",
    description="Deterministic spreadsheet extraction and audit MVP",
    version="0.2.0",
)

# Comma-separated list of allowed origins, e.g.
# "http://localhost:5173,https://archon.yourname.repl.co"
_cors_origins_env = os.environ.get("ARCHON_CORS_ORIGINS", "")
_default_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
allow_origins = (
    [origin.strip() for origin in _cors_origins_env.split(",") if origin.strip()]
    if _cors_origins_env
    else _default_origins
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_SCANNED_CELLS = 250_000
MAX_FORMULA_SAMPLES = 500


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/audit")
async def audit_workbook(file: UploadFile = File(...)):
    filename = file.filename or "workbook.xlsx"

    suffix = Path(filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm"):
        raise HTTPException(
            status_code=400,
            detail="Only .xlsx and .xlsm files are supported by this API.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File exceeds the 20 MB upload limit.",
        )

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    workbook_id = UUID(bytes=blake3.blake3(content).digest(length=16))

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        raw = extract(tmp_path)
    except (InvalidFileException, BadZipFile, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not read this Excel workbook.",
        ) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    def _bounds(dimensions: str | None) -> tuple[int, int]:
        if not dimensions:
            return 0, 0
        try:
            _, _, max_col, max_row = range_boundaries(dimensions)
            return max_row or 0, max_col or 0
        except ValueError:
            return 0, 0

    sheets = [
        {
            "name": s.name,
            "dimensions": s.dimensions,
            "max_row": max_row,
            "max_column": max_col,
        }
        for s in raw.sheets
        for max_row, max_col in [_bounds(s.dimensions)]
    ]

    rows = []
    formula_samples = []
    formula_count = 0

    for cell in raw.cells[:MAX_SCANNED_CELLS]:
        if cell.formula:
            formula_count += 1
            rows.append((cell.sheet, cell.address, cell.formula))
            if len(formula_samples) < MAX_FORMULA_SAMPLES:
                formula_samples.append({
                    "sheet": cell.sheet,
                    "cell": cell.address,
                    "formula": cell.formula,
                })
        elif cell.cached_value is not None:
            text = str(cell.cached_value)
            rows.append((cell.sheet, cell.address, "'" + text if text.startswith("=") else text))

    scan_complete = len(raw.cells) <= MAX_SCANNED_CELLS
    cells_scanned = min(len(raw.cells), MAX_SCANNED_CELLS)

    analysis = run_audit(rows, workbook_id)

    # --- Risk scorecard signal counting ---
    vba_modules = raw.vba_modules
    vba_source_all = "\n".join(m.source for m in vba_modules)
    hidden_sheets = sum(1 for s in raw.sheets if s.visibility == "hidden")
    very_hidden_sheets = sum(1 for s in raw.sheets if s.visibility == "veryHidden")
    cross_sheet_links = sum(
        1 for s, a, f in rows if f.startswith("=") and "!" in f
    )
    total_formulas = analysis["summary"]["formula_cells"]
    unverified = analysis["summary"]["unverified_clusters"]
    unexplained_pct = round(100 * unverified / total_formulas) if total_formulas else 0
    flagged_block_score = sum(
        e["risk_score"] for sec in analysis["report"]["sections"]
        if sec["kind"] == "risk" for e in sec["entries"]
    )

    signal_counts = {
        "override_bug": analysis["summary"]["override_bugs"],
        "cycle": analysis["summary"]["cycles"],
        "flagged_block_score": flagged_block_score,
        "vba_module": len(vba_modules),
        "vba_100_lines": sum(1 for m in vba_modules if m.line_count >= 100),
        # Heuristic: counts writes via Cells(/Range( assignment syntax in VBA source.
        "vba_write": vba_source_all.count("Cells(") + vba_source_all.count("Range("),
        # Heuristic: dynamic writes using loop variables inside Cells()/Range() calls.
        "vba_dynamic_write": sum(
            1 for m in vba_modules
            for line in m.source.splitlines()
            if ("Cells(" in line or "Range(" in line) and any(
                v in line for v in ("i,", "i)", "j,", "j)", " i ", " j ")
            )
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
        "status": "success",
        "audit_level": "full_pipeline",
        "filename": filename,
        "file_size_bytes": len(content),
        "sheet_count": len(sheets),
        "sheets": sheets,
        "cells_scanned": cells_scanned,
        "formula_count": formula_count,
        "formula_samples": formula_samples,
        "formula_samples_truncated": formula_count > len(formula_samples),
        "scan_complete": scan_complete,
        "analysis": analysis,
        "risk_scorecard": risk_scorecard,
        "vba_module_count": len(vba_modules),
        "vba_modules": [
            {
                "name": m.name,
                "type": m.type,
                "line_count": m.line_count,
                "sha256": m.sha256,
            }
            for m in vba_modules
        ],
        "extract_exceptions": [e.model_dump() for e in raw.exceptions],
        "limitations": [
            "Access databases (.accdb) are not analysed via /audit yet (.xlsx and .xlsm supported).",
            "Workbooks exceeding the scan limit are analysed on a partial extraction.",
        ],
    }


_STATIC_DIR = Path(__file__).resolve().parents[2] / "archon-web" / "dist"
if _STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_STATIC_DIR), html=True), name="static")
else:
    @app.get("/")
    def root():
        return {
            "status": "ok",
            "service": "archon-api",
            "version": "0.2.0",
        }
