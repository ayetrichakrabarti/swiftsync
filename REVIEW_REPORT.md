# SwiftSync — Independent Code Review Report

Prepared for independent review by Claude (per `CLAUDE.md` and `AGENTS.md`).  
Snapshot date: `2026-12-30T12:00:00Z` | Random seed: `42` | Python `3.13.2` | Streamlit `1.69.0` | Plotly `7.3.0` | Pytest `9.2.0`

---

## 1. Complete Project Architecture

```text
swiftsync/
├── .gitattributes
├── .gitignore
├── .streamlit/
│   └── config.toml                    # Light editorial theme & server config
├── AGENTS.md                          # Multi-assistant development rules
├── ASSUMPTIONS.md                     # Synthetic contract terms, FX rates, tolerances, limitations
├── CLAUDE.md                          # Independent review instructions
├── PROGRESS.md                        # Phase completion & verified results log
├── PROJECT_SPEC.md                    # Assignment specification
├── README.md                          # Setup, architecture, CLI & Streamlit Cloud guide
├── REVIEW_REPORT.md                   # This review handoff report
├── app.py                             # Streamlit entrypoint (zero-config DB auto-init)
├── requirements.txt                   # Minimal Python dependencies (no paid APIs)
├── data/
│   ├── raw/
│   │   ├── carrier_invoices.csv       # 9,182 bytes — deterministic synthetic invoices (132 rows)
│   │   ├── erp_orders.csv             # 21,757 bytes — deterministic synthetic ERP orders (130 rows)
│   │   └── tracking_events.json       # 123,508 bytes — shuffled tracking webhooks (584 events)
│   └── swiftsync.db                   # 491,520 bytes — gitignored local SQLite DB (excluded from ZIP)
├── src/
│   ├── __init__.py
│   ├── config.py                      # Fixed date, seed, carrier aliases, SLA/penalty/cap, FX, tolerance
│   ├── database.py                    # SQLite DDL + safe closing @contextmanager connection helper
│   ├── dates.py                       # Mixed-format UTC ISO-8601 timestamp parser
│   ├── diagnosis.py                   # Top-3 diagnoses, carrier dispute notice, customer update
│   ├── generate_data.py               # Deterministic raw synthetic feed generator
│   ├── ingestion.py                   # Safe, idempotent validation, normalization, dedup & quarantine
│   ├── money.py                       # Decimal/integer-cents parsing, FX conversion (ROUND_HALF_UP)
│   ├── reconciliation.py              # 4 exception detectors, dedup protection, rollups & top-3 actions
│   ├── recovery_lab.py                # Counterfactual Reconciliation Engine & exact 0/1 knapsack optimizer
│   ├── run_pipeline.py                # End-to-end CLI runner (--reset-db, --no-generate, --db-path)
│   ├── service.py                     # Read/query API, Shipment DNA, Evidence Packages, zero-config init
│   └── workflow.py                    # Operational actions audit log, quarantine replay, dirty-feed sim
├── tests/
│   ├── conftest.py
│   ├── test_diagnosis_and_service.py
│   ├── test_financials.py
│   ├── test_ingestion.py
│   ├── test_reconciliation.py
│   ├── test_recovery_lab.py
│   └── test_workflow.py
└── ui/
    ├── __init__.py
    ├── components.py                  # Navigation, query-param state, KPI/badge/Plotly helpers
    ├── theme.py                       # Light editorial CSS (#F5F4EF / #172B24 / #C9F36B) & SVG wordmark
    └── pages/
        ├── __init__.py
        ├── activity.py                # Operational actions, verified cash separation & audit log
        ├── communications.py          # Top-3 diagnoses, dispute notice, customer update (copy/download)
        ├── data_integrity.py          # Smart Repair Studio & isolated Dirty-Feed Simulator
        ├── investigate.py             # Shipment DNA, unclipped 3-system inspection & Evidence Passports
        ├── overview.py                # Hero exposure card, 4 clickable KPIs, charts & action queue
        └── recovery_lab.py            # Interactive counterfactual simulator & budget optimizer
```

---

## 2. Actual Implemented Features

- **Backend pipeline:** Deterministic synthetic generator, safe idempotent SQLite ingestion with SHA-256-deduped quarantine, carrier normalization (`UNKNOWN_CARRIER` flagging for missing codes), intentional omission of foreign keys on `tracking_events` and `carrier_invoices` so orphan records are preserved.
- **Reconciliation engine:** Detects `SLA_BREACH` (`LATE_DELIVERY`, `OVERDUE_UNDELIVERED`), `BILLING_OVERCHARGE` (`OVERCHARGE_RATE`, `OVERCHARGE_DUPLICATE`, `OVERCHARGE_CANCELLED`), `STALLED_SHIPMENT` (`NO_RECENT_SCAN`, `NO_TRACKING_EVENTS`), and `ORPHAN_CONFLICT` (`ORPHAN_INVOICE`, `ORPHAN_TRACKING`, `STATUS_CONFLICT`).
- **Diagnosis & communications:** Deterministic SQLite-backed top-3 plain-English diagnoses, carrier billing dispute notice (`ApexFreight`), and proactive customer update (`Northstar Retail Corp` / `ORD-1061`).
- **6-page Streamlit + Plotly frontend (`app.py`):**
  1. `Overview` — Hero exposure card, source data health, 4 clickable mandatory KPIs redirecting with active filters, exposure-by-carrier and exposure-by-category Plotly charts, ranked top-3 corrective actions (`Simulate` / `Inspect`), and active exception ledger.
  2. `Investigate` (Shipment DNA) — Filter-aware search by order ID, invoice ID, carrier, or customer; active filter scope chip with `Clear scope`; unclipped side-by-side ERP / Tracking / Invoice ledgers (plus raw JSON toggle); contracted vs. invoiced chart; chronological UTC timeline; Evidence Passports; JSON / CSV / Markdown evidence exports.
  3. `Recovery Lab` — Counterfactual Reconciliation Engine on an isolated temporary SQLite copy, stable `claim_id` ledger, double-count prevention, historical SLA preservation, separate future stalled-shipment prevention, exact 0/1 knapsack effort-budget optimizer, before-vs-after chart, and JSON / CSV / Markdown exports.
  4. `Data Integrity` (Smart Repair Studio) — Quarantine table with original payloads and exact failure reasons, conservative suggestions requiring human confirmation checkbox, sandbox-validated replay via the real ingestion engine, `quarantine_audit_log`, and isolated Dirty-Feed Simulator (renamed ERP columns w/ optional adapter, duplicates, malformed dates, missing carrier codes, out-of-order tracking events).
  5. `Communications` — Top-3 diagnoses linked to `Investigate`/`Activity`, wrapped copyable dispute notice and customer update with `.txt` downloads (no real emails sent).
  6. `Activity` — Operational workflow actions (`Approve Dispute`, `Escalate`, `Mark Resolved`, `Mark Recovery Verified`, `Reopen`), immutable `action_audit_log`, strict separation of approval vs. recovered cash, ingestion run history, and Streamlit Community Cloud persistence disclosure.

---

## 3. Mandatory Assignment Requirement Mapping

| Requirement | Status | Evidence |
| --- | --- | --- |
| Part A: ≥50/150/50 (target 100/400+/120+) records | **Complete** | `124` ERP orders, `561` tracking events, `121` invoices |
| Part A: Dirty edge cases (dups, OOO, mixed dates/currencies, orphans, missing carriers, malformed, dup invoices) | **Complete** | `src/generate_data.py`, `src/ingestion.py`, `tests/test_ingestion.py` |
| Part A: Idempotent ingestion + quarantine + preserve orphans + no silent discard | **Complete** | Verified `input == inserted + dup_skipped + quarantined`; Run 2 inserts `0` rows |
| Part B: 4 mandatory exception types | **Complete** | All 4 categories & 10 sub-types verified in `tests/test_reconciliation.py` |
| Part B: Financial exposure by carrier & category + top-3 corrective actions | **Complete** | `src/reconciliation.py`, `Overview` charts & action queue |
| Part C: Top-3 diagnoses + 1 carrier dispute notice + 1 customer update matching DB | **Complete** | `src/diagnosis.py`, `tests/test_diagnosis_and_service.py`, `Communications` page |
| Part D: `CUSTOMER_HANDOVER.md` | **Intentionally Pending (Applicant)** | Must be personally authored by the applicant |
| Dashboard: 4 KPIs, filters, side-by-side inspection | **Complete** | `ui/pages/overview.py`, `ui/pages/investigate.py` |
| Engineering: Python/SQL math, integer cents/`Decimal`, deterministic seed/date, documented assumptions, no double-counting, no hardcoded `$18,000` | **Complete** | `src/config.py`, `src/money.py`, `ASSUMPTIONS.md`, `tests/test_financials.py` |
| Public deployment without login or API keys | **Not Yet Deployed** | Code & `.streamlit/config.toml` ready; push to public GitHub & deploy on Streamlit Community Cloud |

---

## 4. Actual Dataset Counts (Fresh `--reset-db` Run)

| Source / Table | Raw Input | Clean Inserted | Dup Skipped | Quarantined | Flagged (Data Quality) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `erp_orders` | 130 | 124 | 2 | 4 | 2 |
| `tracking_events` | 584 | 561 | 18 | 5 | 13 |
| `carrier_invoices` | 132 | 121 | 6 | 5 | 4 |
| `quarantine_records` | — | 14 | — | — | — |
| `exceptions` | — | 68 | — | — | — |

Accounting invariant verified on every source: `input == inserted + dup_skipped + quarantined`.  
Second ingestion run against the same raw files: `inserted=0`, `quarantined=0`, `dup_skipped=130/584/132` (exact idempotency).

---

## 5. Financial Calculation Formulas (`src/config.py`, `src/money.py`, `src/reconciliation.py`)

All money uses `Decimal` parsing with `ROUND_HALF_UP` stored as **integer USD cents**.

- **Synthetic FX Rates to USD:** `USD=1.0000`, `EUR=1.0800`, `GBP=1.2700`, `INR=0.0120`, `CAD=0.7300`.
- **SLA Window & Penalty:**
  - `Enterprise`: `48h` window, `penalty = min(round_half_up(contracted_usd_cents * 0.15), 25000)` (`$250.00` cap).
  - `Standard`: `96h` window, `penalty = min(round_half_up(contracted_usd_cents * 0.05), 7500)` (`$75.00` cap).
  - Zero grace period (`delivered_at > promised_delivery_at` → confirmed; open past `promised_delivery_at` at `REPORTING_DATE` → estimated).
- **Billing Tolerance & Overcharges (all confirmed; evaluated once per invoice in priority order):**
  1. `ORPHAN_INVOICE` (unknown `order_id`): estimated = `amount_usd_cents`.
  2. `OVERCHARGE_CANCELLED` (`status == 'CANCELLED'`): confirmed = `amount_usd_cents`.
  3. `OVERCHARGE_DUPLICATE` (2nd+ distinct `invoice_id` for same `order_id`, ordered by `invoice_date, invoice_id`): confirmed = `amount_usd_cents`.
  4. `OVERCHARGE_RATE` (`amount_usd_cents - contracted_usd_cents > tolerance`, where `tolerance = max(round_half_up(contracted * 0.02), 500)`): confirmed = `amount_usd_cents - contracted_usd_cents`.
- **Stalled Shipment:** Active non-delivered order with `REPORTING_DATE - last_ref_timestamp > 48h` (uses latest `event_timestamp`, not arrival order; falls back to `shipped_at` when 0 events). Estimated risk = `round_half_up(contracted * 0.10)`.
- **Double-Counting Prevention:** Direct billing/orphan invoice cash flows always count in full. When one `order_id` triggers both `SLA_BREACH` and `STALLED_SHIPMENT`, both rows are preserved for visibility, while only the larger exposure contributes to `dedup_confirmed_cents` / `dedup_estimated_cents` (ties prefer confirmed, then `SLA_BREACH`).

---

## 6. Actual Calculated Financial Totals

- **Confirmed discrepancy:** `$14,185.10`
- **Estimated exposure:** `$2,994.97`
- **Deduplicated total at risk:** **`$17,180.07`** *(overlap removed: `$212.63` across `ORD-1061`, `ORD-1062`, `ORD-1063`)*
- **Confirmed SLA breaches:** `17 / 115` (`14.78%`) | **Total SLA breaches (incl. overdue undelivered):** `24 / 115` (`20.87%`)
- **Total exceptions:** `68` (`20` `BILLING_OVERCHARGE`, `13` `ORPHAN_CONFLICT`, `24` `SLA_BREACH`, `11` `STALLED_SHIPMENT`)

### By Exception Category (Deduplicated)
- `BILLING_OVERCHARGE` (20): `$12,747.70` (confirmed `$12,747.70`, est `$0.00`)
- `ORPHAN_CONFLICT` (13): `$1,844.00` (confirmed `$0.00`, est `$1,844.00`)
- `SLA_BREACH` (24): `$1,832.74` (gross `$1,437.40` confirmed + `$424.10` est; dedup removes `$28.76` on `ORD-1063`)
- `STALLED_SHIPMENT` (11): `$755.63` (gross `$939.50` est; dedup removes `$117.14` on `ORD-1061` and `$66.73` on `ORD-1062`)

### By Carrier (Deduplicated)
- `ApexFreight` (16): `$6,182.76` (confirmed `$5,367.23`, est `$815.53`)
- `SwiftAir` (22): `$5,720.16` (confirmed `$4,807.02`, est `$913.14`)
- `MetroLine` (16): `$3,261.59` (confirmed `$2,645.30`, est `$616.29`)
- `OceanBridge` (14): `$2,015.56` (confirmed `$1,365.55`, est `$650.01`)

### Top 3 Corrective Actions
1. `ApexFreight / BILLING_OVERCHARGE` (5 items): **`$4,855.27`** (confirmed)
2. `SwiftAir / BILLING_OVERCHARGE` (7 items): **`$4,365.28`** (confirmed)
3. `MetroLine / BILLING_OVERCHARGE` (5 items): **`$2,332.32`** (confirmed)

*(Note: `$17,180.07` is derived organically from synthetic data; the fictional `$18,000` scenario estimate is never hardcoded.)*

---

## 7. Recovery Lab Algorithm & Assumptions (`src/recovery_lab.py`)

- **Isolation:** Copies the operational SQLite DB to `tempfile.TemporaryDirectory()` before computing baseline and claim ledger; source DB hash is verified untouched by `test_simulation_isolates_source_db_and_preserves_historical_sla`.
- **Claim Ledger & Single Attribution:** Builds explicit claims (`CLM-<action_kind>-<stable_ref>`) directly from deduplicated `exceptions` rows. Groups into `(action_kind, carrier)` interventions. During simulation, each `claim_id` is attributed **at most once** using deterministic priority (`OVERCHARGE_DUPLICATE` → `OVERCHARGE_CANCELLED` → `OVERCHARGE_RATE` → `LATE_DELIVERY` → `OVERDUE_UNDELIVERED` → `ORPHAN_INVOICE` → `NO_RECENT_SCAN` → `NO_TRACKING_EVENTS`).
- **Historical Preservation & Separation:** Simulating `SLA_CLAIM` credits never changes historical SLA breach counts or rates. `PREVENT_STALL` interventions are tracked separately as `future_prevention_cents` and never mixed into current recoverable discrepancies.
- **Effort-Budget Optimizer (`optimize_recovery_plan`):** Exact deterministic **0/1 knapsack dynamic programming** scaled to **0.25-hour discrete units** (`budget_units = round(budget_hours * 4)`), selecting the highest-value action subset fitting within the budget.
- **Key Assumptions & Limitations:** Uses a claim-level simulation ledger (not full transactional invoice-replay accounting), assumes 100% dispute success rate, and uses documented effort heuristics (`0.50h–1.25h/item`).

---

## 8. Actual Test & Startup Verification Results

- **Pytest (`.\.venv\Scripts\python.exe -m pytest -v`):** **17 passed in 7.52s** (0 failed, 0 skipped).
  - `tests/test_diagnosis_and_service.py`: 1 passed
  - `tests/test_financials.py`: 4 passed
  - `tests/test_ingestion.py`: 4 passed
  - `tests/test_reconciliation.py`: 2 passed
  - `tests/test_recovery_lab.py`: 3 passed
  - `tests/test_workflow.py`: 3 passed
- **Pipeline CLI (`.\.venv\Scripts\python.exe -m src.run_pipeline --reset-db`):** Exit code `0`, exact metrics above.
- **Streamlit startup check (port `8519`, headless):**
  - `/_stcore/health` → `HTTP 200 body='ok'`
  - `/` → `HTTP 200 bytes=2943`
- **Previous `AppTest` verification:** All 6 pages passed with 0 exceptions; KPI redirects, Recovery Lab optimizer sync, and Dirty-Feed Simulator passed.

---

## 9. Known Bugs, Trade-offs & Limitations

- **Ephemeral SQLite on Streamlit Community Cloud:** Operational actions (`action_audit_log`) and quarantine replays reset when the container sleeps or redeploys. Production requires managed PostgreSQL.
- **Recovery Lab simulation scope:** Claim-level ledger derived from exceptions rather than replaying dispute transactions into ERP/AP tables; assumes 100% dispute acceptance.
- **Fixed FX rates & US slash-date convention:** Historical spot FX rates are not fetched; `MM/DD/YYYY` assumes US month-first ERP formatting.
- **Minor mobile viewport tightness:** At `430px` in headless Edge captures, Streamlit's outer header chrome (`Deploy`) causes slight right-edge tightness (usable, no overlapping controls).
- **Review focus suggestions for Claude:**
  1. Check `src/reconciliation.py` priority ordering when a `CANCELLED` order receives *multiple* distinct invoices (all get `OVERCHARGE_CANCELLED`, each counted once).
  2. Inspect `src/money.py` European decimal parsing edge cases (e.g., `"1,234"` vs `"1,23"`).
  3. Inspect `src/workflow.py::replay_quarantined_record` error-handling branch if `check_stats["quarantined_records"] == 0` and `stats["duplicate_skipped"] == 0` (`exact_err` variable initialization edge case).
  4. Review `ui/pages/investigate.py` HTML string interpolation for any XSS considerations if connected to untrusted production feeds (safe for local synthetic data, worth escaping with `html.escape` for real multi-tenant production data).
  5. Review `src/service.py::get_kpi_summary` when `exception_type='BILLING_OVERCHARGE'` (reports `sla_breach_count=0` matching the active filter — verify clarity).

---

## 10. Incomplete / Pending Items

- **`CUSTOMER_HANDOVER.md`:** Intentionally NOT created; must be authored personally by the applicant.
- **Public Deployment:** Push repository to public GitHub and deploy `app.py` on Streamlit Community Cloud.
- **Optional Walkthrough Video:** To be recorded personally by the applicant if desired.

---

## 11. Exact Commands to Run

```powershell
# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Rebuild deterministic database from scratch
python -m src.run_pipeline --reset-db

# Re-run ingestion to verify idempotency (inserted=0)
python -m src.run_pipeline --no-generate

# Run full automated test suite
python -m pytest -v

# Launch Streamlit dashboard locally
streamlit run app.py
```
