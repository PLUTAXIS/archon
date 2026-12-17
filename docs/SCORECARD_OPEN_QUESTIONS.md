# Risk Scorecard — Open Product Questions

> **Status:** Proposed, pending Wrik's sign-off (`archon/risk/scorecard.yaml` header: `# Workbook risk scorecard, 0-100 (proposed, pending Wrik).`).
> This document summarizes the current scorecard model and known measurement shortcuts so product decisions can be made before changing any weights, thresholds, or signal logic.

---

## 1. Current Axis Weights & Signals

Each axis is scored from **0 to 100** by summing `count × points` across its signals (capped at 100). The overall workbook score (0–100) is the weighted average of the four axes.

| Axis | Weight | What it measures (labels from `scorecard.yaml`) |
| :--- | :---: | :--- |
| **Structural fragility** (`structural_fragility`) | **30%** | • `override_bug` (25 pts): *"hardcoded values typed over a copied formula"*<br>• `cycle` (20 pts): *"circular references"*<br>• `flagged_block_score` (1 pt): *"risk points from flagged formulas (lookups, suppressed errors, typed-in numbers)"* |
| **Opaque VBA automation** (`opaque_vba`) | **30%** | • `vba_module` (5 pts): *"VBA modules"*<br>• `vba_100_lines` (2 pts): *"hundreds of VBA lines"*<br>• `vba_write` (10 pts): *"macro writes into the sheet"*<br>• `vba_dynamic_write` (15 pts): *"macro writes to cells that can't be traced"*<br>• `vba_error_suppression` (15 pts): *"'On Error Resume Next' statements that hide failures"* |
| **Lineage & external coupling** (`lineage`) | **25%** | • `external_link` (20 pts): *"links to other workbooks"*<br>• `cross_sheet_link` (3 pts): *"dependencies between sheets"*<br>• `hidden_sheet` (10 pts): *"hidden sheets"*<br>• `very_hidden_sheet` (25 pts): *"very hidden sheets (only VBA can unhide them)"* |
| **Governance & key-person exposure** (`governance`) | **15%** | • `unexplained_pct` (1 pt): *"percent of formula logic no one has documented"* |

**Decision needed:** Confirm whether the 30 / 30 / 25 / 15 axis split and individual signal point values match how ARCHON should rank workbook risk for customers.

---

## 2. Current Risk Band Thresholds

| Band | Overall Score Range |
| :--- | :--- |
| **Extreme** | `>= 75` |
| **High** | `50 – 74` (`>= 50`) |
| **Moderate** | `25 – 49` (`>= 25`) |
| **Low** | `< 25` (`>= 0`) |

**Decision needed:** Confirm whether these cutoffs produce the right severity labels on real client workbooks.

---

## 3. Approximate VBA Signal Counting (String-Matching Heuristics)

Three signals on the **Opaque VBA automation** axis are currently counted in `archon/api/main.py` using simple text searches rather than a real VBA parser. They have not been validated against real client VBA macros and can both over-count and under-count:

### `vba_write`
* **How it works today:** Counts exact case-sensitive occurrences of `"Cells("` and `"Range("` anywhere in the VBA text.
* **False positive example:** `total = Range("B2").Value` or `' Check Range("B2") before running` — both are counted as sheet writes even though the first only *reads* a cell and the second is a comment.
* **False negative example:** `[A1] = 100`, `ActiveCell.Value = 100`, or lowercase `range("A1").Value = 100` — all write to the sheet, but none match `"Cells("` or `"Range("`.

### `vba_dynamic_write`
* **How it works today:** Counts any line containing `"Cells("` or `"Range("` **and** any of the six literal substrings `"i,"`, `"i)"`, `"j,"`, `"j)"`, `" i "`, or `" j "`.
* **False positive example:** `val = Cells(i, 1).Value` (reads a cell inside a loop without writing) or `' Loop over Cells(i, 1)` (a comment) — both count as dynamic writes.
* **False negative example:** `Cells(rowIdx, colIdx).Value = 0` or `Range("A" & r).Value = 0` — genuine dynamic writes using loop variables other than `i` or `j` are missed completely.

### `vba_error_suppression`
* **How it works today:** Lowercases the VBA text and counts occurrences of the exact substring `"on error resume next"`.
* **False positive example:** `' Do not use On Error Resume Next in production` — a comment warning against error suppression is counted as error suppression.
* **False negative example:** `On  Error   Resume Next` (extra spaces between keywords, which is valid VBA syntax) — missed because it doesn't match single-spaced `"on error resume next"`.

---

## 4. Where Real VBA Scanning Should Live

`archon/risk/scan.py` currently exists as an **empty file (0 lines)**, while the heuristic counting above lives inline inside the HTTP route handler (`archon/api/main.py`).

If we decide to replace these text-matching heuristics with proper VBA AST/token-aware scanning (or even just tighten and unit-test the rules), that scanner logic should live in `archon/risk/scan.py` rather than `archon/api/main.py`, keeping the API endpoint thin and making the risk scanner independently testable.
