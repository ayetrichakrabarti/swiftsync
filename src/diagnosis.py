"""Evidence-backed diagnosis and communication generator for SwiftSync.

Every ID, timestamp, and dollar figure is read straight from SQLite. Nothing is
hardcoded or invented.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.config import DEFAULT_DB_PATH, REPORTING_DATE_ISO
from src.database import get_connection
from src.money import format_usd


def generate_top_diagnoses(
    db_path: Path | str = DEFAULT_DB_PATH,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Generate plain-English root-cause diagnoses for the top-impact exceptions."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM exceptions
            WHERE (dedup_confirmed_cents + dedup_estimated_cents) > 0
            ORDER BY (dedup_confirmed_cents + dedup_estimated_cents) DESC,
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
            total_cents = int(exc["dedup_confirmed_cents"]) + int(exc["dedup_estimated_cents"])
            label = "Confirmed discrepancy" if exc["exposure_type"] == "confirmed" else "Estimated exposure"

            order = None
            if exc["order_id"]:
                order_row = conn.execute(
                    "SELECT * FROM erp_orders WHERE order_id = ?",
                    (exc["order_id"],),
                ).fetchone()
                if order_row:
                    order = dict(order_row)

            contracted_str = (
                format_usd(exc["contracted_usd_cents"])
                if exc["contracted_usd_cents"] is not None
                else "N/A (no ERP order)"
            )
            invoiced_str = (
                format_usd(exc["invoiced_usd_cents"])
                if exc["invoiced_usd_cents"] is not None
                else "N/A"
            )

            if exc["sub_type"] == "OVERCHARGE_RATE":
                explanation = (
                    f"Order {exc['order_id']} ({order['customer_name'] if order else 'Unknown'}, "
                    f"{exc['customer_tier']}) shipped via {exc['carrier']} at a contracted rate of "
                    f"{contracted_str}. Invoice {exc['invoice_id']} (dated {exc['event_timestamp']}) "
                    f"billed {invoiced_str}, exceeding the contract by {format_usd(total_cents)} "
                    f"(beyond the {format_usd(evidence['tolerance_cents'])} allowed tolerance). "
                    f"Action: Dispute {format_usd(total_cents)} with {exc['carrier']} and hold excess payment."
                )
            elif exc["sub_type"] == "OVERCHARGE_DUPLICATE":
                explanation = (
                    f"Order {exc['order_id']} was billed twice under two distinct invoice IDs by "
                    f"{exc['carrier']}: primary invoice {evidence['primary_invoice_id']} "
                    f"({evidence['primary_invoice_date']}) and duplicate invoice "
                    f"{evidence['duplicate_invoice_id']} ({evidence['duplicate_invoice_date']}) "
                    f"for {invoiced_str}. Confirmed overcharge: {format_usd(total_cents)}. "
                    f"Action: Reject {evidence['duplicate_invoice_id']} and request a credit memo."
                )
            elif exc["sub_type"] == "OVERCHARGE_CANCELLED":
                explanation = (
                    f"Order {exc['order_id']} is marked CANCELLED in the ERP, yet {exc['carrier']} "
                    f"issued invoice {exc['invoice_id']} on {exc['event_timestamp']} for "
                    f"{invoiced_str}. Confirmed invalid charge: {format_usd(total_cents)}. "
                    f"Action: Dispute full invoice amount and confirm pickup cancellation log."
                )
            elif exc["sub_type"] == "LATE_DELIVERY":
                explanation = (
                    f"{exc['customer_tier']} order {exc['order_id']} ({exc['carrier']}) was promised "
                    f"by {exc['promised_delivery_at']} but tracking event {exc['event_id']} recorded "
                    f"delivery at {exc['event_timestamp']} ({evidence['hours_late']:.1f} hours late). "
                    f"Under the synthetic SLA terms, this creates a confirmed credit liability of "
                    f"{format_usd(total_cents)} on a {contracted_str} contracted shipment. "
                    f"Action: Log SLA credit review and send proactive customer update."
                )
            elif exc["sub_type"] == "OVERDUE_UNDELIVERED":
                explanation = (
                    f"{exc['customer_tier']} order {exc['order_id']} ({exc['carrier']}) passed its "
                    f"promised delivery of {exc['promised_delivery_at']} and remains undelivered as of "
                    f"{REPORTING_DATE_ISO} ({evidence['hours_overdue']:.1f} hours overdue). "
                    f"Estimated SLA exposure: {format_usd(total_cents)} (contracted rate {contracted_str}). "
                    f"Action: Escalate with {exc['carrier']} dispatch for live ETA and notify customer."
                )
            elif exc["sub_type"] == "ORPHAN_INVOICE":
                explanation = (
                    f"Invoice {exc['invoice_id']} ({exc['carrier']}, dated {exc['event_timestamp']}) "
                    f"bills {invoiced_str} against unknown order ID {exc['order_id']}, which does not "
                    f"exist in ERP. Estimated exposure: {format_usd(total_cents)}. "
                    f"Action: Hold payment until carrier provides valid PO/order reference."
                )
            else:
                explanation = f"{exc['summary']} ({label}: {format_usd(total_cents)})."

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
                "diagnosis": explanation,
            })

    return diagnoses


def generate_carrier_dispute_notice(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Generate a carrier billing dispute notice for the top-impact billing carrier."""
    with get_connection(db_path) as conn:
        top_carrier_row = conn.execute(
            """
            SELECT carrier, SUM(confirmed_cents) AS total_confirmed_cents, COUNT(*) AS item_count
            FROM exceptions
            WHERE exception_type = 'BILLING_OVERCHARGE'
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
                "body": "No confirmed billing overcharges found to dispute.",
            }

        carrier = top_carrier_row["carrier"]
        total_cents = int(top_carrier_row["total_confirmed_cents"])
        items = [
            dict(r)
            for r in conn.execute(
                """
                SELECT *
                FROM exceptions
                WHERE exception_type = 'BILLING_OVERCHARGE' AND carrier = ?
                ORDER BY confirmed_cents DESC, invoice_id ASC
                """,
                (carrier,),
            ).fetchall()
        ]

    lines = [
        f"Subject: Formal Billing Dispute Notice — {carrier} ({format_usd(total_cents)} Confirmed Overcharges)",
        f"Date: {REPORTING_DATE_ISO}",
        f"To: {carrier} Accounts Receivable & Billing Disputes",
        "From: SwiftShip Logistics Finance Operations",
        "",
        f"Dear {carrier} Billing Team,",
        "",
        "During our automated three-way reconciliation across ERP orders, tracking events, and "
        f"carrier invoices, SwiftShip identified {len(items)} confirmed billing discrepancies "
        f"totaling {format_usd(total_cents)} USD (equivalent using documented FX rates).",
        "",
        "Disputed Invoices:",
    ]
    for item in items:
        contracted = format_usd(item["contracted_usd_cents"]) if item["contracted_usd_cents"] is not None else "N/A"
        invoiced = format_usd(item["invoiced_usd_cents"]) if item["invoiced_usd_cents"] is not None else "N/A"
        lines.append(
            f"- Invoice {item['invoice_id']} | Order {item['order_id']} | {item['sub_type']} | "
            f"Date: {item['event_timestamp']} | Invoiced: {invoiced} | Contracted: {contracted} | "
            f"Disputed: {format_usd(item['confirmed_cents'])}"
        )

    lines.extend([
        "",
        f"Please review the listed invoices and issue a credit memo or corrected billing totaling "
        f"{format_usd(total_cents)} within 10 business days. Supporting ERP order records and "
        "carrier scan timestamps are available upon request.",
        "",
        "Regards,",
        "SwiftShip Logistics — Finance & Operations Reconciliation Team",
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
            FROM exceptions e
            JOIN erp_orders o ON o.order_id = e.order_id
            WHERE e.exception_type IN ('SLA_BREACH', 'STALLED_SHIPMENT')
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
        evidence = json.loads(exc["evidence_json"])

    exposure = int(exc["confirmed_cents"]) + int(exc["estimated_cents"])
    if exc["sub_type"] == "OVERDUE_UNDELIVERED":
        status_line = (
            f"Shipment {exc['order_id']} ({exc['origin_city']} to {exc['destination_city']}) via "
            f"{exc['carrier']} missed its scheduled delivery window of {exc['promised_delivery_at']} "
            f"and is currently {evidence['hours_overdue']:.1f} hours overdue (last update: "
            f"{exc['event_timestamp'] or 'No scan recorded'})."
        )
        credit_line = (
            f"Depending on final confirmed delivery time, this shipment carries an estimated "
            f"SLA service credit exposure of {format_usd(exposure)} under our {exc['customer_tier']} agreement."
        )
    elif exc["exception_type"] == "STALLED_SHIPMENT":
        status_line = (
            f"Shipment {exc['order_id']} ({exc['origin_city']} to {exc['destination_city']}) via "
            f"{exc['carrier']} has not received a carrier scan for {evidence['silent_hours']:.1f} hours "
            f"(last recorded timestamp: {exc['event_timestamp']})."
        )
        credit_line = (
            f"We are monitoring delivery against your promised window of {exc['promised_delivery_at']}."
        )
    else:
        status_line = (
            f"Shipment {exc['order_id']} ({exc['origin_city']} to {exc['destination_city']}) via "
            f"{exc['carrier']} was delivered at {exc['event_timestamp']}, which was "
            f"{evidence['hours_late']:.1f} hours after the promised window of {exc['promised_delivery_at']}."
        )
        credit_line = (
            f"A confirmed SLA service credit of {format_usd(exposure)} applies under our "
            f"{exc['customer_tier']} agreement."
        )

    body = "\n".join([
        f"Subject: Proactive Shipment Update — Order {exc['order_id']}",
        f"Date: {REPORTING_DATE_ISO}",
        f"To: {exc['customer_name']} Logistics Operations",
        "From: SwiftShip Logistics Customer Operations",
        "",
        f"Hello {exc['customer_name']} Team,",
        "",
        status_line,
        "",
        f"Our operations team has opened an escalation with {exc['carrier']} to verify location "
        "and confirm the updated delivery plan. " + credit_line,
        "",
        "We will share the next confirmed carrier update within 4 hours.",
        "",
        "Best regards,",
        "SwiftShip Logistics Customer Operations",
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
        "generated_at": REPORTING_DATE_ISO,
        "top_diagnoses": generate_top_diagnoses(db_path, limit=3),
        "carrier_dispute_notice": generate_carrier_dispute_notice(db_path),
        "customer_update": generate_customer_update(db_path),
    }
