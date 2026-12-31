"""End-to-end CLI pipeline runner for SwiftSync backend.

Usage:
    python -m src.run_pipeline
    python -m src.run_pipeline --no-generate
    python -m src.run_pipeline --reset-db
"""

from __future__ import annotations

import argparse
from pathlib import Path

from src.config import DEFAULT_DB_PATH, RAW_DATA_DIR
from src.diagnosis import generate_diagnosis_bundle
from src.generate_data import generate_datasets
from src.ingestion import ingest_all
from src.money import format_usd
from src.reconciliation import run_reconciliation
from src.service import get_table_counts


def run_pipeline(
    db_path: Path = DEFAULT_DB_PATH,
    generate: bool = True,
    reset_db: bool = False,
) -> dict[str, object]:
    """Run data generation (optional), safe ingestion, reconciliation, and diagnosis."""
    if reset_db and db_path.exists():
        db_path.unlink()

    if generate:
        generate_datasets(RAW_DATA_DIR)

    ingest_stats = ingest_all(db_path=db_path)
    summary = run_reconciliation(db_path=db_path)
    bundle = generate_diagnosis_bundle(db_path=db_path)
    counts = get_table_counts(db_path=db_path)

    return {
        "counts": counts,
        "ingestion": ingest_stats,
        "summary": summary,
        "diagnoses": bundle,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SwiftSync backend pipeline.")
    parser.add_argument("--no-generate", action="store_true", help="Use existing raw files.")
    parser.add_argument("--reset-db", action="store_true", help="Delete and rebuild the SQLite DB.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH, help="Path to SQLite DB.")
    args = parser.parse_args()

    result = run_pipeline(db_path=args.db_path, generate=not args.no_generate, reset_db=args.reset_db)
    summary = result["summary"]
    counts = result["counts"]
    ingest = result["ingestion"]

    print("=== SwiftSync Pipeline Complete ===")
    print(f"DB Path: {args.db_path}")
    print("\n--- Table Counts ---")
    for table, count in counts.items():
        print(f"  {table}: {count}")

    print("\n--- Ingestion Run Stats ---")
    for name, s in ingest.items():
        print(
            f"  {name}: input={s['total_input_records']}, inserted={s['inserted_records']}, "
            f"dup_skipped={s['duplicate_skipped']}, quarantined={s['quarantined_records']}, "
            f"flagged={s['flagged_records']}"
        )

    print("\n--- Financial Summary ---")
    print(f"  Total Exceptions:       {summary['exception_count']}")
    print(f"  Confirmed Discrepancy:  {format_usd(summary['confirmed_cents'])}")
    print(f"  Estimated Exposure:     {format_usd(summary['estimated_cents'])}")
    print(f"  Dedup Total at Risk:    {format_usd(summary['total_at_risk_cents'])}")
    print(f"  Verified Recovery:      {format_usd(summary['verified_cents'])}")
    print(f"  Outstanding Exposure:   {format_usd(summary['outstanding_cents'])}")
    print(f"  Potential Recovery:     {format_usd(summary['potential_recovery_cents'])}")
    print(f"  Unverified Invoices:    {format_usd(summary['unverified_invoice_cents'])}")
    print(f"  Overlap Removed:        {format_usd(summary['overlap_removed_cents'])}")
    print(f"  Confirmed SLA Breaches: {summary['confirmed_sla_breaches']} / {summary['sla_eligible_orders']} ({summary['confirmed_sla_breach_rate_pct']}%)")
    print(f"  Total SLA Breaches:     {summary['total_sla_breaches']} / {summary['sla_eligible_orders']} ({summary['total_sla_breach_rate_pct']}%)")

    print("\n--- Top 3 Corrective Actions ---")
    for action in summary["top_actions"]:
        print(
            f"  {action['rank']}. [{action['carrier']} / {action['exception_type']}] "
            f"{action['exception_count']} items — {format_usd(action['total_cents'])} "
            f"(confirmed {format_usd(action['confirmed_cents'])}, est {format_usd(action['estimated_cents'])})"
        )


if __name__ == "__main__":
    main()
