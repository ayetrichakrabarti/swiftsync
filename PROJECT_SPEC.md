# SwiftSync — Logistics Reconciliation and Financial Recovery Engine

## Project context

AntBox Forward Deployed Engineer Intern take-home assignment.

SwiftShip Logistics is a fictional B2B logistics company estimated to lose $18,000 monthly through SLA penalties, billing disputes and manual spreadsheet work.

The objective is to connect three disconnected systems, identify discrepancies, calculate financial exposure and provide actionable insights.

## Technology stack

Python, SQLite, Pandas, Streamlit, Plotly, Pytest, GitHub and Streamlit Community Cloud.

No paid APIs or external API keys required.

## Part A — Safe ingestion (15 marks)

- Generate at least 50 ERP orders, 150 tracking events and 50 invoices.
- Target 100 orders, 400+ events and 120+ invoices.
- Include duplicate webhook IDs, out-of-order events, mixed dates and currencies, orphan records, malformed records, missing carrier codes and duplicate invoices.
- Ingestion must be idempotent.
- Unreadable records must enter a quarantine table with original payload and exact error reason.
- Preserve orphan records for investigation.
- Never silently discard records.

## Part B — Reconciliation (20 marks)

Detect four exception types:

1. SLA breach: delivered late or overdue and undelivered. Distinguish Enterprise and Standard.
2. Billing overcharge: above contracted rate beyond tolerance, or bills for cancelled or duplicate shipments.
3. Stalled shipment: still in transit without updates for more than 48 hours.
4. Orphan or conflict: tracking or billing records without valid ERP orders, or contradictory statuses.

Calculate financial exposure by exception type and carrier.

Rank the three highest-value corrective actions.

## Part C — Diagnosis and communication (15 marks)

- Generate plain-English diagnoses for the three highest-impact exceptions.
- Include exact order IDs, timestamps, invoiced and contracted amounts.
- Generate one carrier dispute notice and one customer update.
- Every figure and identifier must match the database.

## Part D — Customer handover (20 marks)

The applicant must personally write CUSTOMER_HANDOVER.md.

It must cover diagnosis, monthly savings opportunity, Day 1 functionality, Weeks 2–4 access requirements, operational runbook and 30-day KPIs.

AI assistants must not author this document.

## Mandatory live dashboard

- Total dollars at risk.
- SLA breach rate.
- Billing overcharges found.
- Quarantined records.
- Carrier, tier and exception-type filters.
- Select any exception and inspect ERP, tracking and invoice records side by side.
- Public deployment without login or API keys.

## Stretch features (30 marks maximum)

Implement only after all mandatory features work.

- Dirty feed simulation, including renamed ERP columns.
- Approve Dispute, Mark Resolved and Escalate actions with audit log.
- Edit and replay quarantined records.
- Optional customer walkthrough video recorded by the applicant.

## Engineering constraints

- All financial calculations must use Python or SQL.
- Use integer cents or Decimal for money.
- Use deterministic synthetic data and a fixed reporting date.
- Document all synthetic contract terms, exchange rates and financial assumptions.
- Avoid double-counting.
- Distinguish confirmed discrepancies from potential exposure.
- Never hardcode the $18,000 scenario estimate as a calculated result.
- Do not fabricate test results.
- Keep code beginner-friendly and modular.
- The applicant must be able to debug the pipeline live during the interview.

## Submission

Public GitHub repository and public live application link.

Deadline: 31 December 2026, 12 PM IST.