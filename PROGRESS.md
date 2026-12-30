# SwiftSync Development Progress

## Completed

- Development environment setup (Python 3.13.2, `.venv`, Git).
- Assignment requirements (`PROJECT_SPEC.md`) and AI instructions (`AGENTS.md`, `CLAUDE.md`) in place.
- Synthetic assumptions, FX rates, tolerances, SLA terms, and limitations documented in `ASSUMPTIONS.md`.
- Deterministic synthetic dataset generator (`src/generate_data.py`) anchored to `REPORTING_DATE = 2026-12-30T12:00:00Z` and `RANDOM_SEED = 42`.
- SQLite schema (`src/database.py`) with safe `@contextmanager` connection closing (preventing Windows file-lock leaks), intentional omission of FK constraints on tracking/invoices to preserve orphans, plus `exception_workflow`, `action_audit_log`, and `quarantine_audit_log`.
- Safe, idempotent ingestion engine (`src/ingestion.py`) with mixed date parsing (`src/dates.py`), `Decimal`/integer-cents money parsing (`src/money.py`), carrier normalization, missing-carrier flagging, deduplication, and SHA-256-deduped `quarantine_records`.
- Reconciliation engine (`src/reconciliation.py`) detecting all 4 mandatory exception categories (`SLA_BREACH`, `BILLING_OVERCHARGE`, `STALLED_SHIPMENT`, `ORPHAN_CONFLICT`), preventing double-counting, and ranking top-3 corrective actions.
- Evidence-backed diagnosis and communications module (`src/diagnosis.py`) generating top-3 plain-English diagnoses, one carrier dispute notice, and one customer update.
- **Recovery Lab — Counterfactual Reconciliation Engine (`src/recovery_lab.py`):** isolated temporary SQLite copy, explicit `claim_id` simulation ledger, double-count prevention across overlapping selections, historical SLA preservation, separate future stalled-shipment prevention, exact deterministic 0/1 knapsack effort-budget optimizer (0.25h units), and JSON / CSV / Markdown recovery plan exports.
- **Workflow & Smart Repair Studio backend (`src/workflow.py`):** operational actions (`Approve Dispute`, `Escalate`, `Mark Resolved`, `Mark Recovery Verified`, `Reopen`) with immutable audit trail strictly separating approval from verified cash recovered; guided quarantine correction hints (requiring human approval for ambiguous values) + sandbox-validated live replay via the real ingestion engine; isolated Dirty-Feed Simulator (renamed ERP columns w/ optional adapter, duplicates, malformed dates, missing carrier codes, out-of-order tracking events).
- **Dashboard Query Layer (`src/service.py`):** `ensure_demo_database()` zero-config startup, KPI filters, `search_shipments`, `get_order_dna`, `get_data_health_summary`, and JSON / CSV / Markdown Evidence Package exports.
- **Light Editorial Fintech Frontend (`app.py`, `.streamlit/config.toml`, `ui/`):** 6-page persistent workspace (`Overview`, `Investigate`, `Recovery Lab`, `Data Integrity`, `Communications`, `Activity`) using `#F5F4EF` paper, `#172B24` forest ink, `#C9F36B` signal lime, `#49785B` secondary green, `#A34335` risk red, `#68736D` graphite, `#D9DDD5` hairline borders, original SVG SwiftSync wordmark, serif headings, tabular numerals, Plotly charts, cross-page redirects with preserved filters/IDs, and zero deprecation warnings.
- Comprehensive automated Pytest suite (`tests/` — **17 passed**).
- `requirements.txt`, updated `.gitignore` (ignoring `*.db`, `*.sqlite*`, `.venv`), and updated `README.md` with Streamlit Community Cloud deployment steps.
- Temporary `access_test.txt` removed.

## Pending

- Public deployment to Streamlit Community Cloud (push to public GitHub and deploy `app.py`).
- Applicant-authored `CUSTOMER_HANDOVER.md` (must be written personally by the applicant).
- Optional customer walkthrough video recorded by the applicant.
- Final submission verification.

## Actual Backend Results (Seed 42, Reporting Date 2026-12-30T12:00:00Z)

- **Clean table counts:** `erp_orders=124`, `tracking_events=561`, `carrier_invoices=121`, `quarantine_records=14`, `exceptions=68`.
- **Financial totals (deduplicated, integer USD cents):**
  - Confirmed discrepancy: `$14,185.10`
  - Estimated exposure: `$2,994.97`
  - Deduplicated total at risk: `$17,180.07` (overlap removed: `$212.63`)
  - Confirmed SLA breaches: `17 / 115` (`14.78%`); total SLA breaches incl. overdue undelivered: `24 / 115` (`20.87%`)
- **Top 3 corrective actions:**
  1. `ApexFreight / BILLING_OVERCHARGE` (5 items): `$4,855.27`
  2. `SwiftAir / BILLING_OVERCHARGE` (7 items): `$4,365.28`
  3. `MetroLine / BILLING_OVERCHARGE` (5 items): `$2,332.32`

## Test & Verification Results

- **Strict Design & Usability Audit (all 6 rendered pages + mobile inspected via headless Edge):**
  - Fixed KPI filter continuity: `Investigate` now honors incoming `filter_carrier`, `filter_tier`, and `filter_type` redirects (e.g. `SLA_BREACH` filters dropdown to the exact 24 matching orders) with a lime active-scope bar and **Clear scope** button.
  - Replaced clipped narrow DataFrames and mid-word-wrapping JSON in `Investigate`'s side-by-side panels with clean, unclipped editorial KV/ledger tables (`ss-ledger-panel`, `ss-mini-table`), aligned SLA/export bar (`JSON / CSV / MD`), and shortened shipment dropdown labels.
  - Replaced jarring default blue Streamlit `st.info` / pink `st.error` alerts with restrained editorial empty states (`ss-empty-state`) and risk-accented failure callouts; replaced `APPROVAL != RECOVERED` with `APPROVAL ≠ RECOVERED`.
  - Refined sidebar navigation to borderless ghost links (matching Streamlit 1.69 `stBaseButton-secondary` / `stBaseButton-primary` testids) with active forest highlight, fixed `Sla Breach` chart label to `SLA Breach`, tightened Recovery Lab optimizer vertical alignment, and hardened mobile `430px` box-sizing (`overflow-x: hidden`).
- **Pytest suite:** `.\.venv\Scripts\python.exe -m pytest -v` → **17 passed in 6.39s** (0 failed, 0 skipped).
- **Interactive UI flows (`streamlit.testing.v1.AppTest`):** All 6 pages rendered with 0 exceptions; verified KPI redirects, Action Queue → Recovery Lab preselection, Recovery Lab optimizer button sync, Dirty-Feed Simulator, Communications → Investigate redirect, and Activity page rendering.
- **Bugs caught & fixed during QA:**
  1. `get_connection()` in `src/database.py` leaked open SQLite handles on Windows (`WinError 32`); fixed with `@contextmanager` closing `conn` in `finally:`.
  2. `replay_quarantined_record()` in `src/workflow.py` returned `REPLAY_DUPLICATE_SKIPPED` for unmodified invalid payloads and risked adding junk rows on typo edits; fixed to validate via real ingestion on a temporary DB copy first and report exact error reasons.
  3. Recovery Lab's `Optimize plan`, `All`, and `Clear` buttons reverted on rerun because checkbox widget keys retained stale session state; fixed by syncing `lab_chk_*` keys cleanly via `_apply_lab_selection()`.
  4. Replaced 43 deprecated `use_container_width=True` calls with `width="stretch"` for Streamlit 1.69+.
  5. Increased top content padding under Streamlit's header bar, aligned hero card heights/4-column sub-metric grid, tightened optimizer bar, and switched `initial_sidebar_state="auto"` for clean mobile layout.

## Known Issues & Limitations

- Local SQLite persistence on Streamlit Community Cloud is ephemeral (resets on container sleep/redeploy); production should use managed PostgreSQL.
- Recovery Lab simulates a claim-level counterfactual ledger derived from actual exceptions assuming 100% dispute success rate; effort hours (`0.50h–1.25h/item`) are documented operational heuristics.
- Fixed synthetic FX rates are used instead of historical spot rates.
- Carrier dispute notice and customer update use deterministic templates (no LLM APIs).
- Slash dates (`MM/DD/YYYY`) assume US month-first ERP convention.

## Financial Assumptions

Documented in full in `ASSUMPTIONS.md` and enforced in `src/config.py`.
