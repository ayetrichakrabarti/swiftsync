"""Date parsing and formatting helpers.

Converts mixed incoming date strings into normalized UTC ISO-8601 strings
(YYYY-MM-DDTHH:MM:SSZ). Unreadable or impossible dates raise DateParseError.
"""

from __future__ import annotations

from datetime import datetime, timezone


class DateParseError(ValueError):
    """Raised when a raw timestamp cannot be parsed into a valid UTC datetime."""


# Explicit formats avoid silent misparsing of garbage values.
# Note: slash dates follow US month-first convention (documented in ASSUMPTIONS.md).
_EXPLICIT_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%b-%Y",
    "%d %b %Y %H:%M",
    "%d %b %Y",
    "%b %d, %Y %I:%M %p",
    "%b %d, %Y %H:%M",
    "%b %d, %Y",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
)


def parse_timestamp_utc(raw_value: object) -> datetime:
    """Parse a raw timestamp string into a timezone-aware UTC datetime."""
    if raw_value is None:
        raise DateParseError("Missing timestamp")

    text = str(raw_value).strip()
    if not text:
        raise DateParseError("Empty timestamp")

    # Handle ISO-8601 first (supports trailing Z and offsets like +05:30)
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    for fmt in _EXPLICIT_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    raise DateParseError(f"Unparseable timestamp format: '{raw_value}'")


def to_iso_utc(dt: datetime) -> str:
    """Format a datetime as a normalized UTC ISO-8601 string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_to_iso_utc(raw_value: object) -> str:
    """Parse a raw timestamp string and return normalized UTC ISO-8601 format."""
    return to_iso_utc(parse_timestamp_utc(raw_value))


def parse_promise(raw: str) -> str:
    """A calendar-day promise expires at the final UTC second of that day."""
    value = parse_timestamp_utc(raw)
    calendar_formats = [fmt for fmt in _EXPLICIT_FORMATS if "%H" not in fmt and "%I" not in fmt]
    for fmt in calendar_formats:
        try:
            datetime.strptime(raw.strip(), fmt)
        except ValueError:
            continue
        value = value.replace(hour=23, minute=59, second=59)
        break
    return to_iso_utc(value)
