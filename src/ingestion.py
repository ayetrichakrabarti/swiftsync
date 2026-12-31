"""Safe, idempotent ingestion engine for SwiftSync.

Validates, normalizes, deduplicates, and loads raw ERP orders, tracking webhook
events, and carrier invoices into SQLite. Unreadable or invalid records are
stored in quarantine_records with their original payload and exact failure reason.
Orphan records (valid syntax, unknown order_id) are preserved in their main tables.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from src.config import (
    CARRIER_ALIASES,
    CUSTOMER_TIERS,
    DEFAULT_DB_PATH,
    ERP_RAW_FILE,
    INVOICES_RAW_FILE,
    REPORTING_DATE_ISO,
    TRACKING_RAW_FILE,
    UNKNOWN_CARRIER,
    VALID_ERP_STATUSES,
    VALID_TRACKING_STATUSES,
)
from src.database import get_connection, init_db
from src.dates import DateParseError, parse_promise, parse_to_iso_utc
from src.feed_reader import ReadError, csv_records, tracking_records
from src.money import MoneyParseError, convert_cents_to_usd, parse_money_to_cents


def normalize_carrier(raw_carrier: object) -> tuple[str, list[str]]:
    """Normalize carrier codes/aliases. Never silently invents a missing carrier."""
    if raw_carrier is None or not str(raw_carrier).strip():
        return UNKNOWN_CARRIER, ["MISSING_CARRIER_CODE"]

    cleaned = str(raw_carrier).strip()
    key = cleaned.lower()
    if key in CARRIER_ALIASES:
        return CARRIER_ALIASES[key], []

    return cleaned, [f"UNRECOGNIZED_CARRIER:{cleaned}"]


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _raw_json(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return text.encode("utf8", "backslashreplace").decode("utf8")


_STATUS_MAP = {s.replace("_", ""): s for s in VALID_TRACKING_STATUSES}


def _check_duplicate(conn, table, key, params, raw_payload):
    """Keep the first accepted version. Conflicting revisions need human review."""
    existing = conn.execute(f"SELECT raw_payload FROM {table} WHERE {key}", params).fetchone()
    if not existing or existing["raw_payload"] != raw_payload:
        raise ValueError(f"Changed record for existing ID in {table}: {params[0]}")


def _records(path, conn, stats, ingested_at):
    reader = tracking_records if stats["source_system"] == "TRACKING" else csv_records
    for record in reader(path):
        stats["total_input_records"] += 1
        if isinstance(record, ReadError):
            stats["validation_error"] = record.reason
            inserted, _ = _quarantine_record(
                conn, stats["source_system"], None, record.reason,
                _raw_json(record.payload), ingested_at,
            )
            stats["quarantined_records" if inserted else "duplicate_skipped"] += 1
        else:
            yield record


def _quarantine_record(
    conn: sqlite3.Connection,
    source_system: str,
    source_record_id: str | None,
    error_reason: str,
    raw_payload: str,
    quarantined_at: str,
) -> tuple[bool, bool]:
    """Insert a quarantined record idempotently.

    Returns (inserted_new, skipped_duplicate).
    """
    dedup_key = hashlib.sha256(f"{source_system}|{raw_payload}".encode("utf-8")).hexdigest()
    # A corrected source row should not return to the queue on a batch retry.
    repaired = conn.execute(
        """SELECT 1 FROM quarantine_audit_log
           WHERE outcome='REPLAY_INSERTED' AND source_system=? AND original_payload=? LIMIT 1""",
        (source_system, raw_payload),
    ).fetchone()
    if repaired:
        return False, True
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO quarantine_records
            (dedup_key, source_system, source_record_id, error_reason, raw_payload, quarantined_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (dedup_key, source_system, source_record_id, error_reason, raw_payload, quarantined_at),
    )
    if cursor.rowcount == 1:
        return True, False
    return False, True


def _log_run(
    conn: sqlite3.Connection,
    stats: dict[str, Any],
    run_timestamp: str,
) -> None:
    conn.execute(
        """
        INSERT INTO ingestion_runs
            (source_system, source_file, total_input_records, inserted_records,
             duplicate_skipped, quarantined_records, flagged_records, run_timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            stats["source_system"],
            stats["source_file"],
            stats["total_input_records"],
            stats["inserted_records"],
            stats["duplicate_skipped"],
            stats["quarantined_records"],
            stats["flagged_records"],
            run_timestamp,
        ),
    )


def ingest_erp_orders(
    csv_path: Path | str = ERP_RAW_FILE,
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    ingested_at: str = REPORTING_DATE_ISO,
) -> dict[str, Any]:
    """Safely ingest ERP orders CSV into erp_orders table."""
    init_db(db_path)
    path = Path(csv_path)
    stats = {
        "source_system": "ERP",
        "source_file": str(path),
        "total_input_records": 0,
        "inserted_records": 0,
        "duplicate_skipped": 0,
        "quarantined_records": 0,
        "flagged_records": 0,
    }

    with get_connection(db_path) as conn:
        for row in _records(path, conn, stats, ingested_at):
            raw_payload = _raw_json(row)
            order_id = _clean_text(row.get("order_id"))

            try:
                if not order_id:
                    raise ValueError("Missing required field: order_id")

                customer_id = _clean_text(row.get("customer_id"))
                customer_name = _clean_text(row.get("customer_name"))
                if not customer_id or not customer_name:
                    raise ValueError("Missing required customer_id or customer_name")

                tier = _clean_text(row.get("customer_tier")).title()
                if tier not in CUSTOMER_TIERS:
                    raise ValueError(f"Invalid customer_tier: '{row.get('customer_tier')}'")

                status = _clean_text(row.get("status")).upper()
                if status not in VALID_ERP_STATUSES:
                    raise ValueError(f"Invalid ERP status: '{row.get('status')}'")

                created_at = parse_to_iso_utc(row.get("order_created_at"))
                shipped_raw = _clean_text(row.get("shipped_at"))
                shipped_at = parse_to_iso_utc(shipped_raw) if shipped_raw else None
                promised_raw = _clean_text(row.get("promised_delivery_at"))
                promised_at = parse_promise(promised_raw) if promised_raw else None

                rate_orig_cents, orig_curr = parse_money_to_cents(
                    row.get("contracted_rate"),
                    row.get("currency"),
                    allow_zero=False,
                    allow_negative=False,
                )
                rate_usd_cents = convert_cents_to_usd(rate_orig_cents, orig_curr)

                if rate_usd_cents == 0:
                    raise MoneyParseError("Contract rate rounds to zero USD cents")
                carrier, flags = normalize_carrier(row.get("carrier_code"))
                if not promised_at and status != "CANCELLED":
                    flags.append("MISSING_PROMISED_DELIVERY")
                flags_str = ";".join(flags)

                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO erp_orders (
                        order_id, customer_id, customer_name, customer_tier, carrier,
                        origin_city, destination_city, status, order_created_at,
                        shipped_at, promised_delivery_at, contracted_rate_orig_cents,
                        orig_currency, contracted_rate_usd_cents, data_quality_flags,
                        raw_payload, ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        customer_id,
                        customer_name,
                        tier,
                        carrier,
                        _clean_text(row.get("origin_city")) or None,
                        _clean_text(row.get("destination_city")) or None,
                        status,
                        created_at,
                        shipped_at,
                        promised_at,
                        rate_orig_cents,
                        orig_curr,
                        rate_usd_cents,
                        flags_str,
                        raw_payload,
                        ingested_at,
                    ),
                )
                if cursor.rowcount == 1:
                    stats["inserted_records"] += 1
                    if flags:
                        stats["flagged_records"] += 1
                else:
                    _check_duplicate(conn, "erp_orders", "order_id = ?",
                                     (order_id,), raw_payload)
                    stats["duplicate_skipped"] += 1

            except (ValueError, DateParseError, MoneyParseError, ArithmeticError) as exc:
                if isinstance(db_path, sqlite3.Connection):
                    stats["validation_error"] = str(exc)
                q_new, q_dup = _quarantine_record(
                    conn,
                    source_system="ERP",
                    source_record_id=order_id or None,
                    error_reason=str(exc),
                    raw_payload=raw_payload,
                    quarantined_at=ingested_at,
                )
                if q_new:
                    stats["quarantined_records"] += 1
                elif q_dup:
                    stats["duplicate_skipped"] += 1

        _log_run(conn, stats, ingested_at)
        if not isinstance(db_path, sqlite3.Connection):
            conn.commit()

    return stats


def ingest_tracking_events(
    json_path: Path | str = TRACKING_RAW_FILE,
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    ingested_at: str = REPORTING_DATE_ISO,
) -> dict[str, Any]:
    """Safely ingest carrier tracking webhook events JSON into tracking_events table."""
    init_db(db_path)
    path = Path(json_path)
    stats = {
        "source_system": "TRACKING",
        "source_file": str(path),
        "total_input_records": 0,
        "inserted_records": 0,
        "duplicate_skipped": 0,
        "quarantined_records": 0,
        "flagged_records": 0,
    }

    with get_connection(db_path) as conn:
        for item in _records(path, conn, stats, ingested_at):
            raw_payload = _raw_json(item)
            event_id: str | None = None

            try:
                if not isinstance(item, dict):
                    raise ValueError(f"Malformed webhook payload: expected object, got {type(item).__name__}")

                event_id = _clean_text(item.get("event_id"))
                if not event_id:
                    raise ValueError("Missing required field: event_id")

                order_id = _clean_text(item.get("order_id"))
                if not order_id:
                    raise ValueError("Missing required field: order_id")

                token = "".join(_clean_text(item.get("status")).upper().split()).replace("_", "")
                status = _STATUS_MAP.get(token)
                if not status:
                    raise ValueError(f"Invalid tracking status: '{item.get('status')}'")

                event_ts = parse_to_iso_utc(item.get("event_timestamp"))
                carrier, flags = normalize_carrier(item.get("carrier_code"))
                flags_str = ";".join(flags)

                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO tracking_events (
                        event_id, order_id, carrier, event_status, event_timestamp,
                        location, data_quality_flags, raw_payload, ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event_id,
                        order_id,
                        carrier,
                        status,
                        event_ts,
                        _clean_text(item.get("location")) or None,
                        flags_str,
                        raw_payload,
                        ingested_at,
                    ),
                )
                if cursor.rowcount == 1:
                    stats["inserted_records"] += 1
                    if flags:
                        stats["flagged_records"] += 1
                else:
                    _check_duplicate(conn, "tracking_events", "event_id = ? AND carrier = ?",
                                     (event_id, carrier), raw_payload)
                    stats["duplicate_skipped"] += 1

            except (ValueError, DateParseError, OverflowError) as exc:
                if isinstance(db_path, sqlite3.Connection):
                    stats["validation_error"] = str(exc)
                q_new, q_dup = _quarantine_record(
                    conn,
                    source_system="TRACKING",
                    source_record_id=event_id or None,
                    error_reason=str(exc),
                    raw_payload=raw_payload,
                    quarantined_at=ingested_at,
                )
                if q_new:
                    stats["quarantined_records"] += 1
                elif q_dup:
                    stats["duplicate_skipped"] += 1

        _log_run(conn, stats, ingested_at)
        if not isinstance(db_path, sqlite3.Connection):
            conn.commit()

    return stats


def ingest_carrier_invoices(
    csv_path: Path | str = INVOICES_RAW_FILE,
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    ingested_at: str = REPORTING_DATE_ISO,
) -> dict[str, Any]:
    """Safely ingest carrier invoices CSV into carrier_invoices table."""
    init_db(db_path)
    path = Path(csv_path)
    stats = {
        "source_system": "INVOICE",
        "source_file": str(path),
        "total_input_records": 0,
        "inserted_records": 0,
        "duplicate_skipped": 0,
        "quarantined_records": 0,
        "flagged_records": 0,
    }

    with get_connection(db_path) as conn:
        for row in _records(path, conn, stats, ingested_at):
            raw_payload = _raw_json(row)
            kind = _clean_text(row.get("record_type")).upper()
            inv_status = _clean_text(row.get("invoice_status")).upper() or "BILLED"
            refund = kind in ("REFUND_CLAIM", "CUSTOMER_REFUND_CLAIM") or inv_status in ("REFUND_CLAIM", "CUSTOMER_REFUND_CLAIM")
            invoice_id = _clean_text((row.get("claim_id") if refund else "") or row.get("invoice_id"))

            try:
                if kind and not refund and kind not in ("INVOICE", "CARRIER_INVOICE"):
                    raise ValueError(f"Unsupported ledger record type: {kind}")
                if not invoice_id:
                    raise ValueError("Missing required field: claim_id" if refund else "Missing required field: invoice_id")

                order_id = _clean_text(row.get("order_id"))
                if not order_id:
                    raise ValueError("Missing required field: order_id")

                claim_date = row.get("claim_date") if refund else None
                claim_amount = row.get("claim_amount") if refund else None
                invoice_date = parse_to_iso_utc(claim_date or row.get("invoice_date"))
                amount_orig_cents, orig_curr = parse_money_to_cents(
                    claim_amount or row.get("invoice_amount"),
                    row.get("currency"),
                    allow_zero=False,
                    allow_negative=False,
                )
                amount_usd_cents = convert_cents_to_usd(amount_orig_cents, orig_curr)

                if amount_usd_cents == 0:
                    raise MoneyParseError("Ledger amount rounds to zero USD cents")
                if refund:
                    cursor = conn.execute(
                        """INSERT OR IGNORE INTO customer_refund_claims
                           (claim_id, order_id, customer_id, claim_date, amount_orig_cents,
                            orig_currency, amount_usd_cents, raw_payload, ingested_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (invoice_id, order_id, _clean_text(row.get("customer_id")) or None,
                         invoice_date, amount_orig_cents, orig_curr, amount_usd_cents,
                         raw_payload, ingested_at),
                    )
                    if cursor.rowcount:
                        stats["inserted_records"] += 1
                    else:
                        _check_duplicate(conn, "customer_refund_claims", "claim_id = ?",
                                         (invoice_id,), raw_payload)
                        stats["duplicate_skipped"] += 1
                    continue

                carrier, flags = normalize_carrier(row.get("carrier_code"))
                flags_str = ";".join(flags)

                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO carrier_invoices (
                        invoice_id, order_id, carrier, invoice_date,
                        amount_orig_cents, orig_currency, amount_usd_cents,
                        invoice_status, data_quality_flags, raw_payload, ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        invoice_id,
                        order_id,
                        carrier,
                        invoice_date,
                        amount_orig_cents,
                        orig_curr,
                        amount_usd_cents,
                        inv_status,
                        flags_str,
                        raw_payload,
                        ingested_at,
                    ),
                )
                if cursor.rowcount == 1:
                    stats["inserted_records"] += 1
                    if flags:
                        stats["flagged_records"] += 1
                else:
                    _check_duplicate(conn, "carrier_invoices", "invoice_id = ?",
                                     (invoice_id,), raw_payload)
                    stats["duplicate_skipped"] += 1

            except (ValueError, DateParseError, MoneyParseError, ArithmeticError) as exc:
                if isinstance(db_path, sqlite3.Connection):
                    stats["validation_error"] = str(exc)
                q_new, q_dup = _quarantine_record(
                    conn,
                    source_system="INVOICE",
                    source_record_id=invoice_id or None,
                    error_reason=str(exc),
                    raw_payload=raw_payload,
                    quarantined_at=ingested_at,
                )
                if q_new:
                    stats["quarantined_records"] += 1
                elif q_dup:
                    stats["duplicate_skipped"] += 1

        _log_run(conn, stats, ingested_at)
        if not isinstance(db_path, sqlite3.Connection):
            conn.commit()

    return stats


def ingest_all(
    db_path: Path | str | sqlite3.Connection = DEFAULT_DB_PATH,
    erp_path: Path | str = ERP_RAW_FILE,
    tracking_path: Path | str = TRACKING_RAW_FILE,
    invoices_path: Path | str = INVOICES_RAW_FILE,
    ingested_at: str = REPORTING_DATE_ISO,
) -> dict[str, dict[str, Any]]:
    """Run all three source ingestions safely and idempotently."""
    return {
        "erp": ingest_erp_orders(erp_path, db_path, ingested_at),
        "tracking": ingest_tracking_events(tracking_path, db_path, ingested_at),
        "invoices": ingest_carrier_invoices(invoices_path, db_path, ingested_at),
    }
