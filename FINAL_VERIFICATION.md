# SwiftSync final engineering verification

**Decision — locally verified, submission blocked.** The audit covered the working tree on 31 December 2026, including untracked source and tests. It did not validate a published revision. There was no deployment, push or commit. No confirmed application defect required a code change.

## Release gates

1. The mandatory applicant-written `CUSTOMER_HANDOVER.md` is absent. It was neither created nor edited.
2. The working tree differs from the committed revision. In particular, `src/ingestion.py` imports the untracked `src/feed_reader.py`. Shipping the updated tracked files alone would break imports. Include the complete reviewed change set, including tests/test_phase5a.py through tests/test_phase5d.py and these documents. Retest a fresh checkout of the exact candidate before publishing.
3. Public repository and live app access without sign-in have not been verified. Obtain approval before publishing or deploying. Check the assignment deadline and form availability separately.

## Mandatory requirement matrix

Source reviewed directly — original AntBox Forward Deployed Engineer assignment, pages 1–3, in the local review folder. The brief requests a public GitHub URL and a public live URL by **31 December 2026, noon IST**. The submission form requires the applicant's KIIT account. The two submitted links must open without login.

| Requirement | Verdict | Evidence |
|---|---|---|
| A · At least 50 orders, 150 tracking events, 50 invoices | Pass | 124, 561 and 121 accepted. Regenerated seed files matched the three checked-in feeds as text. |
| A · Duplicate webhooks, out-of-order arrivals, mixed formats and orphans | Pass | 18 tracking skips on first load, timestamp reversals in raw order, mixed input parsers, five orphan scans and four unmatched invoices. |
| A · Safe repeat load and reasoned quarantine | Pass | Two runs produced identical business counts, exception rows and summaries. All 14 quarantines have nonempty reasons. Malformed input tests passed. |
| B · Fixed matching and all four exception families | Pass | ERP order references, chronological scans and issuer-specific invoice evidence. Both customer tiers, late and overdue deliveries, cancellations, duplicates, excess billing, silence over 48 hours and contradictions are handled. |
| B · Dollar impact by category and carrier, three ranked fixes | Pass | Tables below reconcile to the same total. Conflicts without monetary evidence carry zero impact. |
| C · Three plain-English diagnoses with exact IDs, dates, billed and contract values | Pass | Inspected the top three generated explanations below. Facts and possible causes are distinguished. |
| C · Carrier dispute and customer update, grounded in the database | Pass | Five referenced invoices, issuer, outstanding line amounts and dispute sum checked against eligible rows. Customer order, exception and carrier matched. Deterministic templates, no LLM or outbound email. |
| D · One to two pages for the VP of Operations | **Missing** | Applicant must independently cover loss sources and monthly opportunity, Day 1 and Weeks 2–4 dependencies, feed outage and quarantine runbook, and measurable 30-day KPIs. |
| Dashboard · Risk, breach rate, overcharges, quarantine and three filters | Pass locally | 75 carrier × tier × category combinations reconciled across KPI, ledger and both breakdowns. Quarantine is explicitly global. Reset and KPI destinations covered by AppTest. |
| Dashboard · Select any exception for ERP, tracking and billing evidence | Pass locally | All 83 exception IDs resolved in Shipment DNA and rendered with the expected order and action control. Edge verified ledger selection and return. Missing sources are shown as absent. |
| Dashboard · Public, no setup or credentials | **Pending** | Local startup needs no API key. Public access was not tested. |
| Submission · Public GitHub and live URLs through the form | **Pending** | Neither publication nor form submission was part of this audit. |

Optional features include audited actions, quarantine replay and a dirty-feed simulation with renamed ERP fields. Simulation runs against a disposable copy, not the shared operational database. No LLM or walkthrough-video credit is claimed.

## Executed verification

| Check | Result |
|---|---|
| Windows, Python 3.13.2, existing virtual environment | **99 passed in 43.45s** |
| New temporary virtual environment, installation from requirements.txt | **99 passed in 33.28s** against the working tree. Initial sandbox DNS failure was resolved by retrying with network access. |
| Dependency health | Both environments passed pip check. Both resolved Streamlit 1.69.0, pandas 3.1.2, Plotly 7.3.0, python-dateutil 4.0.0 and pytest 9.2.0. |
| Clean initialization and paths | New nested temporary SQLite path, working directory outside the repository, source files resolved from module paths. SQLite integrity check returned ok. Operational database SHA-256 remained unchanged. |
| Malformed records | Suite covered BOM and broken CSV, unreadable inputs, partial and truncated JSON recovery, ambiguous amounts, reused IDs and carrier collisions. |
| Money and optimizer | Suite covered half-up rounding, ambiguity, split billing, repeated full bills, currency conversion, receipt limits and overlap. Small portfolio compared against exhaustive subsets for 36 budgets with prevention both enabled and disabled. |
| Workflow | Tests exercised transition rules, receipt evidence, cumulative limits, duplicate prevention, reopening, audit history, repair rollback and confirmation after reruns. |
| Streamlit | Local health endpoint returned ok. Headless Edge loaded Overview, Investigate, Recovery Lab, Data Integrity, Communications and Activity without rendered exceptions. Ledger selection opened ORD-1083 and EXC-BILL-DUP-INV-00076. |
| Secrets and privacy | Pattern and filename scan of 50 tracked or nonignored candidate files before documentation edits found no matching credentials, private keys, email addresses or local user paths. A narrower key/email search found no matches in either existing commit. Review PDFs and local database are ignored. No external secret scanner or credential validation was performed. |

The audit harness initially held a SQLite connection during Windows cleanup, queried a nonexistent reason field and assumed every webhook was an object. Corrected probes closed the connection, read `error_reason` and handled malformed entries. These were audit-script errors. The final checks above completed successfully.

## Reconciled snapshot

Synthetic seed 42, reporting instant 2026-12-30 12:00 UTC. All amounts below are USD. Flags can overlap accepted records.

| Feed | Input | Inserted | Duplicate skips | Quarantined | Flagged | Second-run skips |
|---|---:|---:|---:|---:|---:|---:|
| ERP | 130 | 124 | 2 | 4 | 2 | 130 |
| Tracking | 584 | 561 | 18 | 5 | 13 | 584 |
| Invoices | 132 | 121 | 6 | 5 | 4 | 132 |

Second pass added zero records and zero quarantines in every feed. Previously quarantined payloads count as skips on replay. Both passes ended with 14 quarantines, 83 exceptions and zero customer refund claims. Ingestion run history is intentionally additive.

| Category | Count | Confirmed | Estimated | Deduplicated |
|---|---:|---:|---:|---:|
| Billing overcharge | 20 | $12,747.70 | $0.00 | $12,747.70 |
| Orphan or conflict | 28 | $0.00 | $1,844.00 | $1,844.00 |
| SLA breach | 24 | $1,437.40 | $395.34 | $1,832.74 |
| Stalled shipment | 11 | $0.00 | $755.63 | $755.63 |
| **Total** | **83** | **$14,185.10** | **$2,994.97** | **$17,180.07** |

Billing includes 10 rate variances, five duplicate bills and five cancelled-order charges. Orphans and conflicts comprise 19 status conflicts, five unmatched scans and four unmatched invoices. SLA includes 17 late deliveries and seven overdue undelivered orders. Ten stalls had stale scans and one had no tracking.

| Carrier | Count | Confirmed | Estimated | Total |
|---|---:|---:|---:|---:|
| ApexFreight | 24 | $5,367.23 | $815.53 | $6,182.76 |
| SwiftAir | 25 | $4,807.02 | $913.14 | $5,720.16 |
| MetroLine | 19 | $2,645.30 | $616.29 | $3,261.59 |
| OceanBridge | 15 | $1,365.55 | $650.01 | $2,015.56 |

**Gross $17,392.70 − overlap $212.63 = $17,180.07 outstanding before any receipts.** Potential recovery is $14,185.10 assuming all eligible claims succeed. Verified recovery is $0.00. The $1,844.00 of unmatched invoices is already included in estimated exposure. These figures are neither monthly savings nor proof of payment.

The three highest-value grouped actions are invoice reviews for ApexFreight (5, $4,855.27), SwiftAir (7, $4,365.28) and MetroLine (5, $2,332.32). Check cancellation dates, duplicate evidence and rate differences before disputing. Ranking uses unresolved eligible balance plus deduplicated estimates per carrier and category. The separate priority list requires dated evidence and ranks individual unpaid confirmed claims.

| Diagnosis | Invoice time UTC | Invoice in USD | Contract | Evidence |
|---|---|---:|---:|---|
| ORD-1083 · SwiftAir · INV-00076 | 2026-12-26 20:00 | $1,906.50 | $1,906.50 | Second full charge matching INV-00075 |
| ORD-1092 · ApexFreight · INV-00089 | 2026-12-10 00:00 | $1,687.74 | $1,687.74 | ERP cancellation |
| ORD-1088 · ApexFreight · INV-00085 | 2026-12-17 01:00 | $1,543.44 | $1,543.44 | ERP cancellation |

The invoice column shows each disputed line, not the entire order's invoice sum. A repeated or cancelled charge can be invalid even when its price equals the contract.

## Calculation rules

Use integer cents. Let R round a Decimal to the nearest integer, ties away from zero (ROUND_HALF_UP). C is the contracted amount in USD cents.

- **Currency** — original cents = R(parsed amount × 100). USD cents = R(original cents × fixed FX). Rates per unit are USD 1, EUR 1.08, GBP 1.27, INR 0.012 and CAD 0.73. Ambiguous inputs are quarantined.
- **SLA** — date-only promises end at 23:59:59 UTC. Enterprise credit = min(R(0.15 × C), 25000). Standard credit = min(R(0.05 × C), 7500). Late delivery is confirmed. Overdue without delivery is estimated. Eligible denominator excludes cancelled orders and missing promises. Delivered late = 17/115 = 14.78%. Including overdue = 24/115 = 20.87%. Receipts do not change historical delivery facts.
- **Billing** — a cancelled-order invoice counts in full. Otherwise a repeated same-carrier, same-original-currency and same-original-amount charge at least as large as C in USD is counted in full as a duplicate. Exclude duplicates before summing other lines B. Tolerance T = max(500, R(0.02 × C)). If B − C > T, count the entire excess B − C, otherwise zero. Allocate excess to the latest lines first, capped at each line's amount. Partial bills share one contract allowance.
- **Stalls** — for eligible active shipments, more than 48 hours since the latest scan or dispatch if no scan gives R(0.10 × C) estimated exposure. Unmatched invoices use their USD face value as estimates. Unsupported conflicts and orphan scans add zero. Refund requests are separate pending evidence.
- **Overlap** — keep the greater of SLA and stall exposure per order. Break ties by confirmed status then SLA. Retain both exception records. Sum surviving confirmed and estimated cents plus distinct billing and orphan impacts once.
- **Receipts** — actual recovery = sum of current cumulative verified balances, not cumulative audit snapshots. Outstanding = deduplicated total − verified. Potential = sum of max(0, confirmed after deduplication − verified) for unresolved rate, duplicate, cancelled-bill and late-delivery claims. Approval alone adds zero receipts.
- **Lab** — group distinct eligible claims by action kind and carrier. Per-item hours are 0.50 for duplicates, 0.75 for cancellations, late deliveries and stale scans, and 1.00 for rate issues and missing scans. Hourly value = R(bundle cents / hours). A 0/1 optimizer maximizes eligible value within floor(4 × hours) quarter-hour units, optionally including prevention. Remaining exposure = max(0, outstanding − selected recovery). Prevention is reported separately. Full acceptance and avoided future risk are assumptions.

## Architecture and interview guide

| File and entry point | Be ready to explain |
|---|---|
| src/run_pipeline.py · run_pipeline | Generation vs existing feeds, ingestion, reconciliation, diagnosis and counts |
| src/config.py, dates.py, money.py · parse_money_to_cents, convert_cents_to_usd | Fixed reporting clock, original currencies, UTC and deterministic rounding |
| src/feed_reader.py, ingestion.py · ingest_all | Row-level recovery, normalization, changed identifiers, deduplication and quarantine |
| src/database.py · init_db, financial_ledger | SQLite persistence, workflow join and separation of confirmed, paid and eligible balances |
| src/reconciliation.py · run_reconciliation, _allocate_billing, _apply_operational_deduplication, get_reconciliation_summary | Chronological evidence, allowance allocation, overlap and filtered totals |
| src/diagnosis.py · generate_diagnosis_bundle | How each statement is grounded and why suspected causes need confirmation |
| src/service.py · ensure_demo_database, get_order_dna, get_kpi_summary | Bootstrap, source joins and investigation scope |
| src/recovery_lab.py · build_claim_ledger_and_interventions, optimize_recovery_plan, run_counterfactual_simulation | Claim identity, effort constraints, brute-force comparison and simulation isolation |
| src/workflow.py · apply_workflow_action, replay_quarantined_record | Valid state changes, evidence, transactions and rollback |
| app.py, ui/components.py, ui/pages/ | Streamlit reruns, navigation parameters, filter state and drill-down |
| tests/test_phase5a.py through tests/test_phase5d.py | Reproduce a bad feed, billing mismatch, failed repair and redirect |

## Reproduce and deploy

Follow the [README](README.md) installation steps. With the environment active in the repository root, run the following against a new disposable path. Reuse exactly that path for the second run.

```sh
python -m pip check
python -m pytest -q -p no:cacheprovider
python -m src.run_pipeline --no-generate --db-path ../swift-audit.sqlite
python -m src.run_pipeline --no-generate --db-path ../swift-audit.sqlite
python -m streamlit run app.py
```

Check the printed local URL and `/_stcore/health`. Compare counts above, filter Overview, follow the KPI buttons, select a ledger row and inspect its sources. Test workflow mutations only in a disposable application copy. The Streamlit app uses its own default database, independent of the CLI path.

**Deployment instructions for after approval**

1. Review the complete candidate, exclude databases, environments, private PDFs and secrets, and include the applicant's handover. Verify a clean clone installs and passes tests. Publish only the approved revision.
2. Follow the [Streamlit Community Cloud deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy). Select the public repository, approved branch, root app.py and Python 3.13 if available. Keep requirements.txt and .streamlit/config.toml in the repository. No app secrets are needed.
3. Verify cold startup from the three raw files on writable storage. In a signed-out window test both links, compare initial figures, exercise a filter and drill-down, and verify downloads. Do not submit a link that requires authentication.

## Remaining limitations

- The seed is a fixed synthetic snapshot. It contains no refund rows, although tests exercise refund ingestion and replay. Confirmation means a rule matched, not that a counterparty agreed.
- No hosted Linux build, persistence, concurrent-user load, availability or external link was tested. Dependencies other than Streamlit have lower bounds rather than a complete lockfile.
- Public demo users share mutable SQLite state. Operator names and evidence are supplied by users. There is no authentication, authorization or external receipt validation. Storage may be ephemeral. Never use private customer data or real credentials.
- Secret checks were pattern-based. Keep .streamlit/secrets.toml out of Git manually if ever introduced. The current ignore rules do not cover that path. Check all release files again after adding the handover.
