# SwiftSync — Synthetic Assumptions, Financial Rules & Limitations

All synthetic rules live in [src/config.py](src/config.py) so they are transparent, deterministic, and easy to inspect during review or interviews.

## 1. Fixed Reporting Date & Seed

- **Reporting Timestamp (`REPORTING_DATE`):** `2026-12-30T12:00:00Z` (UTC).
- **Random Seed (`RANDOM_SEED`):** `42`.
- Every run of `python -m src.run_pipeline --reset-db` regenerates identical raw files, SQLite rows, exceptions, and totals.

## 2. Synthetic Exchange Rates (to USD)

All monetary amounts are converted to **integer USD cents** using `Decimal` arithmetic with `ROUND_HALF_UP`.

| Currency | Rate (1 unit → USD) |
| --- | --- |
| `USD` | `1.0000` |
| `EUR` | `1.0800` |
| `GBP` | `1.2700` |
| `INR` | `0.0120` |
| `CAD` | `0.7300` |

- Records with unsupported currency codes (e.g., `ZZZ`, `XYZ`) or mismatched embedded vs. column currencies (e.g., `€400.00` with currency `USD`) are **quarantined** with the exact error reason.

## 3. Date Parsing Convention

- Normalized output format: UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).
- Supported input formats include ISO-8601 (`Z` and timezone offsets like `+05:30`), `YYYY-MM-DD HH:MM:SS`, `YYYY/MM/DD`, `DD-MMM-YYYY`, `MMM DD, YYYY hh:mm AM/PM`, and `MM/DD/YYYY`.
- **Assumption:** Slash dates (`MM/DD/YYYY`) follow US month-first ERP convention. Unparseable or impossible dates (e.g., `2026-13-45`, `32-NotAMonth-2026`) are **quarantined**.

## 4. Carrier Normalization & Missing Carrier Codes

- Known dirty aliases (e.g., `SA`, `swift_air`, `SWIFT-AIR`, `APEX`, `ML`, `OB`) normalize to canonical names: `SwiftAir`, `ApexFreight`, `MetroLine`, `OceanBridge`.
- Missing carrier codes on otherwise readable records are preserved as `UNKNOWN_CARRIER` and tagged with `data_quality_flags = "MISSING_CARRIER_CODE"` instead of being guessed or discarded.

## 5. Database Design for Orphans

- `tracking_events` and `carrier_invoices` intentionally omit strict `FOREIGN KEY (order_id)` constraints referencing `erp_orders` so valid **orphan records** can be stored, audited, and flagged in reconciliation rather than silently rejected.

## 6. Synthetic Contractual SLA Terms

| Tier | Promised Window (from `shipped_at`) | Penalty Rate | Per-Order Cap |
| --- | --- | --- | --- |
| `Enterprise` | 48 hours | 15% of contracted rate | `$250.00` (25,000 cents) |
| `Standard` | 96 hours | 5% of contracted rate | `$75.00` (7,500 cents) |

- **Grace period:** 0 minutes — any `DELIVERED` event strictly after `promised_delivery_at` is an SLA breach.
- **Confirmed vs. Estimated:**
  - `LATE_DELIVERY` (delivered after promised time) → **confirmed** SLA liability.
  - `OVERDUE_UNDELIVERED` (still open past `promised_delivery_at` at `REPORTING_DATE`) → **estimated** SLA exposure.
- `CANCELLED` orders are excluded from SLA and stalled-shipment checks.

## 7. Billing Overcharge Tolerance & Priority Rules

- **Allowed variance tolerance:** `max(2% of contracted_rate_usd_cents, $5.00)` (500 cents).
- Invoices are evaluated strictly once in priority order to prevent double-counting:
  1. `ORPHAN_INVOICE` (unknown `order_id`): **estimated** exposure = full `amount_usd_cents`.
  2. `OVERCHARGE_CANCELLED` (order status is `CANCELLED`): **confirmed** discrepancy = full `amount_usd_cents`.
  3. `OVERCHARGE_DUPLICATE` (second+ **distinct** `invoice_id` billing the same `order_id`, ordered by `invoice_date, invoice_id`): **confirmed** discrepancy = full `amount_usd_cents`. (Note: exact re-sent same `invoice_id` rows are idempotently skipped during ingestion.)
  4. `OVERCHARGE_RATE` (primary invoice where `invoiced - contracted > tolerance`): **confirmed** discrepancy = full excess `invoiced - contracted` (not just the amount above tolerance).

## 8. Stalled Shipments

- Active (`status != 'DELIVERED'` and `status != 'CANCELLED'`, and no `DELIVERED` tracking event) order with:
  - Latest tracking event (ordered by `event_timestamp`, **not** arrival order) strictly more than **48 hours** before `REPORTING_DATE`, **or**
  - Zero tracking events and `shipped_at` strictly more than **48 hours** before `REPORTING_DATE`.
- **Estimated exposure:** `10%` of contracted rate (proxy for expedite/reship/churn risk).

## 9. Double-Counting Prevention

- Direct billing overcharges (`BILLING_OVERCHARGE`) and orphan invoices (`ORPHAN_INVOICE`) represent separate invoice cash flows and are always counted at full value in portfolio totals.
- When the **same order** triggers both `SLA_BREACH` and `STALLED_SHIPMENT`, both rows are retained for operational visibility, **but** only the larger exposure counts toward `dedup_confirmed_cents` / `dedup_estimated_cents` (ties prefer confirmed over estimated, then `SLA_BREACH`). The excluded row carries an explicit `dedup_note`.
- `STATUS_CONFLICT` and `ORPHAN_TRACKING` carry `$0.00` direct financial exposure (`review_required`) to avoid inventing uncontracted penalties or duplicating existing SLA/billing amounts.

## 10. Known Limitations

- Synthetic FX rates are fixed constants rather than invoice-date historical spot rates.
- European comma-decimal parsing (`320,50`) handles unambiguous 1–2 trailing decimal digits; ambiguous values are flagged/rejected.
- Carrier dispute notices and customer updates use deterministic evidence-backed templates (no LLM calls, no paid APIs).
- `total_at_risk_cents` reflects only the synthetic snapshot dataset and **never** hardcodes the fictional `$18,000` monthly loss estimate from the problem statement.
