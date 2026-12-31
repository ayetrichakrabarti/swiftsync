# SwiftSync | Handover facts and evidence

Technical reference for the applicant. Synthetic data only. All timestamps are UTC. Dollar figures are USD. The reporting instant is **2026-12-30T12:00:00Z**. This is a clean reconstruction from the three files in `data/raw/`, with no existing operator activity imported.

## 1. Loaded records and quarantine

Input counts include duplicates and invalid entries. A flagged record may still be accepted. The invoice feed also supports customer refund claims.

| Feed | Input | Inserted | Duplicates skipped | Quarantined | Flagged |
| --- | --- | --- | --- | --- | --- |
| erp | 130 | 124 | 2 | 4 | 2 |
| tracking | 584 | 561 | 18 | 5 | 13 |
| invoices | 132 | 121 | 6 | 5 | 4 |

Final database counts are **124 orders**, **561 tracking events**, **121 invoices**, **0 refund claims** and **14 quarantined records**. A zero claim count here says nothing about real customer demand. The following reasons are verbatim from `quarantine_records.error_reason`. The rejected negative value is raw input, excluded from exposure.

| Source | Stored validation reason | Records |
| --- | --- | --- |
| ERP | Invalid monetary grouping or precision: 'NOT_A_NUMBER' | 1 |
| ERP | Missing required field: order_id | 1 |
| ERP | Unparseable timestamp format: '2026-13-45' | 1 |
| ERP | Unsupported currency: 'ZZZ' | 1 |
| INVOICE | Currency mismatch: embedded 'EUR' vs field 'USD' | 1 |
| INVOICE | Missing required field: invoice_id | 1 |
| INVOICE | Negative monetary amount not allowed: '-150.00' | 1 |
| INVOICE | Unparseable timestamp format: 'not-a-real-date' | 1 |
| INVOICE | Unsupported currency: 'XYZ' | 1 |
| TRACKING | Invalid tracking status: 'TELEPORTED' | 1 |
| TRACKING | Malformed webhook payload: expected object, got str | 1 |
| TRACKING | Missing required field: event_id | 1 |
| TRACKING | Missing required field: order_id | 1 |
| TRACKING | Unparseable timestamp format: '32-NotAMonth-2026' | 1 |

## 2. Financial measures

The first two rows below are the components of deduplicated exposure. Potential recovery is a subset of that exposure. Only evidence-backed receipts count as actual recovery.

| Measure | USD |
| --- | --- |
| Confirmed discrepancies | $14,185.10 |
| Estimated exposure | $2,994.97 |
| Gross before overlap removal | $17,392.70 |
| Overlap removed | $212.63 |
| Deduplicated total exposure | $17,180.07 |
| Outstanding exposure after receipts | $17,180.07 |
| Outstanding recoverable balance if fully accepted | $14,185.10 |
| Actual verified recovery | $0.00 |
| Unmatched invoices included in estimates | $1,844.00 |

### 83 exceptions by type and carrier

These are two views of the same ledger. Counts represent exception records. An order may appear more than once. Carrier attribution follows the invoice issuer for billing discrepancies.

| Exception Type | Count | Confirmed | Estimated | Deduplicated |
| --- | --- | --- | --- | --- |
| BILLING_OVERCHARGE | 20 | $12,747.70 | $0.00 | $12,747.70 |
| ORPHAN_CONFLICT | 28 | $0.00 | $1,844.00 | $1,844.00 |
| SLA_BREACH | 24 | $1,437.40 | $395.34 | $1,832.74 |
| STALLED_SHIPMENT | 11 | $0.00 | $755.63 | $755.63 |

| Carrier | Count | Confirmed | Estimated | Deduplicated |
| --- | --- | --- | --- | --- |
| ApexFreight | 24 | $5,367.23 | $815.53 | $6,182.76 |
| SwiftAir | 25 | $4,807.02 | $913.14 | $5,720.16 |
| MetroLine | 19 | $2,645.30 | $616.29 | $3,261.59 |
| OceanBridge | 15 | $1,365.55 | $650.01 | $2,015.56 |

Breakdown by rule — LATE_DELIVERY (17), NO_RECENT_SCAN (10), NO_TRACKING_EVENTS (1), ORPHAN_INVOICE (4), ORPHAN_TRACKING (5), OVERCHARGE_CANCELLED (5), OVERCHARGE_DUPLICATE (5), OVERCHARGE_RATE (10), OVERDUE_UNDELIVERED (7), STATUS_CONFLICT (19).

### SLA by customer tier

Denominator = non-cancelled ERP orders with a promise. The overall breach count includes delivered late plus still undelivered past the promise. Rates use each tier's own denominator. Financial overlap removal does not remove the operational breach.

| Tier | Eligible | Delivered late | Overdue undelivered | All breaches | Breach rate | Delivered-late rate |
| --- | --- | --- | --- | --- | --- | --- |
| All | 115 | 17 | 7 | 24 | 20.87% | 14.78% |
| Enterprise | 34 | 6 | 2 | 8 | 23.53% | 17.65% |
| Standard | 81 | 11 | 5 | 16 | 19.75% | 13.58% |

### Top three corrective actions by financial impact

The Overview ranks open carrier/category groups by unpaid eligible amounts plus deduplicated estimates. All three leading groups here are confirmed billing items. Each amount is subject to review and acceptance.

| Rank | Carrier | Items | Impact | Action from reconciliation |
| --- | --- | --- | --- | --- |
| 1 | ApexFreight | 5 | $4,855.27 | Audit and dispute invalid, duplicate, and over-contract invoices with ApexFreight AP team. |
| 2 | SwiftAir | 7 | $4,365.28 | Audit and dispute invalid, duplicate, and over-contract invoices with SwiftAir AP team. |
| 3 | MetroLine | 5 | $2,332.32 | Audit and dispute invalid, duplicate, and over-contract invoices with MetroLine AP team. |

## 3. Shipment evidence

Selection rule — the largest eligible amount within each of three distinct subtypes. These examples illustrate different rules and are separate from the grouped ranking. Look up each order in **Investigate → Shipment DNA Inspector**. Line amounts show original currency and USD conversion.

### ORD-1083 · OVERCHARGE_DUPLICATE · SwiftAir

EXC-BILL-DUP-INV-00076 · Enterprise · ERP status DELIVERED · created 2026-12-22T00:00:00Z

Contract **INR 158,875.00** ($1,906.50). Total invoiced **$3,813.00**. Eligible amount for this exception **$1,906.50**.

| Invoice | Timestamp | Original | USD |
| --- | --- | --- | --- |
| INV-00075 | 2026-12-24T20:00:00Z | INR 158,875.00 | $1,906.50 |
| INV-00076 | 2026-12-26T20:00:00Z | INR 158,875.00 | $1,906.50 |

Duplicate invoice INV-00076 (SwiftAir) double-billed order ORD-1083 for $1,906.50 (already billed by INV-00075). The repeated full amount from the same issuer triggered the duplicate rule. Verify both line items before filing.

### ORD-1092 · OVERCHARGE_CANCELLED · ApexFreight

EXC-BILL-CANC-INV-00089 · Enterprise · ERP status CANCELLED · created 2026-12-08T00:00:00Z

Contract **INR 140,645.00** ($1,687.74). Total invoiced **$1,687.74**. Eligible amount for this exception **$1,687.74**.

| Invoice | Timestamp | Original | USD |
| --- | --- | --- | --- |
| INV-00089 | 2026-12-10T00:00:00Z | INR 140,645.00 | $1,687.74 |

Invoice INV-00089 (ApexFreight) billed $1,687.74 for CANCELLED order ORD-1092. The ERP status establishes cancellation. There is no cancellation timestamp in this schema, so the sequence of cancellation and billing cannot be established.

### ORD-1054 · LATE_DELIVERY · SwiftAir

EXC-SLA-ORD-1054 · Enterprise · ERP status DELIVERED · created 2026-12-16T12:00:00Z

Contract **USD 2,022.42** ($2,022.42). Total invoiced **$2,022.42**. Eligible amount for this exception **$250.00**.

| Invoice | Timestamp | Original | USD |
| --- | --- | --- | --- |
| INV-00054 | 2026-12-21T03:00:00Z | USD 2,022.42 | $2,022.42 |

Enterprise order ORD-1054 (SwiftAir) delivered 32.0h late (promised 2026-12-18T19:00:00Z, delivered 2026-12-20T03:00:00Z); confirmed SLA credit $250.00. Delivery scan EVT-00270 at 2026-12-20T03:00:00Z supports the breach against 2026-12-18T19:00:00Z. The modeled credit is capped.

## 4. Recovery Lab default recommendation

Budget **6.00 hours**, modeled effort **6.00 hours**, prevention excluded. The optimizer maximizes eligible value across carrier/action bundles using quarter-hour units. The recommendation covers 9 distinct claims across 5 bundles. Hours are assumptions, not observed staff time.

| Selected action | Claims | Hours | Potential recovery |
| --- | --- | --- | --- |
| Dispute Cancelled-Order Billing — ApexFreight | 2 | 1.50 | $3,231.18 |
| Dispute Duplicate Invoices — SwiftAir | 3 | 1.50 | $2,668.36 |
| Dispute Duplicate Invoices — OceanBridge | 1 | 0.50 | $751.32 |
| Dispute Duplicate Invoices — MetroLine | 1 | 0.50 | $719.55 |
| Recover Rate Overcharges — SwiftAir | 2 | 2.00 | $975.38 |

Modeled recovery **$8,345.79**. Remaining exposure **$8,834.28** if every selected claim succeeds. Modeled value per effort hour **$1,390.97**. The plan overlaps the earlier ranking and must not be added to it. Simulation leaves records, verified receipts and historical SLA rates unchanged.

## 5. Dataset coverage

Accepted records only. Promise dates are commitments and can extend beyond the reporting instant.

| Field | Earliest UTC | Latest UTC | After reporting instant |
| --- | --- | --- | --- |
| order_created_at | 2026-12-08T00:00:00Z | 2026-12-27T17:00:00Z | 0 |
| shipped_at | 2026-12-08T10:00:00Z | 2026-12-27T23:00:00Z | 0 |
| promised_delivery_at | 2026-12-10T00:00:00Z | 2026-12-31T23:00:00Z | 8 |
| event_timestamp | 2026-12-08T03:00:00Z | 2026-12-29T20:00:00Z | 0 |
| invoice_date | 2026-12-10T00:00:00Z | 2026-12-29T15:00:00Z | 0 |

**Monthly extrapolation is not justified.** The synthetic sample covers only part of December, includes future promises and has no representative volume history, seasonality, settlement history or measured recovery probabilities. The snapshot cannot establish monthly losses, savings or a 30-day improvement.

## 6. Carrier feed outage — proposed manual procedure

The application reads batches and has no live outage detector. Latest stored event time measures scan activity, not transport uptime. No outage is established by the following baseline.

| Normalized carrier | Accepted scans | Latest scan UTC |
| --- | --- | --- |
| ApexFreight | 157 | 2026-12-29T06:00:00Z |
| MetroLine | 141 | 2026-12-29T17:00:00Z |
| OceanBridge | 98 | 2026-12-29T20:00:00Z |
| SwiftAir | 152 | 2026-12-29T16:00:00Z |
| UNKNOWN_CARRIER | 13 | 2026-12-25T13:00:00Z |

1. **Confirm the gap externally.** Ask the carrier or integration owner for the expected delivery schedule, last acknowledged batch, time zone, IDs and record counts. Record the affected carrier and UTC interval in an incident log. SwiftSync has no schedule monitor.
2. **Check the batch.** Open **Activity → Ingestion Run History** and inspect TRACKING input, inserted, duplicate, flagged and quarantine counts. In **Data Integrity → Repair queue**, filter TRACKING for parsing or schema errors. Demo batch timestamps can reflect the fixed reporting clock. Check actual receipt times in external logs.
3. **Identify affected orders.** In Overview filter by carrier, then separately inspect stalled shipments and SLA breaches. Open Shipment DNA and compare latest scans, dispatch and promise against the ERP and carrier portal. Check orders without scans and unknown carrier codes separately. More than 48 hours of silence is an order rule, not proof of an outage.
4. **Contain and escalate.** Preserve the received file and incident evidence. Flag stale information to operations, avoid asserting delivery or financial liability without confirmation, and use Activity → Escalate with an evidence note for affected exceptions where permitted. Contact carrier support and IT for a resend covering the gap with original IDs and timestamps. No automatic escalation is sent.
5. **Stage the resend.** IT should take a consistent backup, stop competing writes and use a disposable database copy. Save the returned JSON array as `resend.json`. From the project root in the virtual environment, with an existing copy named `staging.db`, run the following Python calls. The sample clock only supports this historical demonstration. Live use requires an approved reporting clock and current policies.

```python
from pathlib import Path
from src.ingestion import ingest_tracking_events
from src.reconciliation import run_reconciliation

db = Path("staging.db")
assert db.is_file()
assert Path("resend.json").is_file()
print(ingest_tracking_events("resend.json", db))
print(run_reconciliation(db)["exception_count"])
```

6. **Validate before release.** Match counts and event IDs to the carrier manifest. Review collisions and quarantines. Check affected timelines, changed SLA and stall flags, exposure and existing receipts. Repeat the same resend in staging and confirm zero new inserts. If anything disagrees, retain the previous database and escalate for investigation.
7. **Restore through IT change control.** Only after review, have IT apply the approved batch to the intended environment, reconcile again, verify the next scheduled delivery and record actual gap, restoration time and residual exceptions. No automatic failover, promotion or incident closure exists.

**Demonstrated backfill** — on a disposable copy, one stored scan (EVT-00270) was removed, reconciliation reran, then its preserved payload was reingested. One insert restored the original summary. Replay skipped one duplicate with zero new inserts. This tests batch behavior only.

## 7. Quarantine handling — implemented workflow

1. Open **Data Integrity → Repair queue**. Filter ERP, TRACKING or INVOICE. Select the quarantine ID and record its source, original ID, reason and raw payload.
2. Compare with the authoritative export, invoice or carrier event. Treat suggestions as candidates. If evidence is unavailable, leave the item queued and request the missing source record. For unreadable files or schema-wide failures, obtain a corrected batch from IT.
3. In **Edit JSON before replaying**, enter one corrected JSON object. Keep CSV values scalar. Preserve real identifiers, original currency and timestamps. Never manufacture a new ID to bypass a duplicate.
4. Check **I verified this correction against source documents** after editing. Select **Validate & Replay through Ingestion**. Fix JSON syntax locally if parsing fails before submission.
5. **Repaired** means one record was inserted, the original left the queue and reconciliation reran. **Rejected** means review the validation or receipt conflict and correct it. **Unchanged** means no edit was detected. **Duplicate** means nothing new was inserted. An existing queued duplicate remains for investigation. An already repaired record stays out of the queue.
6. Check **Repair history** for the attempt, status and detail. Submitted replay attempts retain original and edited payloads in the audit database. Verify the queue count, Shipment DNA and new exception totals. Record any real payment separately in Activity with evidence and the cumulative verified USD amount. A repair or dispute approval is not a receipt.

## 8. Demonstrated scope and dependencies

| Available in this build | Requires external access or production engineering |
|---|---|
| Batch CSV/JSON ingestion, deduplication, flags and quarantine | SwiftShip ERP exports, authoritative order and cancellation history, actual contract terms and refund feeds |
| Historical scan matching and manual batch replay | Carrier APIs or webhooks, authentication, acknowledgements, resend arrangements, health alerts and support contacts |
| Filtered ledger, side-by-side evidence, rule-based diagnoses and draft exports | Approved recipients, customer policy, email delivery, ticketing and response tracking |
| Recovery simulation and operator-entered evidence | Real acceptance decisions, bank or credit-memo reconciliation, finance approval and measured effort |
| Local SQLite audit logs and isolated dirty-feed simulation | IT-managed access control, identity, durable backups, privacy review, monitoring, concurrency testing and disaster recovery |

## 9. Baselines for a 30-day measurement period

No 30-day outcomes are observed. The following are candidate measurements. Establish a real Day 0, use the same eligible cohort or clearly label new volume, and archive daily extracts externally. The current exception table is recomputed and is not a daily snapshot archive.

| Measure | Synthetic baseline | How to compare at Day 30 |
| --- | --- | --- |
| Quarantine inflow | 14 / 846 input rows (1.65%) | New quarantines / first-pass feed rows. Exclude replay runs. |
| Repair backlog | 14 queued, 0 repairs | Track remaining queue, new arrivals, successful repairs and age using real receipt times. |
| SLA | 24/115 (20.87%) | Repeat by tier and separate late deliveries from still-open overdue orders. |
| Stalled orders | 11 | Count orders over 48 hours without updates. Separate verified feed gaps. |
| Billing discrepancies | 20 items, $12,747.70 | Compare count and confirmed amount for comparable invoice volume. |
| Eligible balance | $14,185.10 | Track unpaid eligible cents separately from items closed without payment. |
| Verified receipts | $0.00, 0 workflow actions | Sum incremental receipts against the opening cohort. Divide by its opening eligible amount for recovery rate. |
| Outstanding risk | $17,180.07 | Reconcile new risks, corrections and receipts separately. A lower balance alone does not prove savings. |

Feed uptime, response time, staff time saved, customer satisfaction and dispute acceptance rates have no credible baseline here. They need additional logs or external records.

## 10. Calculation assumptions and verification

- Currency parsing and FX conversion use Decimal and integer cents with half-up rounding. Synthetic USD rates per unit are USD 1.0000, EUR 1.0800, GBP 1.2700, INR 0.0120, CAD 0.7300. Repeated full charges and cancelled bills count in full. Other invoices share one order allowance. If their combined excess exceeds the greater of 2% of contract or $5.00, count the full excess.
- Late delivery credits are 15% of contract capped at $250.00 for Enterprise and 5% capped at $75.00 for Standard. Overdue undelivered credits are estimates. Stall exposure is 10% of contract. Where SLA and stall risks overlap, only the larger exposure survives, with confirmed amounts preferred on ties. Unmatched invoice face values are estimates. Unsupported conflicts have zero assigned financial impact.
- Outstanding exposure = deduplicated confirmed plus estimated exposure less verified receipts. Potential recovery sums unpaid eligible confirmed billing and delivered-late items, excluding resolved cases. A confirmed rule violation does not establish contractual entitlement. External documentation is required.
- Clean `src.run_pipeline.run_pipeline` with `generate=False` in a new temporary SQLite database. Figures come from the pipeline summary, ERP and invoice rows, financial ledger, quarantine tables, tier summaries and Recovery Lab simulation. The three source feeds and operational database were left intact.
- **Automated suite — 99 passed in 40.02 seconds**, using the existing virtual environment and `python -m pytest -q -p no:cacheprovider --tb=short`. No hosted service or real carrier connection was tested.
