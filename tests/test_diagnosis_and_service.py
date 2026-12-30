"""Tests for evidence-backed diagnoses, communications, and dashboard service API."""

from __future__ import annotations

from pathlib import Path

from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.money import format_usd
from src.reconciliation import run_reconciliation
from src.service import (
    get_diagnoses_and_comms,
    get_exception_detail,
    get_exceptions,
    get_filter_options,
    get_kpi_summary,
)


def test_diagnoses_and_service_layer_match_database(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "service.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    summary = run_reconciliation(db_path=db_path)

    bundle = get_diagnoses_and_comms(db_path)
    assert len(bundle["top_diagnoses"]) == 3
    for diag in bundle["top_diagnoses"]:
        assert diag["order_id"] in diag["diagnosis"]
        assert diag["exposure_formatted"] in diag["diagnosis"]

    dispute = bundle["carrier_dispute_notice"]
    assert dispute["carrier"] is not None
    assert format_usd(dispute["total_disputed_cents"]) in dispute["body"]
    for inv_id in dispute["invoice_ids"]:
        assert inv_id in dispute["body"]

    update = bundle["customer_update"]
    assert update["order_id"] in update["body"]
    assert update["customer_name"] in update["body"]

    # Check filters and KPI consistency
    filters = get_filter_options(db_path)
    assert "SwiftAir" in filters["carriers"]
    assert "Enterprise" in filters["customer_tiers"]

    all_kpis = get_kpi_summary(db_path)
    assert all_kpis["total_at_risk_cents"] == summary["total_at_risk_cents"]

    filtered_exceptions = get_exceptions(db_path, carrier="SwiftAir", exception_type="BILLING_OVERCHARGE")
    assert all(
        e["carrier"] == "SwiftAir" and e["exception_type"] == "BILLING_OVERCHARGE"
        for e in filtered_exceptions
    )

    detail = get_exception_detail(filtered_exceptions[0]["exception_id"], db_path)
    assert detail is not None
    assert detail["erp_order"] is not None
    assert len(detail["invoices"]) >= 1
    timestamps = [ev["event_timestamp"] for ev in detail["tracking_events"]]
    assert timestamps == sorted(timestamps)
