# SwiftSync — Synthetic Assumptions, Financial Rules & Limitations

Contract rates and thresholds live in [src/config.py](src/config.py). The rules below explain the calculations and limits of the synthetic scenario.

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

- The windows above drive synthetic data generation. Reconciliation uses the explicit ERP promise. Date-only promises expire at 23:59:59 UTC. Explicit midnight keeps its original meaning.
- Compare the first delivery by event time against the promise with zero grace. A later contradictory scan is flagged for review. Workflow actions and credits do not change historical service performance.
- **Confirmed vs. Estimated:**
  - `LATE_DELIVERY` (delivered after promised time) → **confirmed** SLA liability.
  - `OVERDUE_UNDELIVERED` (still open past `promised_delivery_at` at `REPORTING_DATE`) → **estimated** SLA exposure.
- `CANCELLED` orders are excluded from SLA and stalled-shipment checks.

## 7. Billing Overcharge Tolerance & Priority Rules

- **Allowed variance tolerance:** `max(2% of contracted_rate_usd_cents, $5.00)` (500 cents).
- Invoices are evaluated strictly once in priority order to prevent double-counting:
  1. `ORPHAN_INVOICE` (unknown `order_id`): **estimated** exposure = full `amount_usd_cents`.
  2. `OVERCHARGE_CANCELLED` (order status is `CANCELLED`): **confirmed** discrepancy = full `amount_usd_cents`.
  3. Treat a repeated full charge as a duplicate only for matching order, issuer, original currency and amount at or above the contract. The first invoice by date then ID is the primary. Equal instalments below the contract remain components of split billing. This inference needs confirmation from invoice line items in production.
  4. Sum the remaining converted charges once per order. If the sum exceeds contract plus tolerance, allocate the entire excess to the newest charges first, capped at each invoice amount. Charge the issuing carrier. A known carrier mismatch is a separate review flag with no incremental exposure.
- A single separator followed by three digits is ambiguous. Reject it, invalid grouping, amounts below one converted USD cent after rounding, and conflicting currency fields. Convert each valid line individually using the fixed rates above.
- Refund requests enter the billing CSV with `record_type=REFUND_CLAIM`, `claim_id`, `order_id`, optional `customer_id`, `claim_date`, `claim_amount` and `currency`. The existing invoice columns also work with `invoice_status=REFUND_CLAIM`. Keep original payloads and currencies. Unmatched references require review. Requests are shown separately pending approval and may overlap customer SLA credits. They do not increase freight charges, recovery or total exposure.

## 8. Stalled Shipments

- Active (`status != 'DELIVERED'` and `status != 'CANCELLED'`, and no `DELIVERED` tracking event) order with:
  - Latest tracking event (ordered by `event_timestamp`, **not** arrival order) strictly more than **48 hours** before `REPORTING_DATE`, **or**
  - Zero tracking events and `shipped_at` strictly more than **48 hours** before `REPORTING_DATE`.
- **Estimated exposure:** `10%` of contracted rate (proxy for expedite/reship/churn risk).

## 9. Double-Counting Prevention

- Direct billing overcharges (`BILLING_OVERCHARGE`) and orphan invoices (`ORPHAN_INVOICE`) represent separate invoice cash flows and are always counted at full value in portfolio totals.
- When the **same order** triggers both `SLA_BREACH` and `STALLED_SHIPMENT`, both rows are retained for operational visibility, **but** only the larger exposure counts toward `dedup_confirmed_cents` / `dedup_estimated_cents` (ties prefer confirmed over estimated, then `SLA_BREACH`). The excluded row carries an explicit `dedup_note`.
- `STATUS_CONFLICT` and `ORPHAN_TRACKING` carry `$0.00` direct financial exposure (`review_required`) to avoid inventing uncontracted penalties or duplicating existing SLA/billing amounts.

## 10. Recovery and verification

- Historical exposure is confirmed plus estimated after overlap exclusions. Outstanding exposure subtracts cumulative verified receipts. Resolution alone does not prove payment.
- Potential recovery is the unpaid balance on confirmed billing and late-delivery claims, excluding resolved items. Equivalent reimbursement for late delivery is a synthetic assumption. Orphan invoices require verification. Overdue undelivered orders, pending refunds and future prevention do not count as cash.
- Receipts must be positive, cumulative, increasing and within the confirmed claim. Each action has a UTC audit timestamp. Actions cannot erase a verified receipt.
- The optimizer selects indivisible carrier/action bundles with a default six-hour budget. Effort per item is 0.5 hours for duplicates, 0.75 for cancelled billing, late credits or silent scans, and 1 for rate disputes or missing scans. Available time is rounded down to quarter hours. Modelled values assume full acceptance and, when requested, complete avoidance of the selected future stall risk. Per-hour amounts use half-up rounding to cents.

## 11. Known Limitations

- Synthetic FX rates are fixed constants rather than invoice-date historical spot rates.
- European comma-decimal parsing (`320,50`) handles unambiguous 1–2 trailing decimal digits; ambiguous values are flagged/rejected.
- Carrier dispute notices and customer updates use deterministic evidence-backed templates (no LLM calls, no paid APIs).
- `total_at_risk_cents` reflects only the synthetic snapshot dataset and **never** hardcodes the fictional `$18,000` monthly loss estimate from the problem statement.
