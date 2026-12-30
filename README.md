# SwiftSync — Financial Intelligence and Recovery for Logistics

> **Every dollar accounted for.**  
> *Find the leak. Trace the cause. Recover the value. Prevent recurrence.*

SwiftSync connects three disconnected logistics feeds—**ERP orders**, **carrier tracking webhooks**, and **carrier invoices**—to safely ingest dirty data, reconcile exceptions in integer USD cents, simulate counterfactual recovery plans, and generate evidence-backed communications.

Built for the AntBox Forward Deployed Engineer Intern take-home assignment. Zero paid APIs, zero external API keys, and zero login required for public demo viewing.

## Product Pages (`app.py` + `ui/`)

1. **Overview** — Executive financial exposure hero (confirmed vs. estimated, overlap removed, verified recovered), 4 clickable mandatory KPIs with live redirects, exposure by carrier and category (Plotly), ranked top-3 action queue, source data health, and persistent filters.
2. **Investigate (Shipment DNA)** — Search by order ID, invoice ID, carrier, or customer. Side-by-side ERP, tracking, and invoice inspection (normalized and raw JSON), contracted vs. invoiced chart, chronological UTC timeline, Evidence Passports for every exception, and downloadable JSON / CSV / Markdown evidence packages.
3. **Recovery Lab** *(Flagship)* — Counterfactual Reconciliation Engine running on an isolated temporary SQLite copy with an explicit `claim_id` simulation ledger. Select single or multiple interventions, run the deterministic exact **0/1 knapsack effort-budget optimizer** (quarter-hour units), preserve historical SLA breach rates, keep future stalled-shipment prevention separate from current recovery, and export recovery plans (JSON / CSV / Markdown).
4. **Data Integrity (Smart Repair Studio)** — View quarantined payloads with exact failure reasons, guided deterministic suggestions (human approval required for ambiguous values), live replay through the real ingestion pipeline, repair audit history, and an isolated **Dirty-Feed Simulator** (renamed ERP columns, duplicates, malformed dates, missing carrier codes, out-of-order tracking events).
5. **Communications** — Top-3 evidence-based plain-English diagnoses, carrier billing dispute notice, and proactive customer update with copy/download buttons and links back to Shipment DNA. *(No real emails are sent.)*
6. **Activity** — Operational actions (`Approve Dispute`, `Escalate`, `Mark Resolved`, `Mark Recovery Verified`, `Reopen`), immutable `action_audit_log`, strict separation of approval vs. recovered cash, ingestion run history, and Streamlit Community Cloud persistence note.

## Project Structure

```text
app.py                     # Streamlit entrypoint (zero-config DB auto-init)
.streamlit/config.toml     # Light editorial theme configuration
src/
├── config.py              # Fixed reporting date, seed, SLA/penalty rules, FX rates, tolerances
├── money.py               # Decimal & integer-cents parsing, currency normalization, USD conversion
├── dates.py               # Mixed-format timestamp parsing to UTC ISO-8601
├── database.py            # SQLite schema & safe closing @contextmanager connection helper
├── generate_data.py       # Deterministic synthetic raw CSV/JSON generator
├── ingestion.py           # Safe, idempotent validation, normalization, deduplication, quarantine
├── reconciliation.py      # 4 exception detectors, deduped exposure, top-3 corrective actions
├── diagnosis.py           # Evidence-backed diagnoses, dispute notice, customer update
├── recovery_lab.py        # Counterfactual Reconciliation Engine & 0/1 knapsack optimizer
├── workflow.py            # Operational audit log, quarantine replay, dirty-feed simulator
├── service.py             # Dashboard query layer, Shipment DNA, Evidence Package exports
└── run_pipeline.py        # End-to-end backend CLI runner
ui/
├── theme.py               # Editorial fintech palette, wordmark SVG, scoped CSS
├── components.py          # Navigation, query-param state, KPI cards, Plotly chart builders
└── pages/                 # overview.py, investigate.py, recovery_lab.py, data_integrity.py, communications.py, activity.py
data/raw/                  # Deterministic synthetic CSV/JSON source feeds
tests/                     # Automated Pytest suite (ingestion, reconciliation, financials, Recovery Lab, workflow)
ASSUMPTIONS.md             # Complete synthetic contract terms, FX rates, tolerances & limitations
```

## Quickstart (Local)

```powershell
# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Install dependencies (if not already installed)
pip install -r requirements.txt

# (Optional) Rebuild backend database from scratch
python -m src.run_pipeline --reset-db

# Launch the interactive SwiftSync app
streamlit run app.py
```

`app.py` automatically creates and populates `data/swiftsync.db` on first startup if it does not exist.

## Automated Tests

```powershell
python -m pytest -v
```

## Free Deployment (Streamlit Community Cloud)

1. Push this repository (including `app.py`, `.streamlit/config.toml`, `requirements.txt`, `src/`, `ui/`, and `data/raw/`) to a public GitHub repository. Ensure `.venv/` and `data/swiftsync.db` remain gitignored.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with GitHub.
3. Click **Create app** → select your repository, branch (`main`), and main file path `app.py`.
4. Leave secrets empty (no API keys or login required) and click **Deploy**.
5. On startup, `ensure_demo_database()` automatically builds SQLite from the deterministic synthetic feeds in `data/raw/`.

> **Note:** On Streamlit Community Cloud, local SQLite writes (operational actions / quarantine replays) persist within the running container and reset upon redeploy or sleep. Production deployments should swap SQLite for managed PostgreSQL.

## Assignment Notes

- **`CUSTOMER_HANDOVER.md`** is intentionally left for the applicant to author personally.
- All financial figures are computed in Python/SQL from deterministic synthetic data (`RANDOM_SEED = 42`, `REPORTING_DATE = 2026-12-30T12:00:00Z`).
