"""Tests for reconciliation rules across all four mandatory exception categories."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from src.config import UNKNOWN_CARRIER
from src.database import get_connection
from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.reconciliation import run_reconciliation


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_full_dataset_detects_all_four_categories_and_subtypes(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "full.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    run_reconciliation(db_path=db_path)

    with get_connection(db_path) as conn:
        types = {r[0] for r in conn.execute("SELECT DISTINCT exception_type FROM exceptions").fetchall()}
        sub_types = {r[0] for r in conn.execute("SELECT DISTINCT sub_type FROM exceptions").fetchall()}
        unknown_orders = conn.execute(
            "SELECT COUNT(*) FROM erp_orders WHERE carrier = ?",
            (UNKNOWN_CARRIER,),
        ).fetchone()[0]

    assert types == {"SLA_BREACH", "BILLING_OVERCHARGE", "STALLED_SHIPMENT", "ORPHAN_CONFLICT"}
    assert {
        "LATE_DELIVERY",
        "OVERDUE_UNDELIVERED",
        "OVERCHARGE_RATE",
        "OVERCHARGE_DUPLICATE",
        "OVERCHARGE_CANCELLED",
        "NO_RECENT_SCAN",
        "NO_TRACKING_EVENTS",
        "ORPHAN_TRACKING",
        "ORPHAN_INVOICE",
        "STATUS_CONFLICT",
    }.issubset(sub_types)
    assert unknown_orders >= 2


def test_out_of_order_events_and_reconciliation_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "ooo.db"
    erp_path = tmp_path / "erp.csv"
    trk_path = tmp_path / "trk.json"
    inv_path = tmp_path / "inv.csv"

    _write_csv(
        erp_path,
        [
            "order_id", "customer_id", "customer_name", "customer_tier", "carrier_code",
            "origin_city", "destination_city", "status", "order_created_at",
            "shipped_at", "promised_delivery_at", "contracted_rate", "currency",
        ],
        [
            {
                "order_id": "ORD-T1",
                "customer_id": "C1",
                "customer_name": "Acme Corp",
                "customer_tier": "Enterprise",
                "carrier_code": "swift_air",
                "origin_city": "NYC",
                "destination_city": "CHI",
                "status": "DELIVERED",
                "order_created_at": "2026-12-20T08:00:00Z",
                "shipped_at": "2026-12-20T12:00:00Z",
                "promised_delivery_at": "2026-12-22T12:00:00Z",
                "contracted_rate": "1000.00",
                "currency": "USD",
            },
            {
                "order_id": "ORD-T2",
                "customer_id": "C2",
                "customer_name": "Beta LLC",
                "customer_tier": "Standard",
                "carrier_code": "APEX",
                "origin_city": "LAX",
                "destination_city": "SFO",
                "status": "CANCELLED",
                "order_created_at": "2026-12-21T08:00:00Z",
                "shipped_at": "",
                "promised_delivery_at": "2026-12-25T08:00:00Z",
                "contracted_rate": "500.00",
                "currency": "USD",
            },
        ],
    )

    # Deliberately deliver DELIVERED scan first in JSON, PICKED_UP last
    trk_path.write_text(
        json.dumps([
            {
                "event_id": "E-2",
                "order_id": "ORD-T1",
                "carrier_code": "SA",
                "status": "DELIVERED",
                "event_timestamp": "2026-12-22T18:00:00Z",  # 6h late
                "location": "CHI",
            },
            {
                "event_id": "E-1",
                "order_id": "ORD-T1",
                "carrier_code": "SA",
                "status": "PICKED_UP",
                "event_timestamp": "2026-12-20T12:00:00Z",
                "location": "NYC",
            },
            {
                "event_id": "E-ORPH",
                "order_id": "ORD-MISSING",
                "carrier_code": "SA",
                "status": "IN_TRANSIT",
                "event_timestamp": "2026-12-28T10:00:00Z",
                "location": "HUB",
            },
        ]),
        encoding="utf-8",
    )

    _write_csv(
        inv_path,
        ["invoice_id", "order_id", "carrier_code", "invoice_date", "invoice_amount", "currency", "invoice_status"],
        [
            {
                "invoice_id": "I-1",
                "order_id": "ORD-T1",
                "carrier_code": "SwiftAir",
                "invoice_date": "2026-12-23",
                "invoice_amount": "$1,010.00",  # within 2% ($20) tolerance -> NOT overcharge
                "currency": "",
                "invoice_status": "BILLED",
            },
            {
                "invoice_id": "I-2",
                "order_id": "ORD-T2",
                "carrier_code": "ApexFreight",
                "invoice_date": "2026-12-23",
                "invoice_amount": "500.00",  # cancelled order billed -> confirmed overcharge
                "currency": "USD",
                "invoice_status": "BILLED",
            },
        ],
    )

    ingest_all(db_path=db_path, erp_path=erp_path, tracking_path=trk_path, invoices_path=inv_path)
    summary_1 = run_reconciliation(db_path=db_path)
    summary_2 = run_reconciliation(db_path=db_path)

    assert summary_1 == summary_2
    assert summary_1["exception_count"] == 3  # SLA late, cancelled billed, orphan tracking
    assert summary_1["confirmed_cents"] == 15000 + 50000  # 15% of $1,000 + $500 cancelled bill
    assert summary_1["estimated_cents"] == 0
