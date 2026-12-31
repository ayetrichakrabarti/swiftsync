# SwiftSync

SwiftSync reconciles synthetic SwiftShip ERP orders, carrier scans and invoices. It explains which records disagree, estimates the exposure and keeps verified receipts separate from proposed actions. It uses Python, SQLite and Streamlit. No API key or LLM is required.

## Run locally

Use Python 3.13 (tested with 3.13.2). From the repository root, create a fresh environment. On Windows PowerShell, run

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m streamlit run app.py
```

On macOS or Linux, the equivalent commands are

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m streamlit run app.py
```

Open the local URL printed by Streamlit. On first launch, the app initializes `data/swiftsync.db` from `data/raw/`. Use a writable checkout. The app can regenerate the synthetic feeds if an input is missing during initialization. Keep all three files together. Editing the raw files alone does not refresh a populated database.

## Verify without changing operational records

With the virtual environment active, run

```sh
python -m pytest -q -p no:cacheprovider
python -m src.run_pipeline --no-generate --db-path ../audit.sqlite
python -m src.run_pipeline --no-generate --db-path ../audit.sqlite
```

Choose a new disposable database path outside the repository for a clean comparison, replacing `../audit.sqlite` in both commands. The second pass should add no business records or quarantines. Ingestion history grows on each run. Omitting `--no-generate` rewrites the synthetic feeds. The optional `--reset-db` flag deletes the selected database.

## How it works

1. `src/feed_reader.py` and `src/ingestion.py` parse the three inputs, normalize dates, currencies and carrier aliases, retain source evidence and quarantine bad records with reasons.
2. `src/database.py` defines SQLite tables and the financial ledger. `src/reconciliation.py` matches orders, scans and bills, flags SLA breaches, billing overcharges, stalled shipments and orphan or conflicting records, and removes overlapping operational exposure.
3. `src/service.py` supplies filtered totals and shipment evidence. `src/diagnosis.py` builds three evidence-based explanations and two downloadable email drafts. No messages are sent.
4. `src/recovery_lab.py` models eligible actions within an effort budget. `src/workflow.py` validates state changes, records receipts and audits quarantine repairs.
5. `app.py` routes six pages under `ui/pages/`. Overview filters and ledger selections lead to Shipment DNA Inspector. Recovery Lab models scenarios. Data Integrity houses Smart Repair Studio and the isolated Dirty-Feed Simulator. Communications provides drafts. Activity records decisions and evidence.

## Interpretation and limits

- The seed uses a fixed reporting instant of 2026-12-30 12:00 UTC. The totals are a snapshot, not monthly savings. FX rates, tolerances, credits and effort estimates are synthetic assumptions in `src/config.py` and `src/recovery_lab.py`.
- A confirmed discrepancy meets a rule. Carrier acceptance and receipt of money are separate events. Unmatched invoices and refund requests require verification. Prevention is a separate scenario.
- Recovery bundles span all service tiers for a carrier. Quarantine counts cover all inputs. The simulator uses a temporary database. Actual repairs and workflow actions write to the shared demo database.
- There is no user authentication, payment integration or durable hosted storage guarantee. Only use synthetic data. Anyone with access to a public demo may change shared demo records.

## Release and deployment

See [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) for the compliance matrix, verified figures, formulas, deployment steps and remaining release gates. The live entry point is `app.py`. Include `src/feed_reader.py`, all application modules, configuration, requirements and the three raw feeds in a release. Exclude local databases, environments, secrets and private review documents. The assignment requires the applicant to write the customer handover independently.
