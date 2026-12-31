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

## Original backend snapshot before Phase 5B (Seed 42, Reporting Date 2026-12-30T12:00:00Z)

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

## Phase 5A — Reliability and assignment compliance

- Read all three PDFs in `review/`. Reproduced rejected status spellings, malformed input failures, ignored revisions, event ID collisions, alternate filter changes being lost and the risk redirect dropping its category. Original Reset worked in isolation. The new callback resets both widget and navigation state.
- Normalized webhook statuses while retaining raw values. DELAYED counts as an active scan. Stalling uses elapsed seconds before rounding, strictly beyond 48 hours.
- Added BOM-aware CSV and recoverable JSON parsing. Quarantine preserves malformed input and reasons. When input boundaries are ambiguous, the affected fragment or file is retained for review. Inaccessible files have a path and OS error only.
- Existing IDs retain their first accepted payload. Changed payloads enter quarantine. Tracking identity is now normalized carrier plus event ID. The next initialization upgrades legacy tracking tables. Verified integrity and unchanged rows across nine tables on a copy of the local database. The original database hash stayed unchanged.
- Filtered Overview totals, verified recovery, charts, actions, ledger and investigation evidence share the selected scope. Source health and quarantine cover all feeds. Out-of-scope KPI cards show N/A.
- Confirmed the 1.40.0 Streamlit button signature lacks width. Pinned the tested 1.69.0 release. Local pip check passed. No new application dependency.
- Existing virtual environment, Python 3.13.2, full pytest suite **49 passed in 12.20s** (17 original and 32 new). Local Streamlit health and root returned HTTP 200. AppTest rendered all six pages in a fresh temporary checkout copy. Browser appearance and hosted deployment remain unverified.
- Before and after on fresh temporary databases with unchanged raw feeds, 124 orders, 561 tracking events, 121 invoices, 14 quarantined and 68 exceptions (20 billing, 13 orphan/conflict, 24 SLA, 11 stalled). Confirmed $14,185.10 plus estimated $2,994.97 gave $17,180.07 at risk after $212.63 overlap removal. The supplied feeds did not trigger any change in accepted records or monetary attribution. Second run skipped 130 ERP, 584 tracking and 132 invoice inputs with zero inserts and zero new quarantines.
- No deployment, push, commit, handover writing or Phase 5B work performed.


## Phase 5B — Financial correctness and recovery intelligence

- Reviewed the original assignment and both independent review PDFs. The initial targeted run reproduced 24 failures in 25 cases. The final full suite passed **81 tests in 26.37s**, including all 49 earlier tests and 32 Phase 5B cases.
- Invoice discrepancies follow the issuer. A known carrier mismatch gets a separate review flag. Split invoices share one contract allowance. Repeated full bills are removed before excess allocation. Original amounts, FX, supporting IDs, evidence and formulas are available in the dashboard.
- Customer refund requests are supported in the billing CSV and kept separate pending verification. See ASSUMPTIONS.md for fields, allocation rules, date handling and simulation assumptions. The supplied feed has no refund requests. Temporary tests covered matched and unmatched claims, conversion and re-ingestion.
- Date-only promises expire at the end of the UTC day. Explicit times remain unchanged. The first delivery determines lateness. Later contradictory scans flag an investigation without changing SLA history. Ambiguous monetary formats are quarantined.
- Clean temporary pipeline, before and after, used unchanged feeds with 124 orders, 561 scans, 121 invoices and 14 quarantined records. Second run inserted and quarantined zero new records. Exceptions rose from 68 to 83. The 15 additional review flags are in-transit scans after delivery and carry no direct dollar amount.
- Final breakdown in USD after overlap removal

| Category | Count | Confirmed | Estimated |
| --- | ---: | ---: | ---: |
| Billing overcharge | 20 | $12,747.70 | $0.00 |
| SLA breach | 24 | $1,437.40 | $395.34 |
| Stalled shipment | 11 | $0.00 | $755.63 |
| Orphan or conflict | 28 | $0.00 | $1,844.00 |

- Gross $17,392.70 less $212.63 overlap gives $17,180.07. Confirmed $14,185.10, estimated $2,994.97, verified $0.00. All unchanged. Potential recovery dropped from $16,029.10 to $14,185.10 by excluding four unverified invoices. Prevention remains separate.
- The old default selected $6,650.86 over 3.5 hours. The new six-hour default optimizes to $8,345.79. The old six-hour optimum of $8,487.87 included an orphan bundle. Removing that option replaced $618.00 of unverified ApexFreight invoices and $499.46 of MetroLine cancellation disputes with $975.38 in SwiftAir rate disputes.
- Partial receipts reduce outstanding claims. Fully recovered and resolved items leave the optimizer. Verified amounts cannot exceed confirmed exposure. The optimizer matched brute force for all 97 quarter-hour budgets from zero through 24 hours in each mode, with 14 recovery bundles and 18 including prevention.
- Streamlit health and root returned HTTP 200. All six pages and a temporary Activity receipt followed by Recovery Lab passed AppTest. A copy of the prior database upgraded with SQLite integrity check ok. The original database hash was unchanged. Browser rendering and deployed behaviour remain unverified.
- No edits to the handover, raw data or generator. No commit, push, deployment or Phase 5C work.

## Phase 5C — Operational workflows and customer communication

- Initial targeted reproduction found six failures in seven checks. A simulated reconciliation failure left a clean invoice inserted and the quarantine entry removed. Replay now performs ingestion, reconciliation, queue removal and audit logging in one SQLite transaction. A failed validation rolls back the attempted writes and retains the rejection audit.
- Activity and backend share allowed transitions. A resolved item must reopen before another action. Verified items accept only increased cumulative receipts up to the confirmed balance. Approval and receipt actions require operator evidence. A normalized receipt reference cannot repeat on the same exception. The operator verifies references externally.
- Action history includes UTC time, previous and new states, evidence, pre-action exception snapshot and incremental receipts. Existing history is preserved without inventing missing details. Both audit tables reject ordinary updates and deletes.
- The repair queue distinguishes repaired, rejected, duplicate and unchanged. The original validation failure code for unchanged records remains compatible with earlier clients. Original and edited payloads are retained. Batch retries skip repaired originals. Edits that would invalidate a verified balance are rejected.
- Diagnoses separate facts, possible causes and next actions. Carrier notices show invoice dates, original currencies, USD equivalents, dispute basis and outstanding balances. Customer updates avoid internal exposure, unverified escalation claims and unsupported deadlines. No outbound messaging.
- Updated Phase 5B receipt test inputs to provide evidence without changing assertions. Added 13 regression tests. Full suite **94 passed in 35.61s**. Streamlit AppTest rendered all six pages and confirmed post-rerun Activity and Repair messages. Local root and health endpoints returned HTTP 200. A copy of the existing database passed SQLite integrity checks after upgrade.
- Two temporary pipeline runs produced identical summaries. Zero new inserts or quarantines on the second run. The unchanged feeds produced 124 orders, 561 scans, 121 invoices, zero refund claims, 14 quarantines and 83 exceptions. Confirmed $14,185.10, estimated $2,994.97, total $17,180.07, potential recovery $14,185.10 and verified recovery $0.00.
- No deployment, commit, push, handover edits or Phase 5D work. Hosted behavior and browser rendering remain unverified.

## Phase 5D — Enterprise interface and workflow polish

- Updated the Streamlit theme, responsive navigation, KPI hierarchy, exposure breakdowns, filtered ledger, empty states and storage retry. The financial strip separates confirmed and estimated exposure from unpaid potential and verified receipts. Quarantine remains global.
- Priority exceptions require a known next step, dated invoice or delivery scan, linked order and carrier, confirmed impact and positive eligible balance. Exclude resolved records and show up to three by descending unpaid amount. Review opens that exception in Shipment DNA. Evidence presence does not prove claim acceptance.
- Refined Shipment DNA evidence and exports, Recovery Lab quarter-hour budgets, prevention selection and simulation assumptions, Smart Repair Studio and isolated simulator feedback, communications and Activity navigation. Escaped dynamic HTML. No backend, dependency or input data changes in this phase.
- Corrected a Recovery Lab indentation failure and two AppTest interaction errors during development. Added five router and control tests. Final virtual environment pytest run **99 passed in 42.67s**. Streamlit health returned ok. Isolated headless Edge opened all six pages at 1440 × 1000 and 390 × 844 with no page-level horizontal overflow. Checked tabs, ledger selection and return navigation, and eight nonempty downloads. Saved 13 screenshots outside the repository. Operational database SHA-256 unchanged.
- Coverage combines AppTest and local Edge. Other browsers, physical phones, assistive technologies, hosted behavior and every possible record/filter combination remain unverified. No commit, push, deployment or handover changes.

## Phase 6 — Final pre-submission audit

- Reviewed the original three-page assignment. Documented compliance, formulas, risks, reproduction, deployment and interview topics in FINAL_VERIFICATION.md. Updated README.md. No application code or dependency changes.
- Python 3.13.2. Existing environment 99 passed in 43.45s. Fresh temporary installation 99 passed in 33.28s. Both passed pip check.
- Two temporary pipeline runs matched across business records and totals. Second pass added no records or quarantines. SQLite integrity ok. 124 orders, 561 scans, 121 invoices, zero refunds, 14 quarantines, 83 exceptions. Confirmed $14,185.10 plus estimated $2,994.97 gives $17,180.07 after deduplication. Potential $14,185.10 and verified receipts $0.00.
- All 75 filter scopes reconciled. Shipment DNA AppTest resolved all 83 exceptions. Edge loaded six routes, ledger selection and return. Pattern checks found no matching secrets in the scanned candidate.
- Local checks passed. Submission remains blocked by the missing applicant-written handover, unassembled release revision (including untracked src/feed_reader.py), and unverified public links. No publication, deployment, commit or handover edit.
