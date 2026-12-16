import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID
from zipfile import BadZipFile

import blake3
from fastapi import FastAPI, File, HTTPException, UploadFile
from openpyxl.utils.exceptions import InvalidFileException
from starlette.middleware.cors import CORSMiddleware

from archon.ingest.xlsx import extract
from archon.pipeline import run_audit

app = FastAPI(
    title="ARCHON API",
    description="Deterministic spreadsheet extraction and audit MVP",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_SCANNED_CELLS = 250_000
MAX_FORMULA_SAMPLES = 500


@app.get("/")
def root():
    return {
        "status": "ok",
        "service": "archon-api",
        "version": "0.2.0",
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/audit")
async def audit_workbook(file: UploadFile = File(...)):
    filename = file.filename or "workbook.xlsx"

    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="Only .xlsx files are supported by this MVP.",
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

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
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

    sheets = [
        {
            "name": s.name,
            "dimensions": s.dimensions,
            "max_row": None,
            "max_column": None,
        }
        for s in raw.sheets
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
        "limitations": [
            "VBA macros and Access files are not analysed yet (.xlsx formulas only).",
            "Workbooks exceeding the scan limit are analysed on a partial extraction.",
        ],
    }
