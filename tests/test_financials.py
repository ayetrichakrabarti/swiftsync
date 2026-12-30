"""Tests for money parsing, FX conversion, caps, tolerances, and no double-counting."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.money import MoneyParseError, convert_cents_to_usd, parse_money_to_cents
from src.reconciliation import (
    calculate_billing_tolerance_cents,
    calculate_sla_penalty_cents,
    run_reconciliation,
)


def test_parse_money_formats_and_errors() -> None:
    assert parse_money_to_cents("$1,250.75") == (125075, "USD")
    assert parse_money_to_cents("EUR 320,50") == (32050, "EUR")
    assert parse_money_to_cents("320.50 GBP", "GBP") == (32050, "GBP")
    assert parse_money_to_cents("CA$300.00") == (30000, "CAD")
    assert parse_money_to_cents("₹15,400.00") == (1540000, "INR")

    with pytest.raises(MoneyParseError):
        parse_money_to_cents("€400.00", "USD")  # currency mismatch
    with pytest.raises(MoneyParseError):
        parse_money_to_cents("-50.00", "USD")  # negative disallowed
    with pytest.raises(MoneyParseError):
        parse_money_to_cents("100.00", "ZZZ")  # unsupported currency


def test_fx_conversion_and_sla_caps() -> None:
    assert convert_cents_to_usd(10000, "EUR") == 10800  # 100 EUR -> $108.00
    assert convert_cents_to_usd(10000, "GBP") == 12700  # 100 GBP -> $127.00
    assert convert_cents_to_usd(100000, "INR") == 1200  # 1000 INR -> $12.00

    # Enterprise: 15%, capped at $250.00
    assert calculate_sla_penalty_cents(100000, "Enterprise") == 15000
    assert calculate_sla_penalty_cents(300000, "Enterprise") == 25000

    # Standard: 5%, capped at $75.00
    assert calculate_sla_penalty_cents(100000, "Standard") == 5000
    assert calculate_sla_penalty_cents(300000, "Standard") == 7500

    # Billing tolerance: max(2%, $5.00)
    assert calculate_billing_tolerance_cents(10000) == 500
    assert calculate_billing_tolerance_cents(100000) == 2000


def test_overlapping_sla_and_stalled_are_not_double_counted(tmp_path: Path) -> None:
    db_path = tmp_path / "dedup.db"
    erp_path = tmp_path / "erp.csv"
    trk_path = tmp_path / "trk.json"
    inv_path = tmp_path / "inv.csv"

    with erp_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "order_id", "customer_id", "customer_name", "customer_tier", "carrier_code",
                "origin_city", "destination_city", "status", "order_created_at",
                "shipped_at", "promised_delivery_at", "contracted_rate", "currency",
            ],
        )
        w.writeheader()
        w.writerow({
            "order_id": "ORD-OVERLAP",
            "customer_id": "C1",
            "customer_name": "Northstar",
            "customer_tier": "Enterprise",
            "carrier_code": "SwiftAir",
            "origin_city": "NYC",
            "destination_city": "LA",
            "status": "IN_TRANSIT",
            "order_created_at": "2026-12-25T00:00:00Z",
            "shipped_at": "2026-12-25T06:00:00Z",
            "promised_delivery_at": "2026-12-27T06:00:00Z",  # overdue on Dec 30
            "contracted_rate": "1000.00",
            "currency": "USD",
        })

    trk_path.write_text(
        json.dumps([{
            "event_id": "E-OLD",
            "order_id": "ORD-OVERLAP",
            "carrier_code": "SwiftAir",
            "status": "IN_TRANSIT",
            "event_timestamp": "2026-12-26T00:00:00Z",  # >100h silent -> stalled too!
            "location": "Hub",
        }]),
        encoding="utf-8",
    )

    with inv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["invoice_id", "order_id", "carrier_code", "invoice_date", "invoice_amount", "currency", "invoice_status"],
        )
        w.writeheader()

    ingest_all(db_path=db_path, erp_path=erp_path, tracking_path=trk_path, invoices_path=inv_path)
    summary = run_reconciliation(db_path=db_path)

    # Both exceptions exist operationally, but only max ($150 SLA vs $100 stalled) counts in total
    assert summary["exception_count"] == 2
    assert summary["gross_total_cents"] == 15000 + 10000
    assert summary["overlap_removed_cents"] == 10000
    assert summary["total_at_risk_cents"] == 15000


def test_portfolio_totals_reconcile_across_breakdowns(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "portfolio.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    summary = run_reconciliation(db_path=db_path)

    assert summary["total_at_risk_cents"] == summary["confirmed_cents"] + summary["estimated_cents"]
    assert summary["total_at_risk_cents"] == sum(r["dedup_total_cents"] for r in summary["by_carrier"])
    assert summary["total_at_risk_cents"] == sum(r["dedup_total_cents"] for r in summary["by_exception_type"])
    assert summary["overlap_removed_cents"] >= 0
    assert summary["total_at_risk_cents"] != 1800000  # not hardcoded to fictional $18,000
