"""Clean backend query interface for the future SwiftSync Streamlit dashboard.

Keeping SQL queries and filtering logic in this module lets the frontend stay
thin, readable, and decoupled from database internals.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from src.config import DEFAULT_DB_PATH, ERP_RAW_FILE, INVOICES_RAW_FILE, REPORTING_DATE_ISO, TRACKING_RAW_FILE
from src.database import get_connection, init_db
from src.diagnosis import generate_diagnosis_bundle
from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.money import format_usd
from src.reconciliation import get_reconciliation_summary, run_reconciliation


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


def get_filter_options(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, list[str]]:
    """Return distinct carrier, customer tier, and exception type values for UI filters."""
    with get_connection(db_path) as conn:
        carriers = [
            r[0]
            for r in conn.execute("SELECT DISTINCT carrier FROM exceptions ORDER BY carrier").fetchall()
            if r[0]
        ]
        tiers = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT customer_tier FROM exceptions WHERE customer_tier IS NOT NULL ORDER BY customer_tier"
            ).fetchall()
        ]
        exc_types = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT exception_type FROM exceptions ORDER BY exception_type"
            ).fetchall()
        ]
    return {
        "carriers": carriers,
        "customer_tiers": tiers,
        "exception_types": exc_types,
    }


def get_kpi_summary(
    db_path: Path | str = DEFAULT_DB_PATH,
    carrier: str | None = None,
    customer_tier: str | None = None,
    exception_type: str | None = None,
) -> dict[str, Any]:
    """Return dashboard KPIs (supports optional carrier, tier, and exception filters)."""
    where, params = _build_exception_where(carrier, customer_tier, exception_type)
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS exception_count,
                COALESCE(SUM(dedup_confirmed_cents), 0) AS confirmed_cents,
                COALESCE(SUM(dedup_estimated_cents), 0) AS estimated_cents,
                COALESCE(SUM(CASE WHEN exception_type = 'BILLING_OVERCHARGE' THEN confirmed_cents ELSE 0 END), 0) AS billing_overcharges_cents,
                COALESCE(SUM(CASE WHEN exception_type = 'BILLING_OVERCHARGE' THEN 1 ELSE 0 END), 0) AS billing_overcharges_count,
                COALESCE(SUM(CASE WHEN exception_type = 'SLA_BREACH' THEN 1 ELSE 0 END), 0) AS sla_breach_count
            FROM exceptions
            {where}
            """,
            params,
        ).fetchone()

        # Filtered SLA denominator uses matching ERP orders
        ord_clauses = ["status != 'CANCELLED'", "promised_delivery_at IS NOT NULL"]
        ord_params: list[Any] = []
        if carrier and carrier != "All":
            ord_clauses.append("carrier = ?")
            ord_params.append(carrier)
        if customer_tier and customer_tier != "All":
            ord_clauses.append("customer_tier = ?")
            ord_params.append(customer_tier)
        ord_where = " AND ".join(ord_clauses)
        eligible = int(
            conn.execute(f"SELECT COUNT(*) FROM erp_orders WHERE {ord_where}", ord_params).fetchone()[0]
        )

        quarantine_count = int(conn.execute("SELECT COUNT(*) FROM quarantine_records").fetchone()[0])

    confirmed = int(row["confirmed_cents"])
    estimated = int(row["estimated_cents"])
    sla_count = int(row["sla_breach_count"])
    return {
        "total_at_risk_cents": confirmed + estimated,
        "confirmed_cents": confirmed,
        "estimated_cents": estimated,
        "exception_count": int(row["exception_count"]),
        "billing_overcharges_cents": int(row["billing_overcharges_cents"]),
        "billing_overcharges_count": int(row["billing_overcharges_count"]),
        "sla_breach_count": sla_count,
        "sla_eligible_orders": eligible,
        "sla_breach_rate_pct": round((sla_count / eligible) * 100, 2) if eligible else 0.0,
        "quarantined_records": quarantine_count,
    }


def get_exceptions(
    db_path: Path | str = DEFAULT_DB_PATH,
    carrier: str | None = None,
    customer_tier: str | None = None,
    exception_type: str | None = None,
) -> list[dict[str, Any]]:
    """Return filtered exceptions sorted by deduplicated financial exposure descending."""
    where, params = _build_exception_where(carrier, customer_tier, exception_type)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT *
            FROM exceptions
            {where}
            ORDER BY (dedup_confirmed_cents + dedup_estimated_cents) DESC,
                     dedup_confirmed_cents DESC,
                     exception_id ASC
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def get_exception_detail(
    exception_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    """Return one exception alongside its related ERP order, tracking events, and invoices."""
    with get_connection(db_path) as conn:
        exc_row = conn.execute(
            "SELECT * FROM exceptions WHERE exception_id = ?",
            (exception_id,),
        ).fetchone()
        if not exc_row:
            return None

        exc = dict(exc_row)
        exc["evidence"] = json.loads(exc["evidence_json"])
        order_id = exc["order_id"]

        erp_order = None
        tracking_events: list[dict[str, Any]] = []
        invoices: list[dict[str, Any]] = []

        if order_id:
            ord_row = conn.execute(
                "SELECT * FROM erp_orders WHERE order_id = ?",
                (order_id,),
            ).fetchone()
            if ord_row:
                erp_order = dict(ord_row)

            tracking_events = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM tracking_events
                    WHERE order_id = ?
                    ORDER BY event_timestamp ASC, event_id ASC
                    """,
                    (order_id,),
                ).fetchall()
            ]
            invoices = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM carrier_invoices
                    WHERE order_id = ?
                    ORDER BY invoice_date ASC, invoice_id ASC
                    """,
                    (order_id,),
                ).fetchall()
            ]

    return {
        "exception": exc,
        "erp_order": erp_order,
        "tracking_events": tracking_events,
        "invoices": invoices,
    }


def get_exposure_by_carrier(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return financial exposure rolled up by carrier."""
    return get_reconciliation_summary(db_path)["by_carrier"]


def get_exposure_by_type(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return financial exposure rolled up by exception category."""
    return get_reconciliation_summary(db_path)["by_exception_type"]


def get_top_actions(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return the three highest-value corrective actions."""
    return get_reconciliation_summary(db_path)["top_actions"]


def get_quarantine_records(
    db_path: Path | str = DEFAULT_DB_PATH,
    source_system: str | None = None,
) -> list[dict[str, Any]]:
    """Return quarantined malformed records with exact error reasons and original payloads."""
    with get_connection(db_path) as conn:
        if source_system and source_system != "All":
            rows = conn.execute(
                """
                SELECT * FROM quarantine_records
                WHERE source_system = ?
                ORDER BY quarantine_id ASC
                """,
                (source_system,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM quarantine_records ORDER BY quarantine_id ASC"
            ).fetchall()
    return [dict(r) for r in rows]


def get_ingestion_history(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return ingestion audit logs from ingestion_runs table."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM ingestion_runs ORDER BY run_id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_table_counts(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    """Return row counts for core SQLite tables."""
    tables = ("erp_orders", "tracking_events", "carrier_invoices", "quarantine_records", "exceptions")
    counts: dict[str, int] = {}
    with get_connection(db_path) as conn:
        for table in tables:
            counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return counts


def get_diagnoses_and_comms(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return top-3 plain-English diagnoses, carrier dispute notice, and customer update."""
    return generate_diagnosis_bundle(db_path)


def ensure_demo_database(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Auto-initialize raw synthetic files and SQLite DB for zero-config deployment."""
    path = Path(db_path)
    init_db(path)
    with get_connection(path) as conn:
        order_count = int(conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0])
    if order_count == 0:
        if not (ERP_RAW_FILE.exists() and TRACKING_RAW_FILE.exists() and INVOICES_RAW_FILE.exists()):
            generate_datasets()
        ingest_all(db_path=path)
        run_reconciliation(db_path=path)


def get_data_health_summary(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return source data quality health metrics for Overview and Data Integrity."""
    with get_connection(db_path) as conn:
        erp_total = int(conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0])
        trk_total = int(conn.execute("SELECT COUNT(*) FROM tracking_events").fetchone()[0])
        inv_total = int(conn.execute("SELECT COUNT(*) FROM carrier_invoices").fetchone()[0])
        flagged_erp = int(conn.execute("SELECT COUNT(*) FROM erp_orders WHERE data_quality_flags != ''").fetchone()[0])
        flagged_trk = int(conn.execute("SELECT COUNT(*) FROM tracking_events WHERE data_quality_flags != ''").fetchone()[0])
        flagged_inv = int(conn.execute("SELECT COUNT(*) FROM carrier_invoices WHERE data_quality_flags != ''").fetchone()[0])
        q_by_source = {
            r["source_system"]: int(r["c"])
            for r in conn.execute(
                "SELECT source_system, COUNT(*) AS c FROM quarantine_records GROUP BY source_system"
            ).fetchall()
        }
        orphan_trk = int(
            conn.execute(
                "SELECT COUNT(*) FROM exceptions WHERE sub_type = 'ORPHAN_TRACKING'"
            ).fetchone()[0]
        )
        orphan_inv = int(
            conn.execute(
                "SELECT COUNT(*) FROM exceptions WHERE sub_type = 'ORPHAN_INVOICE'"
            ).fetchone()[0]
        )
        status_conflicts = int(
            conn.execute(
                "SELECT COUNT(*) FROM exceptions WHERE sub_type = 'STATUS_CONFLICT'"
            ).fetchone()[0]
        )
    q_total = sum(q_by_source.values())
    total_loaded = erp_total + trk_total + inv_total
    quality_score = round((total_loaded / (total_loaded + q_total)) * 100, 1) if (total_loaded + q_total) else 100.0
    return {
        "reporting_date": REPORTING_DATE_ISO,
        "erp_orders": erp_total,
        "tracking_events": trk_total,
        "carrier_invoices": inv_total,
        "flagged_erp": flagged_erp,
        "flagged_tracking": flagged_trk,
        "flagged_invoices": flagged_inv,
        "quarantined_total": q_total,
        "quarantined_by_source": q_by_source,
        "orphan_tracking": orphan_trk,
        "orphan_invoices": orphan_inv,
        "status_conflicts": status_conflicts,
        "valid_ingestion_rate_pct": quality_score,
    }


def search_shipments(
    query: str = "",
    db_path: Path | str = DEFAULT_DB_PATH,
    carrier: str | None = None,
    customer_tier: str | None = None,
    exception_type: str | None = None,
) -> list[dict[str, Any]]:
    """Search orders, orphan invoice IDs, or orphan tracking references.

    Optionally filters by carrier, customer_tier, and exception_type so KPI
    redirects from Overview land on the exact matching evidence set.
    """
    q = query.strip().lower()
    allowed_order_ids: set[str] | None = None
    if exception_type and exception_type != "All":
        exc_matches = get_exceptions(
            db_path=db_path,
            carrier=carrier,
            customer_tier=customer_tier,
            exception_type=exception_type,
        )
        allowed_order_ids = {e["order_id"] for e in exc_matches if e["order_id"]}

    with get_connection(db_path) as conn:
        order_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    o.order_id,
                    o.customer_name,
                    o.customer_tier,
                    o.carrier,
                    o.status,
                    o.contracted_rate_usd_cents,
                    COALESCE((SELECT COUNT(*) FROM exceptions e WHERE e.order_id = o.order_id), 0) AS exception_count,
                    COALESCE((SELECT SUM(e.dedup_confirmed_cents + e.dedup_estimated_cents) FROM exceptions e WHERE e.order_id = o.order_id), 0) AS exposure_cents,
                    GROUP_CONCAT(DISTINCT i.invoice_id) AS invoice_ids
                FROM erp_orders o
                LEFT JOIN carrier_invoices i ON i.order_id = o.order_id
                GROUP BY o.order_id
                ORDER BY exposure_cents DESC, exception_count DESC, o.order_id ASC
                """
            ).fetchall()
        ]
        orphan_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    e.order_id,
                    'Unknown (Orphan)' AS customer_name,
                    NULL AS customer_tier,
                    e.carrier,
                    'ORPHAN' AS status,
                    NULL AS contracted_rate_usd_cents,
                    COUNT(*) AS exception_count,
                    SUM(e.dedup_confirmed_cents + e.dedup_estimated_cents) AS exposure_cents,
                    GROUP_CONCAT(DISTINCT e.invoice_id) AS invoice_ids
                FROM exceptions e
                WHERE e.order_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM erp_orders o WHERE o.order_id = e.order_id)
                GROUP BY e.order_id, e.carrier
                ORDER BY exposure_cents DESC, e.order_id ASC
                """
            ).fetchall()
        ]

    combined = order_rows + orphan_rows
    results: list[dict[str, Any]] = []
    for item in combined:
        if carrier and carrier != "All" and item["carrier"] != carrier:
            continue
        if customer_tier and customer_tier != "All" and item.get("customer_tier") != customer_tier:
            continue
        if allowed_order_ids is not None and item["order_id"] not in allowed_order_ids:
            continue
        if q:
            hay = " ".join([
                str(item.get("order_id") or ""),
                str(item.get("invoice_ids") or ""),
                str(item.get("carrier") or ""),
                str(item.get("customer_name") or ""),
            ]).lower()
            if q not in hay:
                continue
        results.append(item)
    return results


def get_order_dna(order_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Return full Shipment DNA record for any ERP or orphan order_id."""
    with get_connection(db_path) as conn:
        ord_row = conn.execute("SELECT * FROM erp_orders WHERE order_id = ?", (order_id,)).fetchone()
        erp_order = dict(ord_row) if ord_row else None

        tracking_events = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM tracking_events
                WHERE order_id = ?
                ORDER BY event_timestamp ASC, event_id ASC
                """,
                (order_id,),
            ).fetchall()
        ]
        invoices = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM carrier_invoices
                WHERE order_id = ?
                ORDER BY invoice_date ASC, invoice_id ASC
                """,
                (order_id,),
            ).fetchall()
        ]
        exceptions = []
        for r in conn.execute(
            """
            SELECT * FROM exceptions
            WHERE order_id = ?
            ORDER BY (dedup_confirmed_cents + dedup_estimated_cents) DESC, exception_id ASC
            """,
            (order_id,),
        ).fetchall():
            item = dict(r)
            item["evidence"] = json.loads(item["evidence_json"])
            exceptions.append(item)

    if erp_order is None and not tracking_events and not invoices and not exceptions:
        return None

    contracted = int(erp_order["contracted_rate_usd_cents"]) if erp_order else None
    total_invoiced = sum(int(i["amount_usd_cents"]) for i in invoices)
    delivered_events = [e for e in tracking_events if e["event_status"] == "DELIVERED"]
    actual_delivery = delivered_events[0]["event_timestamp"] if delivered_events else None

    confirmed_cents = sum(int(e["dedup_confirmed_cents"]) for e in exceptions)
    estimated_cents = sum(int(e["dedup_estimated_cents"]) for e in exceptions)
    gross_cents = sum(int(e["confirmed_cents"]) + int(e["estimated_cents"]) for e in exceptions)

    return {
        "order_id": order_id,
        "is_orphan": erp_order is None,
        "erp_order": erp_order,
        "tracking_events": tracking_events,
        "invoices": invoices,
        "exceptions": exceptions,
        "contracted_usd_cents": contracted,
        "total_invoiced_usd_cents": total_invoiced,
        "billing_delta_usd_cents": (total_invoiced - contracted) if contracted is not None else None,
        "actual_delivery_at": actual_delivery,
        "promised_delivery_at": erp_order["promised_delivery_at"] if erp_order else None,
        "confirmed_cents": confirmed_cents,
        "estimated_cents": estimated_cents,
        "gross_cents": gross_cents,
    }


def _rule_and_formula_for_exception(exc: dict[str, Any]) -> tuple[str, str, str]:
    sub = exc["sub_type"]
    ev = exc.get("evidence", {})
    if sub == "OVERCHARGE_RATE":
        return (
            "Rate overcharge beyond max(2%, $5.00) tolerance",
            f"{format_usd(exc['invoiced_usd_cents'])} - {format_usd(exc['contracted_usd_cents'])} = {format_usd(exc['confirmed_cents'])}",
            f"Dispute {format_usd(exc['confirmed_cents'])} with {exc['carrier']} and hold excess payment.",
        )
    if sub == "OVERCHARGE_DUPLICATE":
        return (
            "Second+ distinct invoice_id billing the same order_id",
            f"Full duplicate invoice amount = {format_usd(exc['confirmed_cents'])} (primary: {ev.get('primary_invoice_id', 'N/A')})",
            f"Reject duplicate invoice {exc.get('invoice_id')} and request credit memo.",
        )
    if sub == "OVERCHARGE_CANCELLED":
        return (
            "Invoice billed against ERP order with status = CANCELLED",
            f"Full invalid invoice amount = {format_usd(exc['confirmed_cents'])}",
            f"Contest full invoice {exc.get('invoice_id')} and confirm cancellation log.",
        )
    if sub == "LATE_DELIVERY":
        return (
            f"{exc.get('customer_tier', 'Standard')} SLA breach (0-minute grace period, tier cap applied)",
            f"min(contract * {ev.get('penalty_pct', 'N/A')}, cap {ev.get('penalty_cap_usd', 'N/A')}) = {format_usd(exc['confirmed_cents'])}",
            f"File SLA credit claim with {exc['carrier']} and send proactive customer notice.",
        )
    if sub == "OVERDUE_UNDELIVERED":
        return (
            f"{exc.get('customer_tier', 'Standard')} order past promised_delivery_at at reporting date",
            f"Estimated min(contract * {ev.get('penalty_pct', 'N/A')}, cap {ev.get('penalty_cap_usd', 'N/A')}) = {format_usd(exc['estimated_cents'])}",
            f"Escalate live delivery ETA with {exc['carrier']} dispatch.",
        )
    if sub in ("NO_RECENT_SCAN", "NO_TRACKING_EVENTS"):
        return (
            "Active order without tracking update for >48 hours",
            f"contract * 10% estimated risk = {format_usd(exc['estimated_cents'])}",
            f"Open trace ticket with {exc['carrier']} dispatch and monitor customer SLA.",
        )
    if sub == "ORPHAN_INVOICE":
        return (
            "Carrier invoice references order_id absent from ERP",
            f"Unverified invoice amount = {format_usd(exc['estimated_cents'])}",
            f"Hold payment pending valid PO/order reference from {exc['carrier']}.",
        )
    if sub == "ORPHAN_TRACKING":
        return (
            "Tracking event references order_id absent from ERP",
            "$0.00 direct financial exposure (no contract on file)",
            "Verify shipment reference against warehouse outbound manifest.",
        )
    return (
        "Contradictory shipment status between ERP and tracking",
        "$0.00 direct penalty assigned to avoid double-counting",
        "Reconcile ERP status against carrier proof-of-delivery scan.",
    )


def export_order_evidence_formats(dna: dict[str, Any]) -> dict[str, str]:
    """Generate JSON, CSV, and Markdown evidence packages for a Shipment DNA view."""
    json_str = json.dumps(dna, indent=2, default=str)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "exception_id", "exception_type", "sub_type", "carrier", "order_id",
        "invoice_id", "event_id", "exposure_type", "dedup_confirmed_usd",
        "dedup_estimated_usd", "applied_rule", "formula", "recommended_action",
    ])
    for exc in dna["exceptions"]:
        rule, formula, action = _rule_and_formula_for_exception(exc)
        writer.writerow([
            exc["exception_id"], exc["exception_type"], exc["sub_type"], exc["carrier"],
            exc["order_id"], exc["invoice_id"] or "", exc["event_id"] or "",
            exc["exposure_type"], format_usd(exc["dedup_confirmed_cents"]),
            format_usd(exc["dedup_estimated_cents"]), rule, formula, action,
        ])
    csv_str = buf.getvalue()

    lines = [
        f"# SwiftSync Evidence Package — {dna['order_id']}",
        "",
        f"- **Orphan Record:** {'Yes' if dna['is_orphan'] else 'No'}",
        f"- **Contracted (USD):** {format_usd(dna['contracted_usd_cents']) if dna['contracted_usd_cents'] is not None else 'N/A'}",
        f"- **Total Invoiced (USD):** {format_usd(dna['total_invoiced_usd_cents'])}",
        f"- **Promised Delivery:** {dna['promised_delivery_at'] or 'N/A'}",
        f"- **Actual Delivery:** {dna['actual_delivery_at'] or 'Not delivered'}",
        f"- **Dedup Confirmed Exposure:** {format_usd(dna['confirmed_cents'])}",
        f"- **Dedup Estimated Exposure:** {format_usd(dna['estimated_cents'])}",
        "",
        "## Exceptions & Evidence Passports",
        "",
    ]
    for exc in dna["exceptions"]:
        rule, formula, action = _rule_and_formula_for_exception(exc)
        lines.extend([
            f"### {exc['exception_id']} ({exc['exception_type']} / {exc['sub_type']})",
            f"- **Applied Rule:** {rule}",
            f"- **Calculation:** {formula}",
            f"- **Uncertainty:** {'Confirmed discrepancy' if exc['exposure_type'] == 'confirmed' else exc['exposure_type']}",
            f"- **Recommended Action:** {action}",
            "",
        ])
    md_str = "\n".join(lines)
    return {"json": json_str, "csv": csv_str, "md": md_str}
