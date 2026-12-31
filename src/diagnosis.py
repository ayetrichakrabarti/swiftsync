"""Evidence-backed diagnosis and communication generator for SwiftSync.

Every ID, timestamp, and dollar figure is read straight from SQLite. Nothing is
hardcoded or invented.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import DEFAULT_DB_PATH, REPORTING_DATE_ISO
from src.database import get_connection
from src.money import format_usd


def _billing_reason(item, evidence):
    """Only facts established by the invoice and order records."""
    if item["sub_type"] == "OVERCHARGE_CANCELLED":
        return "ERP shows the order as cancelled"
    if item["sub_type"] == "OVERCHARGE_DUPLICATE":
        return (f"Same full charge as {evidence['primary_invoice_id']} "
                f"dated {evidence['primary_invoice_date']}")
    total = evidence.get("combined_cents", item["invoiced_usd_cents"])
    return (f"Combined charges {format_usd(total)} exceed the contract "
            f"beyond the {format_usd(evidence['tolerance_cents'])} tolerance")


def _guidance(subtype):
    """These are hypotheses for an operator to verify, never established events."""
    return {
        "OVERCHARGE_CANCELLED": ("The cancellation may not have reached billing.",
                                 "Check pickup and cancellation logs before requesting a credit."),
        "OVERCHARGE_DUPLICATE": ("A billing retry may have issued a second invoice for the same service.",
                                 "Compare service lines and proof of pickup before disputing the repeat charge."),
        "OVERCHARGE_RATE": ("The carrier may have used a different tariff or added a surcharge.",
                            "Request the itemized charges and compare them with the signed rate card."),
        "ORPHAN_INVOICE": ("The order reference may be incorrect or missing from the ERP export.",
                           "Hold payment and request the matching purchase order."),
        "LATE_DELIVERY": ("A transit delay or a late delivery scan may explain the gap.",
                          "Check signed delivery time and credit eligibility with the carrier."),
        "OVERDUE_UNDELIVERED": ("The shipment may be delayed or missing its delivery scan.",
                                "Ask dispatch for delivery evidence or a revised arrival time."),
        "NO_RECENT_SCAN": ("A missed handoff scan or a carrier feed gap may explain the silence.",
                           "Trace the last scan with dispatch and check the webhook feed."),
        "NO_TRACKING_EVENTS": ("The pickup scan or carrier feed may be missing.",
                               "Confirm pickup against the manifest and check the tracking reference."),
    }[subtype]


def generate_top_diagnoses(
    db_path: Path | str = DEFAULT_DB_PATH,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Generate plain-English root-cause diagnoses for the top-impact exceptions."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM financial_ledger
            WHERE state != 'RESOLVED' AND (eligible_cents + dedup_estimated_cents) > 0
            ORDER BY (eligible_cents + dedup_estimated_cents) DESC,
                     dedup_confirmed_cents DESC,
                     exception_id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        diagnoses: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            exc = dict(row)
            evidence = json.loads(exc["evidence_json"])
            total_cents = exc["eligible_cents"] + exc["dedup_estimated_cents"]
            contracted = exc["contracted_usd_cents"]
            contracted_str = format_usd(contracted) if contracted is not None else "No ERP match"
            billed = exc["invoiced_usd_cents"]
            fact = f"Order {exc['order_id']} · {exc['carrier']} · "
            if exc["invoice_id"]:
                fact += (f"Invoice {exc['invoice_id']} dated {exc['event_timestamp']} billed "
                         f"{evidence['invoice_orig_currency']} {format_usd(evidence['invoice_orig_cents'])[1:]} "
                         f"({format_usd(billed)} USD equivalent). ")
                if exc["sub_type"] == "ORPHAN_INVOICE":
                    fact += "No matching ERP order was found."
                else:
                    fact += f"Contract {contracted_str}. {_billing_reason(exc, evidence)}."
            else:
                fact += exc["summary"]
                if exc["promised_delivery_at"]:
                    fact += f" Promised by {exc['promised_delivery_at']}."
                if exc["event_timestamp"]:
                    fact += f" Reference {exc['event_id'] or 'dispatch'} at {exc['event_timestamp']}."
                invoices = conn.execute(
                    "SELECT * FROM carrier_invoices WHERE order_id=? ORDER BY invoice_date, invoice_id",
                    (exc["order_id"],),
                ).fetchall()
                if invoices:
                    billed = sum(r["amount_usd_cents"] for r in invoices)
                    fact += " Invoices " + ", ".join(
                        f"{r['invoice_id']} ({r['invoice_date']}, {format_usd(r['amount_usd_cents'])})"
                        for r in invoices
                    ) + f" against contract {contracted_str}."
                else:
                    fact += f" Contract {contracted_str}. No invoice on file."
            invoiced_str = format_usd(billed) if billed is not None else "No invoice"
            cause, action = _guidance(exc["sub_type"])
            if exc["paid_cents"]:
                fact += f" Verified receipts {format_usd(exc['paid_cents'])}."
            label = "Outstanding discrepancy" if exc["eligible_cents"] else "Estimated exposure"
            explanation = (f"{fact} {label} {format_usd(total_cents)}. "
                           f"Possible cause to verify — {cause} Next step — {action}")
            diagnoses.append({
                "rank": rank,
                "exception_id": exc["exception_id"],
                "exception_type": exc["exception_type"],
                "sub_type": exc["sub_type"],
                "order_id": exc["order_id"],
                "invoice_id": exc["invoice_id"],
                "event_id": exc["event_id"],
                "carrier": exc["carrier"],
                "customer_tier": exc["customer_tier"],
                "exposure_type": exc["exposure_type"],
                "exposure_cents": total_cents,
                "exposure_formatted": format_usd(total_cents),
                "contracted_formatted": contracted_str,
                "invoiced_formatted": invoiced_str,
                "timestamp": exc["event_timestamp"],
                "promised_delivery_at": exc["promised_delivery_at"],
                "facts": fact,
                "possible_cause": cause,
                "next_action": action,
                "diagnosis": explanation,
            })

    return diagnoses


def generate_carrier_dispute_notice(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Generate a carrier billing dispute notice for the top-impact billing carrier."""
    with get_connection(db_path) as conn:
        top_carrier_row = conn.execute(
            """
            SELECT carrier, SUM(eligible_cents) AS total_confirmed_cents, COUNT(*) AS item_count
            FROM financial_ledger
            WHERE exception_type = 'BILLING_OVERCHARGE' AND eligible_cents > 0 AND carrier != 'UNKNOWN_CARRIER'
            GROUP BY carrier
            ORDER BY total_confirmed_cents DESC, item_count DESC
            LIMIT 1
            """
        ).fetchone()

        if not top_carrier_row:
            return {
                "carrier": None,
                "total_disputed_cents": 0,
                "invoice_ids": [],
                "body": "No outstanding billing items with an identified carrier are available for review.",
            }

        carrier = top_carrier_row["carrier"]
        total_cents = int(top_carrier_row["total_confirmed_cents"])
        items = [
            dict(r)
            for r in conn.execute(
                """
                SELECT *
                FROM financial_ledger
                WHERE exception_type = 'BILLING_OVERCHARGE' AND eligible_cents > 0 AND carrier != 'UNKNOWN_CARRIER' AND carrier = ?
                ORDER BY confirmed_cents DESC, invoice_id ASC
                """,
                (carrier,),
            ).fetchall()
        ]

    lines = [
        f"Subject: Request for invoice review — {carrier} · {format_usd(total_cents)} USD outstanding",
        f"Dear {carrier} Billing Team,",
        "",
        f"Please review the following {len(items)} invoices against our records as of {REPORTING_DATE_ISO}. "
        "USD equivalents use our reporting rates. Please reconcile in the original currencies.",
        "",
    ]
    for item in items:
        evidence = json.loads(item["evidence_json"])
        original = format_usd(evidence["invoice_orig_cents"])[1:]
        contract = format_usd(evidence["order_orig_cents"])[1:]
        receipt = f" · Already credited {format_usd(item['paid_cents'])}" if item["paid_cents"] else ""
        lines.extend([
            f"{item['invoice_id']} · Order {item['order_id']} · {item['event_timestamp']}",
            f"Billed {evidence['invoice_orig_currency']} {original} ({format_usd(item['invoiced_usd_cents'])}) "
            f"against contract {evidence['order_orig_currency']} {contract} ({format_usd(item['contracted_usd_cents'])}).",
            f"{_billing_reason(item, evidence)}{receipt}. Amount under review {format_usd(item['eligible_cents'])}.",
            "",
        ])
    lines.extend([
        "Please return an itemized explanation and supporting service records, or issue a corrected "
        "invoice or credit memo for any agreed adjustment. Reference the invoice IDs in your reply.",
        "",
        "Regards,",
        "SwiftShip Logistics Finance Operations",
    ])

    return {
        "carrier": carrier,
        "total_disputed_cents": total_cents,
        "invoice_count": len(items),
        "invoice_ids": [i["invoice_id"] for i in items],
        "body": "\n".join(lines),
    }


def generate_customer_update(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Generate a customer-facing update for the highest-impact open or late Enterprise shipment."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT e.*, o.customer_name, o.origin_city, o.destination_city, o.status AS erp_status
            FROM financial_ledger e
            JOIN erp_orders o ON o.order_id = e.order_id
            WHERE e.state != 'RESOLVED' AND (e.eligible_cents + e.dedup_estimated_cents) > 0
              AND e.exception_type IN ('SLA_BREACH', 'STALLED_SHIPMENT')
            ORDER BY
                CASE WHEN e.sub_type = 'OVERDUE_UNDELIVERED' THEN 1
                     WHEN e.exception_type = 'STALLED_SHIPMENT' THEN 2
                     ELSE 3 END,
                CASE WHEN e.customer_tier = 'Enterprise' THEN 1 ELSE 2 END,
                (e.confirmed_cents + e.estimated_cents) DESC
            LIMIT 1
            """
        ).fetchone()

        if not row:
            return {
                "order_id": None,
                "customer_name": None,
                "body": "No SLA or stalled shipment exceptions require a customer update.",
            }

        exc = dict(row)

    exposure = exc["eligible_cents"] + exc["dedup_estimated_cents"]
    carrier = exc["carrier"] if exc["carrier"] != "UNKNOWN_CARRIER" else "carrier pending verification"
    if exc["sub_type"] == "OVERDUE_UNDELIVERED":
        status_line = (f"The promised delivery time was {exc['promised_delivery_at']}. "
                       "Our records do not yet show a delivery confirmation.")
        if exc["event_timestamp"]:
            status_line += f" The latest tracking update was at {exc['event_timestamp']}."
        next_step = "Please let us know if the shipment has arrived so we can reconcile the delivery record."
    elif exc["exception_type"] == "STALLED_SHIPMENT":
        status_line = (f"The last carrier scan was at {exc['event_timestamp']}."
                       if exc["event_id"] else f"No carrier scan is recorded since dispatch at {exc['event_timestamp']}.")
        next_step = "Please reply if you have received the shipment or if the delay affects a critical deadline."
    else:
        status_line = (f"The carrier recorded delivery at {exc['event_timestamp']}, "
                       f"after the promised time of {exc['promised_delivery_at']}. We apologize for the delay.")
        next_step = "Please confirm receipt or report any difference in the recorded delivery time."
    body = "\n".join([
        f"Subject: Shipment update — {exc['order_id']}",
        "",
        f"Hello {exc['customer_name']} team,",
        "",
        f"Here is the update for shipment {exc['order_id']} ({carrier}) as of {REPORTING_DATE_ISO}.",
        status_line,
        "",
        next_step,
        "Please reference the order ID in your reply to SwiftShip Customer Operations.",
        "",
        "Kind regards,",
        "SwiftShip Logistics",
    ])

    return {
        "order_id": exc["order_id"],
        "exception_id": exc["exception_id"],
        "customer_name": exc["customer_name"],
        "customer_tier": exc["customer_tier"],
        "carrier": exc["carrier"],
        "exposure_cents": exposure,
        "body": body,
    }


def generate_diagnosis_bundle(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return top-3 diagnoses, carrier dispute notice, and customer update together."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reporting_at": REPORTING_DATE_ISO,
        "top_diagnoses": generate_top_diagnoses(db_path, limit=3),
        "carrier_dispute_notice": generate_carrier_dispute_notice(db_path),
        "customer_update": generate_customer_update(db_path),
    }
