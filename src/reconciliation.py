"""Reconciliation engine for SwiftSync.

Reads normalized ERP orders, tracking events, and carrier invoices from SQLite
and detects the four mandatory exception categories:
1. SLA_BREACH          (late delivery = confirmed; overdue undelivered = estimated)
2. BILLING_OVERCHARGE  (cancelled billed, duplicate invoice, rate > tolerance = confirmed)
3. STALLED_SHIPMENT    (in transit > 48h without update = estimated)
4. ORPHAN_CONFLICT     (orphan tracking/invoice, ERP vs tracking status contradiction)

Uses integer cents throughout and prevents double-counting in portfolio totals.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import (
    BILLING_TOLERANCE_MIN_CENTS,
    BILLING_TOLERANCE_PCT,
    DEFAULT_DB_PATH,
    EXCEPTION_BILLING_OVERCHARGE,
    EXCEPTION_ORPHAN_CONFLICT,
    EXCEPTION_SLA_BREACH,
    EXCEPTION_STALLED_SHIPMENT,
    REPORTING_DATE,
    REPORTING_DATE_ISO,
    SLA_PENALTY_CAP_CENTS_BY_TIER,
    SLA_PENALTY_PCT_BY_TIER,
    STALLED_RISK_PCT,
    STALLED_THRESHOLD_HOURS,
    UNKNOWN_CARRIER,
    FX_RATES_TO_USD,
)
from src.database import get_connection, init_db
from src.dates import parse_promise, parse_timestamp_utc
from src.money import format_usd, pct_of_cents


def calculate_sla_penalty_cents(contracted_usd_cents: int, customer_tier: str) -> int:
    """Calculate synthetic SLA penalty credit in integer USD cents with tier cap."""
    pct = SLA_PENALTY_PCT_BY_TIER[customer_tier]
    cap = SLA_PENALTY_CAP_CENTS_BY_TIER[customer_tier]
    return min(pct_of_cents(contracted_usd_cents, pct), cap)


def calculate_billing_tolerance_cents(contracted_usd_cents: int) -> int:
    """Calculate allowed billing variance: max(2% of contracted rate, $5.00)."""
    return max(pct_of_cents(contracted_usd_cents, BILLING_TOLERANCE_PCT), BILLING_TOLERANCE_MIN_CENTS)


def _severity_from_cents(cents: int, is_conflict_or_orphan: bool = False) -> str:
    if cents >= 50000:
        return "CRITICAL"
    if cents >= 20000:
        return "HIGH"
    if cents >= 5000 or is_conflict_or_orphan:
        return "MEDIUM"
    return "LOW"


def _make_exception(
    *,
    exception_id: str,
    exception_type: str,
    sub_type: str,
    severity: str,
    order_id: str | None,
    carrier: str,
    customer_tier: str | None,
    invoice_id: str | None = None,
    event_id: str | None = None,
    exposure_type: str,
    confirmed_cents: int = 0,
    estimated_cents: int = 0,
    contracted_usd_cents: int | None = None,
    invoiced_usd_cents: int | None = None,
    event_timestamp: str | None = None,
    promised_delivery_at: str | None = None,
    summary: str,
    evidence: dict[str, Any],
    calculated_at: str,
) -> dict[str, Any]:
    return {
        "exception_id": exception_id,
        "exception_type": exception_type,
        "sub_type": sub_type,
        "severity": severity,
        "order_id": order_id,
        "carrier": carrier,
        "customer_tier": customer_tier,
        "invoice_id": invoice_id,
        "event_id": event_id,
        "exposure_type": exposure_type,
        "confirmed_cents": confirmed_cents,
        "estimated_cents": estimated_cents,
        "dedup_confirmed_cents": confirmed_cents,
        "dedup_estimated_cents": estimated_cents,
        "dedup_note": "",
        "contracted_usd_cents": contracted_usd_cents,
        "invoiced_usd_cents": invoiced_usd_cents,
        "event_timestamp": event_timestamp,
        "promised_delivery_at": promised_delivery_at,
        "summary": summary,
        "evidence_json": json.dumps(evidence, sort_keys=True),
        "calculated_at": calculated_at,
    }


def _apply_operational_deduplication(exceptions: list[dict[str, Any]]) -> None:
    """Prevent double-counting when one order has both SLA_BREACH and STALLED_SHIPMENT.

    Billing overcharges and orphan invoices always remain fully counted because
    they represent separate cash outflows. For order-level operational risk
    (SLA_BREACH vs STALLED_SHIPMENT), only the larger exposure is counted in
    deduplicated portfolio totals (ties keep confirmed over estimated, then SLA).
    """
    by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for exc in exceptions:
        if exc["order_id"] and exc["exception_type"] in (
            EXCEPTION_SLA_BREACH,
            EXCEPTION_STALLED_SHIPMENT,
        ):
            by_order[exc["order_id"]].append(exc)

    for order_id, items in by_order.items():
        if len(items) < 2:
            continue

        # Sort so winner is first: largest total, then confirmed > estimated, then SLA first
        items.sort(
            key=lambda x: (
                x["confirmed_cents"] + x["estimated_cents"],
                1 if x["exposure_type"] == "confirmed" else 0,
                1 if x["exception_type"] == EXCEPTION_SLA_BREACH else 0,
            ),
            reverse=True,
        )
        winner = items[0]
        for loser in items[1:]:
            loser["dedup_confirmed_cents"] = 0
            loser["dedup_estimated_cents"] = 0
            loser["dedup_note"] = (
                f"Excluded from portfolio total to avoid double-counting with "
                f"{winner['exception_id']} ({winner['exception_type']}) on {order_id}."
            )


def _allocate_billing(invoices, contracted, tolerance):
    """Allocate one contract allowance in chronological order, across all carriers.

    Repeated full bills from one issuer are removed before measuring the net
    variance. Equal partial instalments alone are insufficient proof of duplication.
    """
    primary = {}
    duplicates = {}
    parts = []
    for inv in invoices:
        key = (inv["carrier"], inv["orig_currency"], inv["amount_orig_cents"])
        if key in primary and inv["amount_usd_cents"] >= contracted:
            duplicates[inv["invoice_id"]] = primary[key]
        else:
            primary[key] = inv
            parts.append(inv)
    subtotal = sum(i["amount_usd_cents"] for i in parts)
    excess = subtotal - contracted
    unallocated = excess if excess > tolerance else 0
    allocations = {}
    for inv in reversed(parts):
        allocated = min(unallocated, inv["amount_usd_cents"])
        allocations[inv["invoice_id"]] = allocated
        unallocated -= allocated
    return duplicates, allocations, subtotal, [i["invoice_id"] for i in parts]


def run_reconciliation(
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    reporting_date: datetime = REPORTING_DATE,
    calculated_at: str = REPORTING_DATE_ISO,
) -> dict[str, Any]:
    """Recompute all exceptions deterministically and replace the exceptions table."""
    init_db(db_path)
    exceptions: list[dict[str, Any]] = []

    with get_connection(db_path) as conn:
        orders = {
            row["order_id"]: dict(row)
            for row in conn.execute("SELECT * FROM erp_orders ORDER BY order_id").fetchall()
        }

        # Upgrade old midnight defaults using the original ERP text, preserving explicit times.
        for order in orders.values():
            if (order["promised_delivery_at"] or "").endswith("T00:00:00Z"):
                raw = json.loads(order["raw_payload"]).get("promised_delivery_at")
                if raw and parse_promise(raw) != order["promised_delivery_at"]:
                    order["promised_delivery_at"] = parse_promise(raw)
                    conn.execute("UPDATE erp_orders SET promised_delivery_at=? WHERE order_id=?",
                                 (order["promised_delivery_at"], order["order_id"]))

        tracking_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        all_tracking = [
            dict(row)
            for row in conn.execute(
                """
                SELECT *, MIN(rowid) OVER (PARTITION BY event_id) = rowid AS first_use
                FROM tracking_events ORDER BY event_timestamp, event_id, carrier
                """
            ).fetchall()
        ]
        for ev in all_tracking:
            tracking_by_order[ev["order_id"]].append(ev)

        invoices_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        all_invoices = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM carrier_invoices ORDER BY invoice_date ASC, invoice_id ASC"
            ).fetchall()
        ]
        invoice_index = {inv["invoice_id"]: inv for inv in all_invoices}
        for inv in all_invoices:
            invoices_by_order[inv["order_id"]].append(inv)

        # 1) Order-based checks: SLA_BREACH, STALLED_SHIPMENT, STATUS_CONFLICT
        for order_id, order in orders.items():
            events = tracking_by_order.get(order_id, [])
            delivered_events = [e for e in events if e["event_status"] == "DELIVERED"]
            latest_event = events[-1] if events else None
            erp_status = order["status"]
            tier = order["customer_tier"]
            carrier = order["carrier"]
            contracted = int(order["contracted_rate_usd_cents"])
            promised_iso = order["promised_delivery_at"]
            promised_dt = parse_timestamp_utc(promised_iso) if promised_iso else None

            # --- STATUS CONFLICTS ---
            if erp_status == "CANCELLED" and delivered_events:
                deliv_ev = delivered_events[0]
                exceptions.append(
                    _make_exception(
                        exception_id=f"EXC-CONF-{order_id}-CANCEL-DELIV",
                        exception_type=EXCEPTION_ORPHAN_CONFLICT,
                        sub_type="STATUS_CONFLICT",
                        severity="HIGH",
                        order_id=order_id,
                        carrier=carrier,
                        customer_tier=tier,
                        event_id=deliv_ev["event_id"],
                        exposure_type="review_required",
                        contracted_usd_cents=contracted,
                        event_timestamp=deliv_ev["event_timestamp"],
                        promised_delivery_at=promised_iso,
                        summary=(
                            f"Order {order_id} is CANCELLED in ERP but tracking event "
                            f"{deliv_ev['event_id']} shows DELIVERED at {deliv_ev['event_timestamp']}."
                        ),
                        evidence={
                            "conflict_type": "ERP_CANCELLED_TRACKING_DELIVERED",
                            "erp_status": erp_status,
                            "tracking_status": deliv_ev["event_status"],
                            "event_id": deliv_ev["event_id"],
                        },
                        calculated_at=calculated_at,
                    )
                )
            elif erp_status == "DELIVERED" and not delivered_events:
                exceptions.append(
                    _make_exception(
                        exception_id=f"EXC-CONF-{order_id}-DELIV-MISSING",
                        exception_type=EXCEPTION_ORPHAN_CONFLICT,
                        sub_type="STATUS_CONFLICT",
                        severity="MEDIUM",
                        order_id=order_id,
                        carrier=carrier,
                        customer_tier=tier,
                        event_id=latest_event["event_id"] if latest_event else None,
                        exposure_type="review_required",
                        contracted_usd_cents=contracted,
                        event_timestamp=latest_event["event_timestamp"] if latest_event else None,
                        promised_delivery_at=promised_iso,
                        summary=(
                            f"Order {order_id} is DELIVERED in ERP but tracking has no DELIVERED scan "
                            f"(latest: {latest_event['event_status'] if latest_event else 'NONE'})."
                        ),
                        evidence={
                            "conflict_type": "ERP_DELIVERED_NO_POD_SCAN",
                            "erp_status": erp_status,
                            "latest_tracking_status": latest_event["event_status"] if latest_event else "NONE",
                            "tracking_event_count": len(events),
                        },
                        calculated_at=calculated_at,
                    )
                )
            elif erp_status in ("PENDING", "IN_TRANSIT") and delivered_events:
                deliv_ev = delivered_events[0]
                exceptions.append(
                    _make_exception(
                        exception_id=f"EXC-CONF-{order_id}-TRANSIT-DELIV",
                        exception_type=EXCEPTION_ORPHAN_CONFLICT,
                        sub_type="STATUS_CONFLICT",
                        severity="MEDIUM",
                        order_id=order_id,
                        carrier=carrier,
                        customer_tier=tier,
                        event_id=deliv_ev["event_id"],
                        exposure_type="review_required",
                        contracted_usd_cents=contracted,
                        event_timestamp=deliv_ev["event_timestamp"],
                        promised_delivery_at=promised_iso,
                        summary=(
                            f"Order {order_id} is {erp_status} in ERP but carrier tracking event "
                            f"{deliv_ev['event_id']} reports DELIVERED at {deliv_ev['event_timestamp']}."
                        ),
                        evidence={
                            "conflict_type": "ERP_OPEN_TRACKING_DELIVERED",
                            "erp_status": erp_status,
                            "tracking_status": deliv_ev["event_status"],
                            "event_id": deliv_ev["event_id"],
                        },
                        calculated_at=calculated_at,
                    )
                )

            # Use event time, never the order in which the webhooks arrived.
            contradictory = None
            reason = None
            if delivered_events:
                contradictory = next((e for e in events
                                      if e["event_timestamp"] > delivered_events[0]["event_timestamp"]
                                      and e["event_status"] != "DELIVERED"), None)
                reason = "Tracking changed after delivery"
            elif latest_event and erp_status == "CANCELLED" and latest_event["event_status"] != "CANCELLED":
                contradictory, reason = latest_event, "Tracking active after ERP cancellation"
            elif latest_event and erp_status in ("IN_TRANSIT", "PENDING") and latest_event["event_status"] == "CANCELLED":
                contradictory, reason = latest_event, "Tracking cancelled while ERP remains open"
            if contradictory:
                exceptions.append(_make_exception(
                    exception_id=f"EXC-CONF-{order_id}-SEQUENCE",
                    exception_type=EXCEPTION_ORPHAN_CONFLICT, sub_type="STATUS_CONFLICT",
                    severity="HIGH", order_id=order_id, carrier=carrier, customer_tier=tier,
                    event_id=contradictory["event_id"], exposure_type="review_required",
                    event_timestamp=contradictory["event_timestamp"],
                    summary=f"{reason} on {order_id}: {contradictory['event_status']}.",
                    evidence={"erp_status": erp_status, "conflict_type": reason,
                              "tracking_status": contradictory["event_status"],
                              "delivery_event_id": delivered_events[0]["event_id"] if delivered_events else None},
                    calculated_at=calculated_at,
                ))

            # Skip SLA & stalled checks for cancelled orders
            if erp_status == "CANCELLED":
                continue

            # --- SLA BREACH ---
            if promised_dt is not None:
                if delivered_events:
                    deliv_ev = delivered_events[0]
                    deliv_dt = parse_timestamp_utc(deliv_ev["event_timestamp"])
                    if deliv_dt > promised_dt:
                        late_hours = round((deliv_dt - promised_dt).total_seconds() / 3600.0, 2)
                        penalty = calculate_sla_penalty_cents(contracted, tier)
                        exceptions.append(
                            _make_exception(
                                exception_id=f"EXC-SLA-{order_id}",
                                exception_type=EXCEPTION_SLA_BREACH,
                                sub_type="LATE_DELIVERY",
                                severity=_severity_from_cents(penalty),
                                order_id=order_id,
                                carrier=carrier,
                                customer_tier=tier,
                                event_id=deliv_ev["event_id"],
                                exposure_type="confirmed",
                                confirmed_cents=penalty,
                                contracted_usd_cents=contracted,
                                event_timestamp=deliv_ev["event_timestamp"],
                                promised_delivery_at=promised_iso,
                                summary=(
                                    f"{tier} order {order_id} ({carrier}) delivered {late_hours:.1f}h late "
                                    f"(promised {promised_iso}, delivered {deliv_ev['event_timestamp']}); "
                                    f"confirmed SLA credit {format_usd(penalty)}."
                                ),
                                evidence={
                                    "customer_name": order["customer_name"],
                                    "customer_tier": tier,
                                    "hours_late": late_hours,
                                    "promised_delivery_at": promised_iso,
                                    "delivered_at": deliv_ev["event_timestamp"],
                                    "penalty_pct": str(SLA_PENALTY_PCT_BY_TIER[tier]),
                                    "penalty_cap_usd": format_usd(SLA_PENALTY_CAP_CENTS_BY_TIER[tier]),
                                },
                                calculated_at=calculated_at,
                            )
                        )
                elif erp_status != "DELIVERED" and reporting_date > promised_dt:
                    overdue_hours = round((reporting_date - promised_dt).total_seconds() / 3600.0, 2)
                    penalty = calculate_sla_penalty_cents(contracted, tier)
                    exceptions.append(
                        _make_exception(
                            exception_id=f"EXC-SLA-{order_id}",
                            exception_type=EXCEPTION_SLA_BREACH,
                            sub_type="OVERDUE_UNDELIVERED",
                            severity=_severity_from_cents(penalty),
                            order_id=order_id,
                            carrier=carrier,
                            customer_tier=tier,
                            event_id=latest_event["event_id"] if latest_event else None,
                            exposure_type="estimated",
                            estimated_cents=penalty,
                            contracted_usd_cents=contracted,
                            event_timestamp=latest_event["event_timestamp"] if latest_event else None,
                            promised_delivery_at=promised_iso,
                            summary=(
                                f"{tier} order {order_id} ({carrier}) is overdue by {overdue_hours:.1f}h "
                                f"and still {erp_status}; estimated SLA exposure {format_usd(penalty)}."
                            ),
                            evidence={
                                "customer_name": order["customer_name"],
                                "customer_tier": tier,
                                "hours_overdue": overdue_hours,
                                "promised_delivery_at": promised_iso,
                                "reporting_date": reporting_date.isoformat(),
                                "latest_event_timestamp": latest_event["event_timestamp"] if latest_event else None,
                                "penalty_pct": str(SLA_PENALTY_PCT_BY_TIER[tier]),
                                "penalty_cap_usd": format_usd(SLA_PENALTY_CAP_CENTS_BY_TIER[tier]),
                            },
                            calculated_at=calculated_at,
                        )
                    )

            # --- STALLED SHIPMENT ---
            # Only non-delivered orders without a DELIVERED tracking event
            if (erp_status != "DELIVERED" and not delivered_events
                    and (not latest_event or latest_event["event_status"] != "CANCELLED")):
                ref_ts_iso = latest_event["event_timestamp"] if latest_event else order["shipped_at"]
                if ref_ts_iso:
                    ref_dt = parse_timestamp_utc(ref_ts_iso)
                    # DELAYED is a live scan. Compare before rounding for display.
                    elapsed = (reporting_date - ref_dt).total_seconds()
                    if elapsed > STALLED_THRESHOLD_HOURS * 3600:
                        silent_hours = round(elapsed / 3600, 2)
                        est_risk = pct_of_cents(contracted, STALLED_RISK_PCT)
                        reason = "NO_TRACKING_EVENTS" if not latest_event else "NO_RECENT_SCAN"
                        exceptions.append(
                            _make_exception(
                                exception_id=f"EXC-STALL-{order_id}",
                                exception_type=EXCEPTION_STALLED_SHIPMENT,
                                sub_type=reason,
                                severity=_severity_from_cents(est_risk),
                                order_id=order_id,
                                carrier=carrier,
                                customer_tier=tier,
                                event_id=latest_event["event_id"] if latest_event else None,
                                exposure_type="estimated",
                                estimated_cents=est_risk,
                                contracted_usd_cents=contracted,
                                event_timestamp=ref_ts_iso,
                                promised_delivery_at=promised_iso,
                                summary=(
                                    f"Order {order_id} ({carrier}) has had no tracking update for "
                                    f"{silent_hours:.1f}h (threshold {STALLED_THRESHOLD_HOURS}h); "
                                    f"estimated risk {format_usd(est_risk)}."
                                ),
                                evidence={
                                    "customer_name": order["customer_name"],
                                    "silent_hours": silent_hours,
                                    "threshold_hours": STALLED_THRESHOLD_HOURS,
                                    "last_reference_timestamp": ref_ts_iso,
                                    "reason": reason,
                                    "risk_pct": str(STALLED_RISK_PCT),
                                },
                                calculated_at=calculated_at,
                            )
                        )

        # 2) Invoice-based checks: ORPHAN_INVOICE, OVERCHARGE_CANCELLED,
        #    OVERCHARGE_DUPLICATE, OVERCHARGE_RATE (each invoice evaluated at most once!)
        for order_id, inv_list in invoices_by_order.items():
            if order_id not in orders:
                for inv in inv_list:
                    amt = int(inv["amount_usd_cents"])
                    exceptions.append(
                        _make_exception(
                            exception_id=f"EXC-ORPH-INV-{inv['invoice_id']}",
                            exception_type=EXCEPTION_ORPHAN_CONFLICT,
                            sub_type="ORPHAN_INVOICE",
                            severity=_severity_from_cents(amt, is_conflict_or_orphan=True),
                            order_id=order_id,
                            carrier=inv["carrier"],
                            customer_tier=None,
                            invoice_id=inv["invoice_id"],
                            exposure_type="estimated",
                            estimated_cents=amt,
                            invoiced_usd_cents=amt,
                            event_timestamp=inv["invoice_date"],
                            summary=(
                                f"Orphan invoice {inv['invoice_id']} ({inv['carrier']}) bills unknown "
                                f"order {order_id} for {format_usd(amt)}; hold pending verification."
                            ),
                            evidence={
                                "invoice_id": inv["invoice_id"],
                                "unknown_order_id": order_id,
                                "orig_currency": inv["orig_currency"],
                                "amount_orig_cents": inv["amount_orig_cents"],
                                "invoice_date": inv["invoice_date"],
                            },
                            calculated_at=calculated_at,
                        )
                    )
                continue

            order = orders[order_id]
            contracted = int(order["contracted_rate_usd_cents"])
            tolerance = calculate_billing_tolerance_cents(contracted)
            tier = order["customer_tier"]
            is_cancelled = order["status"] == "CANCELLED"

            duplicates, allocations, subtotal, part_ids = _allocate_billing(inv_list, contracted, tolerance)
            for inv in inv_list:
                carrier = inv["carrier"]
                if UNKNOWN_CARRIER not in (carrier, order["carrier"]) and carrier != order["carrier"]:
                    exceptions.append(_make_exception(
                        exception_id=f"EXC-CARRIER-{inv['invoice_id']}",
                        exception_type=EXCEPTION_ORPHAN_CONFLICT, sub_type="CARRIER_MISMATCH",
                        severity="MEDIUM", order_id=order_id, carrier=carrier, customer_tier=tier,
                        invoice_id=inv["invoice_id"], exposure_type="review_required",
                        event_timestamp=inv["invoice_date"],
                        summary=f"Invoice {inv['invoice_id']} from {carrier} differs from ERP carrier {order['carrier']}.",
                        evidence={"invoice_carrier": carrier, "erp_carrier": order["carrier"]},
                        calculated_at=calculated_at,
                    ))
                amt = int(inv["amount_usd_cents"])
                if is_cancelled:
                    exceptions.append(
                        _make_exception(
                            exception_id=f"EXC-BILL-CANC-{inv['invoice_id']}",
                            exception_type=EXCEPTION_BILLING_OVERCHARGE,
                            sub_type="OVERCHARGE_CANCELLED",
                            severity=_severity_from_cents(amt),
                            order_id=order_id,
                            carrier=carrier,
                            customer_tier=tier,
                            invoice_id=inv["invoice_id"],
                            exposure_type="confirmed",
                            confirmed_cents=amt,
                            contracted_usd_cents=contracted,
                            invoiced_usd_cents=amt,
                            event_timestamp=inv["invoice_date"],
                            promised_delivery_at=order["promised_delivery_at"],
                            summary=(
                                f"Invoice {inv['invoice_id']} ({carrier}) billed {format_usd(amt)} "
                                f"for CANCELLED order {order_id}."
                            ),
                            evidence={
                                "customer_name": order["customer_name"],
                                "erp_status": order["status"],
                                "invoice_orig_currency": inv["orig_currency"],
                                "invoice_orig_cents": inv["amount_orig_cents"],
                                "invoice_date": inv["invoice_date"],
                            },
                            calculated_at=calculated_at,
                        )
                    )
                elif inv["invoice_id"] in duplicates:
                    first_inv = duplicates[inv["invoice_id"]]
                    exceptions.append(
                        _make_exception(
                            exception_id=f"EXC-BILL-DUP-{inv['invoice_id']}",
                            exception_type=EXCEPTION_BILLING_OVERCHARGE,
                            sub_type="OVERCHARGE_DUPLICATE",
                            severity=_severity_from_cents(amt),
                            order_id=order_id,
                            carrier=carrier,
                            customer_tier=tier,
                            invoice_id=inv["invoice_id"],
                            exposure_type="confirmed",
                            confirmed_cents=amt,
                            contracted_usd_cents=contracted,
                            invoiced_usd_cents=amt,
                            event_timestamp=inv["invoice_date"],
                            promised_delivery_at=order["promised_delivery_at"],
                            summary=(
                                f"Duplicate invoice {inv['invoice_id']} ({carrier}) double-billed "
                                f"order {order_id} for {format_usd(amt)} (already billed by "
                                f"{first_inv['invoice_id']})."
                            ),
                            evidence={
                                "customer_name": order["customer_name"],
                                "primary_invoice_id": first_inv["invoice_id"],
                                "primary_invoice_date": first_inv["invoice_date"],
                                "duplicate_invoice_id": inv["invoice_id"],
                                "duplicate_invoice_date": inv["invoice_date"],
                                "invoice_orig_currency": inv["orig_currency"],
                                "invoice_orig_cents": inv["amount_orig_cents"],
                            },
                            calculated_at=calculated_at,
                        )
                    )
                elif allocations[inv["invoice_id"]]:
                    overcharge = allocations[inv["invoice_id"]]
                    exceptions.append(
                        _make_exception(
                            exception_id=f"EXC-BILL-RATE-{inv['invoice_id']}",
                            exception_type=EXCEPTION_BILLING_OVERCHARGE,
                            sub_type="OVERCHARGE_RATE",
                            severity=_severity_from_cents(overcharge),
                            order_id=order_id,
                            carrier=carrier,
                            customer_tier=tier,
                            invoice_id=inv["invoice_id"],
                            exposure_type="confirmed",
                            confirmed_cents=overcharge,
                            contracted_usd_cents=contracted,
                            invoiced_usd_cents=amt,
                            event_timestamp=inv["invoice_date"],
                            promised_delivery_at=order["promised_delivery_at"],
                            summary=(
                                f"Invoice {inv['invoice_id']} ({carrier}) overcharged order {order_id} "
                                f"by {format_usd(overcharge)} (combined {format_usd(subtotal)} vs contracted "
                                f"{format_usd(contracted)}, tolerance {format_usd(tolerance)})."
                            ),
                            evidence={
                                "customer_name": order["customer_name"],
                                "tolerance_cents": tolerance,
                                "variance_cents": overcharge,
                                "component_invoice_ids": part_ids,
                                "combined_cents": subtotal,
                                "order_excess_cents": subtotal - contracted,
                                "invoice_orig_currency": inv["orig_currency"],
                                "invoice_orig_cents": inv["amount_orig_cents"],
                                "order_orig_currency": order["orig_currency"],
                                "order_orig_cents": order["contracted_rate_orig_cents"],
                                "invoice_date": inv["invoice_date"],
                            },
                            calculated_at=calculated_at,
                        )
                    )

        # A refund request is unverified. Do not add it to SLA exposure or freight.
        for claim in conn.execute("SELECT * FROM customer_refund_claims"):
            order = orders.get(claim["order_id"])
            if order and (not claim["customer_id"] or claim["customer_id"] == order["customer_id"]):
                continue
            exceptions.append(_make_exception(
                exception_id=f"EXC-REFUND-{claim['claim_id']}",
                exception_type=EXCEPTION_ORPHAN_CONFLICT, sub_type="REFUND_REFERENCE_CONFLICT",
                severity="MEDIUM", order_id=claim["order_id"],
                carrier=order["carrier"] if order else UNKNOWN_CARRIER,
                customer_tier=order["customer_tier"] if order else None,
                exposure_type="review_required", event_timestamp=claim["claim_date"],
                summary=f"Refund claim {claim['claim_id']} has no matching ERP order/customer.",
                evidence=dict(claim), calculated_at=calculated_at,
            ))

        # 3) Orphan tracking events
        for ev in all_tracking:
            if ev["order_id"] not in orders:
                # Keep the original workflow ID stable if another carrier later reuses it.
                orphan_id = f"EXC-ORPH-TRK-{ev['event_id']}"
                if not ev["first_use"]:
                    orphan_id = f"EXC-ORPH-CARRIER-{len(ev['carrier'])}:{ev['carrier']}{ev['event_id']}"
                exceptions.append(
                    _make_exception(
                        exception_id=orphan_id,
                        exception_type=EXCEPTION_ORPHAN_CONFLICT,
                        sub_type="ORPHAN_TRACKING",
                        severity="LOW",
                        order_id=ev["order_id"],
                        carrier=ev["carrier"],
                        customer_tier=None,
                        event_id=ev["event_id"],
                        exposure_type="review_required",
                        event_timestamp=ev["event_timestamp"],
                        summary=(
                            f"Orphan tracking event {ev['event_id']} ({ev['carrier']}) references "
                            f"unknown order {ev['order_id']} ({ev['event_status']} at {ev['event_timestamp']})."
                        ),
                        evidence={
                            "event_id": ev["event_id"],
                            "unknown_order_id": ev["order_id"],
                            "event_status": ev["event_status"],
                            "location": ev["location"],
                            "event_timestamp": ev["event_timestamp"],
                        },
                        calculated_at=calculated_at,
                    )
                )

        # 4) Prevent double-counting between overlapping SLA & Stalled exceptions
        _apply_operational_deduplication(exceptions)
        for exc in exceptions:
            evidence = json.loads(exc["evidence_json"])
            order = orders.get(exc["order_id"])
            if order:
                evidence.update(order_orig_currency=order["orig_currency"],
                                order_orig_cents=order["contracted_rate_orig_cents"],
                                order_fx=str(FX_RATES_TO_USD[order["orig_currency"]]))
            if exc["invoice_id"]:
                invoice = invoice_index[exc["invoice_id"]]
                evidence.update(invoice_orig_currency=invoice["orig_currency"],
                                invoice_orig_cents=invoice["amount_orig_cents"],
                                invoice_fx=str(FX_RATES_TO_USD[invoice["orig_currency"]]))
            exc["evidence_json"] = json.dumps(evidence, sort_keys=True)

        # Replace exceptions atomically so re-running reconciliation is idempotent
        conn.execute("DELETE FROM exceptions")
        conn.executemany(
            """
            INSERT INTO exceptions (
                exception_id, exception_type, sub_type, severity, order_id,
                carrier, customer_tier, invoice_id, event_id, exposure_type,
                confirmed_cents, estimated_cents, dedup_confirmed_cents,
                dedup_estimated_cents, dedup_note, contracted_usd_cents,
                invoiced_usd_cents, event_timestamp, promised_delivery_at,
                summary, evidence_json, calculated_at
            ) VALUES (
                :exception_id, :exception_type, :sub_type, :severity, :order_id,
                :carrier, :customer_tier, :invoice_id, :event_id, :exposure_type,
                :confirmed_cents, :estimated_cents, :dedup_confirmed_cents,
                :dedup_estimated_cents, :dedup_note, :contracted_usd_cents,
                :invoiced_usd_cents, :event_timestamp, :promised_delivery_at,
                :summary, :evidence_json, :calculated_at
            )
            """,
            exceptions,
        )
        conn.execute("PRAGMA user_version = 1")
        if not isinstance(db_path, sqlite3.Connection):
            conn.commit()

    return get_reconciliation_summary(db_path)


def _build_exception_where(
    carrier: str | None = None,
    customer_tier: str | None = None,
    exception_type: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if carrier and carrier != "All":
        clauses.append("carrier = ?")
        params.append(carrier)
    if customer_tier and customer_tier != "All":
        clauses.append("customer_tier = ?")
        params.append(customer_tier)
    if exception_type and exception_type != "All":
        clauses.append("exception_type = ?")
        params.append(exception_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def get_reconciliation_summary(
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    carrier: str | None = None,
    customer_tier: str | None = None,
    exception_type: str | None = None,
) -> dict[str, Any]:
    """Aggregate the same deduplicated exception rows used by the dashboard ledger."""
    where, params = _build_exception_where(carrier, customer_tier, exception_type)
    orders_where, orders_params = _build_exception_where(carrier, customer_tier)
    with get_connection(db_path) as conn:
        totals_row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS exception_count,
                COALESCE(SUM(confirmed_cents), 0) AS gross_confirmed_cents,
                COALESCE(SUM(estimated_cents), 0) AS gross_estimated_cents,
                COALESCE(SUM(dedup_confirmed_cents), 0) AS confirmed_cents,
                COALESCE(SUM(dedup_estimated_cents), 0) AS estimated_cents,
                COALESCE(SUM(paid_cents), 0) AS verified_cents,
                COALESCE(SUM(eligible_cents), 0) AS potential_recovery_cents,
                COALESCE(SUM(CASE WHEN sub_type='ORPHAN_INVOICE' THEN dedup_estimated_cents END),0)
                    AS unverified_invoice_cents
            FROM financial_ledger {where}
            """, params
        ).fetchone()

        by_type = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT
                    exception_type,
                    COUNT(*) AS exception_count,
                    COALESCE(SUM(confirmed_cents), 0) AS gross_confirmed_cents,
                    COALESCE(SUM(estimated_cents), 0) AS gross_estimated_cents,
                    COALESCE(SUM(dedup_confirmed_cents), 0) AS dedup_confirmed_cents,
                    COALESCE(SUM(dedup_estimated_cents), 0) AS dedup_estimated_cents,
                    COALESCE(SUM(dedup_confirmed_cents + dedup_estimated_cents), 0) AS dedup_total_cents
                FROM exceptions {where}
                GROUP BY exception_type
                ORDER BY dedup_total_cents DESC, exception_count DESC
                """, params
            ).fetchall()
        ]

        by_carrier = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT
                    carrier,
                    COUNT(*) AS exception_count,
                    COALESCE(SUM(confirmed_cents), 0) AS gross_confirmed_cents,
                    COALESCE(SUM(estimated_cents), 0) AS gross_estimated_cents,
                    COALESCE(SUM(dedup_confirmed_cents), 0) AS dedup_confirmed_cents,
                    COALESCE(SUM(dedup_estimated_cents), 0) AS dedup_estimated_cents,
                    COALESCE(SUM(dedup_confirmed_cents + dedup_estimated_cents), 0) AS dedup_total_cents
                FROM exceptions {where}
                GROUP BY carrier
                ORDER BY dedup_total_cents DESC, exception_count DESC
                """, params
            ).fetchall()
        ]

        # Ranked top-3 corrective actions grouped by (carrier, exception_type) using dedup totals
        top_actions = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT
                    carrier,
                    exception_type,
                    COUNT(*) AS exception_count,
                    COALESCE(SUM(eligible_cents), 0) AS confirmed_cents,
                    COALESCE(SUM(dedup_estimated_cents), 0) AS estimated_cents,
                    COALESCE(SUM(eligible_cents + dedup_estimated_cents), 0) AS total_cents
                FROM (SELECT * FROM financial_ledger
                      WHERE state != 'RESOLVED' AND eligible_cents + dedup_estimated_cents > 0)
                {where}
                GROUP BY carrier, exception_type
                HAVING total_cents > 0
                ORDER BY total_cents DESC, confirmed_cents DESC, exception_count DESC
                LIMIT 3
                """, params
            ).fetchall()
        ]

        action_templates = {
            EXCEPTION_BILLING_OVERCHARGE: "Audit and dispute invalid, duplicate, and over-contract invoices with {carrier} AP team.",
            EXCEPTION_SLA_BREACH: "Claim SLA service credits and run lane performance review with {carrier} account manager.",
            EXCEPTION_STALLED_SHIPMENT: "Escalate stalled active shipments with {carrier} dispatch and notify affected customers.",
            EXCEPTION_ORPHAN_CONFLICT: "Hold payment on unverified orphan invoices from {carrier} until ERP order references are matched.",
        }
        for rank, action in enumerate(top_actions, start=1):
            action["rank"] = rank
            action["recommended_action"] = action_templates[action["exception_type"]].format(
                carrier=action["carrier"]
            )

        sla_row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS eligible_orders,
                SUM(CASE WHEN EXISTS (
                    SELECT 1 FROM exceptions e
                    WHERE e.order_id = o.order_id
                      AND e.exception_type = 'SLA_BREACH'
                      AND e.sub_type = 'LATE_DELIVERY'
                ) THEN 1 ELSE 0 END) AS confirmed_breaches,
                SUM(CASE WHEN EXISTS (
                    SELECT 1 FROM exceptions e
                    WHERE e.order_id = o.order_id
                      AND e.exception_type = 'SLA_BREACH'
                ) THEN 1 ELSE 0 END) AS total_breaches
            FROM (SELECT * FROM erp_orders {orders_where}) o
            WHERE o.status != 'CANCELLED' AND o.promised_delivery_at IS NOT NULL
            """, orders_params
        ).fetchone()

        quarantine_count = conn.execute("SELECT COUNT(*) FROM quarantine_records").fetchone()[0]

    gross_total = int(totals_row["gross_confirmed_cents"]) + int(totals_row["gross_estimated_cents"])
    dedup_confirmed = int(totals_row["confirmed_cents"])
    dedup_estimated = int(totals_row["estimated_cents"])
    dedup_total = dedup_confirmed + dedup_estimated
    eligible = int(sla_row["eligible_orders"] or 0)
    confirmed_breaches = int(sla_row["confirmed_breaches"] or 0)
    total_breaches = int(sla_row["total_breaches"] or 0)

    if exception_type not in (None, "All", EXCEPTION_SLA_BREACH):
        confirmed_breaches = total_breaches = 0

    return {
        "exception_count": int(totals_row["exception_count"]),
        "gross_total_cents": gross_total,
        "verified_cents": totals_row["verified_cents"],
        "potential_recovery_cents": totals_row["potential_recovery_cents"],
        "unverified_invoice_cents": totals_row["unverified_invoice_cents"],
        "outstanding_cents": dedup_total - totals_row["verified_cents"],
        "overlap_removed_cents": gross_total - dedup_total,
        "confirmed_cents": dedup_confirmed,
        "estimated_cents": dedup_estimated,
        "total_at_risk_cents": dedup_total,
        "sla_eligible_orders": eligible,
        "confirmed_sla_breaches": confirmed_breaches,
        "total_sla_breaches": total_breaches,
        "confirmed_sla_breach_rate_pct": round((confirmed_breaches / eligible) * 100, 2) if eligible else 0.0,
        "total_sla_breach_rate_pct": round((total_breaches / eligible) * 100, 2) if eligible else 0.0,
        "quarantined_records": int(quarantine_count),
        "by_exception_type": by_type,
        "by_carrier": by_carrier,
        "top_actions": top_actions,
    }
