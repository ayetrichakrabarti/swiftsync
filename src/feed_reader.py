"""Read untrusted feeds without losing the records around a parse failure."""

import csv
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ReadError:
    reason: str
    payload: dict


def _read(path: Path):
    try:
        # Preserve invalid bytes for per-record quarantine and exact recovery.
        return path.read_bytes().decode("utf-8-sig", errors="surrogateescape")
    except OSError as exc:
        return ReadError(f"Cannot read {path.name}: {exc}", {"path": str(path)})


def _bad_encoding(text, location):
    try:
        text.encode("utf8")
    except UnicodeEncodeError as exc:
        return ReadError(f"Invalid UTF-8 in {location} at character {exc.start + 1}",
                         {"raw_hex": text.encode("utf8", "surrogateescape").hex()})


def csv_records(path: Path):
    text = _read(path)
    if isinstance(text, ReadError):
        yield text
        return
    lines = text.splitlines(keepends=True)
    if not lines:
        yield ReadError("Empty CSV: missing header", {"raw": text})
        return
    try:
        header = next(csv.reader([lines[0]], strict=True))
        if not header or len(set(header)) != len(header) or not all(header):
            raise csv.Error("missing or duplicate column name")
        lines[0].encode("utf8")
        if len(header) == 1 and len(lines) == 1:
            raise csv.Error("no recognizable record columns")
    except (csv.Error, UnicodeError) as exc:
        yield ReadError(f"Invalid CSV header: {exc}", {"raw": text})
        return

    index = 1
    while index < len(lines):
        start = index
        reader = csv.reader((lines[i] for i in range(index, len(lines))), strict=True)
        try:
            values = next(reader)
            index += reader.line_num
        except csv.Error as exc:
            # A dangling quote can consume the rest of the file. Retry the next line.
            index = start + 1
            yield ReadError(f"CSV line {index}: {exc}", {"raw": lines[start]})
            continue
        raw = "".join(lines[start:index])
        label = f"CSV line {start + 1}"
        error = _bad_encoding(raw, label)
        if error:
            yield error
        elif len(values) != len(header):
            yield ReadError(f"{label}: expected {len(header)} columns, got {len(values)}",
                            {"header": header, "raw": raw})
        else:
            yield dict(zip(header, values))


def _array_parts(body: str):
    """Split only at top-level commas, respecting quoted text and nested JSON."""
    start = depth = 0
    quoted = escaped = False
    for i, char in enumerate(body):
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif not quoted:
            if char in "[{":
                depth += 1
            elif char in "]}":
                depth = max(0, depth - 1)
            elif char == "," and depth == 0:
                yield body[start:i]
                start = i + 1
    yield body[start:]


def tracking_records(path: Path):
    text = _read(path)
    if isinstance(text, ReadError):
        yield text
        return
    stripped = text.strip()
    if not stripped.startswith("["):
        reason = "Tracking JSON must be an array of webhook records"
        try:
            json.loads(text)
        except (ValueError, RecursionError) as exc:
            reason = f"Malformed JSON: {exc}"
        yield _bad_encoding(text, path.name) or ReadError(reason, {"raw": text})
        return

    closed = stripped.endswith("]")
    body = stripped[1:-1] if closed else stripped[1:]
    if closed and not body.strip():
        return
    # For a truncated file preserve the entire source once, including the partial tail.
    if not closed:
        yield ReadError("Malformed JSON: missing closing array bracket", {"raw": text})
    for number, fragment in enumerate(_array_parts(body), 1):
        error = _bad_encoding(fragment, f"JSON element {number}")
        if error:
            yield error
            continue
        try:
            item = json.loads(fragment)
            # Reject unpaired Unicode escapes before binding text into SQLite.
            json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf8")
        except (ValueError, RecursionError) as exc:
            if closed:
                yield ReadError(f"Malformed JSON element {number}: {exc}", {"raw": fragment})
        else:
            yield item
