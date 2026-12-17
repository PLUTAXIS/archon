# Product & Architecture Decision: Access (`.accdb`) API Path & `watcher.py` Exposure

> **Status:** Decision doc for Wrik — no wiring code has been added for either path yet.
> This document summarizes what exists today in `archon/ingest/ingestion_core.py` and `archon/ingest/watcher.py`, what it would take to expose each path, and the product questions that need answers before writing production wiring.

---

## 1. Current State (Verified on `main`)

### Access (`.accdb`) Extraction — `archon/ingest/ingestion_core.py`
* **Entrypoint:** `extract_access_db(file_path, run_id)`
* **What it does today:**
  * On **Linux / Docker**, shells out to `mdb-tables -1 <file_path>` (requires `mdbtools` installed on the host/container) and writes a JSON list of table names (`{"table_name": ..., "status": "Schema Extracted via mdbtools"}`). It does **not** extract column lists, queries, forms, or VBA modules on Linux.
  * On **Windows**, connects via `pyodbc` using the Microsoft Access ODBC driver (requires the Microsoft Access Database Engine Redistributable installed separately), enumerates tables, runs `SELECT * FROM [table]` to capture column names, and writes `extracted_access_data_{run_id}_{base_name}.json`.
* **Current API gap:** `POST /audit` in `archon/api/main.py` only accepts `.xlsx` and `.xlsm` and delegates to `archon.ingest.xlsx.extract()`. `extract_access_db` is not called from the API.

### Folder-Drop Watcher — `archon/ingest/watcher.py`
* **Entrypoint:** Standalone `if __name__ == "__main__":` script using `watchdog` (not imported or started by `archon/api/main.py`, Docker, or any CLI entrypoint).
* **Directory layout it expects/creates (relative to the current working directory):**
  * `Dropzone/` — watched folder (non-recursive) where `.xlsx`, `.xlsm`, and `.accdb` files are dropped.
  * `Dropzone/.processing/` — staging folder where `claim_file()` atomically moves (`os.replace`) a file as `{run_id}_{filename}` so startup reconciliation and live `watchdog` events cannot double-process it.
  * `For_Mainak/` and `For_Senpai/` — downstream hand-off folders where generated JSON/TXT deliverables are copied (`For_Mainak`) and moved (`For_Senpai`).
  * `Archive_Processed/` — destination where the original client file is moved with a timestamp (`{base_name}_{YYYYMMDD_HHMMSS}{ext}`) after routing succeeds.
* **What it does on file arrival:** Waits for 3 consecutive stable `(size, mtime_ns)` reads + a read-open check (retrying up to 3 attempts on timeout), atomically claims the file, runs `ingestion_core` extractors (`analyze_workbook_structure`, `extract_formulas`, `extract_vba_macros` for Excel; `extract_access_db` for Access), writes `exceptions_ledger_{run_id}.json`, routes all output files to `For_Mainak/` and `For_Senpai/`, and archives the original file. Note that it outputs **raw JSON/TXT files on disk** — it does **not** run `run_audit()` or `score_workbook()`.

---

## 2. Option A: Accepting `.accdb` Uploads in `POST /audit`

### What it would take in code & infrastructure
1. **API validation (`archon/api/main.py`):** Allow `.accdb` (and optionally `.mdb`) alongside `.xlsx`/`.xlsm`, and branch off before calling `archon.ingest.xlsx.extract()`.
2. **In-memory / contract adapter:** `extract_access_db(file_path, run_id)` currently writes a JSON file to the current working directory instead of returning a structured Pydantic contract (like `RawExtract`). Either refactor it to return structured data or wrap it with a temp-dir cleanup step.
3. **Deployment dependency:** The Linux production environment (e.g., Render / Docker) must have `mdbtools` installed in the image (`apt-get install mdbtools`), otherwise every `.accdb` upload will fail with a `RuntimeError`.

### Key product/design question (not just a coding task)
The current `/audit` response schema and `archon-web` UI are built around **spreadsheet concepts**: `sheets`, `cells_scanned`, `formula_count`, `analysis` (formula clusters, override bugs, circular references), and `risk_scorecard` (which scores formula fragility, VBA macros, sheet links, and unexplained formula percentage).

An Access database does not have worksheets, cells, or cell formulas. Before wiring `.accdb` into `/audit`, we need to decide:
* Should `.accdb` return a **separate schema/endpoint** (e.g., `POST /audit/access` returning tables, columns, queries, and Access-specific risk signals)?
* Or should `POST /audit` return a **polymorphic response** (`artifact_type: "access"` with `tables` instead of `sheets`/`analysis`, and either `risk_scorecard: null` or a dedicated Access scorecard)?
* Is table-name-only extraction via `mdb-tables` on Linux actually enough value for a customer, or do we need `mdb-schema` / `mdb-export` / query extraction first?

---

## 3. Option B: Running `watcher.py` as a Standalone Service

### What it would take to expose it
1. **Runtime wrapper:** Package `python -m archon.ingest.watcher` as a `systemd` unit (on a Linux VM), a Windows Scheduled Task / NSSM service (for on-prem Windows machines), or a dedicated Docker container entrypoint with mounted volumes for `Dropzone/`, `Archive_Processed/`, and output directories.
2. **Configuration cleanup:** Replace the hardcoded relative folder names (`Dropzone`, `For_Mainak`, `For_Senpai`, `Archive_Processed`) with environment variables or CLI flags, and add structured logging instead of `print()`.
3. **Pipeline alignment:** Decide whether the watcher should continue emitting raw `ingestion_core` JSON dumps for manual hand-off, or whether it should invoke the same `extract()` → `run_audit()` → `score_workbook()` pipeline that `POST /audit` uses.

### Key product question to answer first
**Is there an actual customer or internal workflow today that drops files into a watched folder rather than uploading them via the web UI / HTTP API?**
* If clients are sending files via email/portal and the team uploads them to `archon-web` (or calls `POST /audit`), maintaining a 24/7 folder-watcher service adds operational surface area (disk permissions, volume mounts, process supervision, cleanup) for a workflow nobody is using yet.
* If an enterprise client requires an automated on-prem or SFTP/SharePoint-synced drop folder for batch ingestion, then `watcher.py` should be promoted to a configurable worker that runs the full audit pipeline rather than dumping raw files to `For_Mainak/` and `For_Senpai/`.

---

## 4. Recommendation (Recommendation Only — Pending Wrik's Decision)

> **Recommendation (not a final decision):** **Defer both for now; prioritize `.accdb` schema design ahead of `watcher.py` only when a real Access client workbook/database is in hand.**

**Reasoning based on what is already built vs. what is still a gap:**
1. **The Excel web pipeline (`.xlsx` + `.xlsm`) is now end-to-end complete** (ingestion, formula explain engine, live VBA extraction, risk scorecard, determinism tests, and frontend rendering). Getting customer feedback and validating `scorecard.yaml` weights on real Excel workbooks is higher leverage than opening a second file format or a second deployment surface right now.
2. **Between the two, `.accdb` via API is closer to customer value than `watcher.py`**, because it fits the existing web upload flow—*provided* we first decide the response contract and upgrade Linux `mdbtools` extraction beyond bare table names (`mdb-schema`).
3. **`watcher.py` is already hardened (PR #110) and safe to leave as a dormant module** until a concrete batch/drop-folder customer requirement appears, at which point it should be re-pointed at `run_audit()` + `score_workbook()` with configurable paths instead of `For_Mainak/`/`For_Senpai/`.
