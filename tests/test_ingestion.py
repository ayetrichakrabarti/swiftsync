"""Tests for synthetic dataset generation, safe ingestion, quarantine, and idempotency."""

from __future__ import annotations

import json
from pathlib import Path

from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.service import get_quarantine_records, get_table_counts


def test_dataset_minimum_counts_and_accounting_invariant(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "test.db"

    paths = generate_datasets(raw_dir)
    stats = ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )

    counts = get_table_counts(db_path)
    assert counts["erp_orders"] >= 100
    assert counts["tracking_events"] >= 400
    assert counts["carrier_invoices"] >= 120
    assert counts["quarantine_records"] > 0

    for source_stats in stats.values():
        assert (
            source_stats["total_input_records"]
            == source_stats["inserted_records"]
            + source_stats["duplicate_skipped"]
            + source_stats["quarantined_records"]
        )


def test_ingestion_is_idempotent(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "test.db"

    paths = generate_datasets(raw_dir)
    first_run = ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    counts_after_first = get_table_counts(db_path)

    second_run = ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    counts_after_second = get_table_counts(db_path)

    assert counts_after_second == counts_after_first
    for key in ("erp", "tracking", "invoices"):
        assert first_run[key]["inserted_records"] > 0
        assert second_run[key]["inserted_records"] == 0
        assert second_run[key]["quarantined_records"] == 0
        assert second_run[key]["duplicate_skipped"] == second_run[key]["total_input_records"]


def test_quarantine_preserves_payload_and_error_reason(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "test.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )

    quarantined = get_quarantine_records(db_path)
    sources = {row["source_system"] for row in quarantined}
    assert sources == {"ERP", "TRACKING", "INVOICE"}

    for row in quarantined:
        assert row["error_reason"].strip() != ""
        # Original payload must be valid JSON preserving what arrived
        parsed = json.loads(row["raw_payload"])
        assert parsed is not None


def test_sqlite_connections_close_cleanly_for_db_removal(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "ephemeral.db"
    paths = generate_datasets(raw_dir)
    ingest_all(
        db_path=db_path,
        erp_path=paths["erp_orders"],
        tracking_path=paths["tracking_events"],
        invoices_path=paths["carrier_invoices"],
    )
    get_table_counts(db_path)
    get_quarantine_records(db_path)
    # On Windows this fails with PermissionError if any SQLite handle remained open.
    db_path.unlink()
    assert not db_path.exists()
