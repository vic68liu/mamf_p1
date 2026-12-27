from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any


def parse_datetime(value: Any, default_tz: Any = None) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("empty timestamp")
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    else:
        raise ValueError(f"unsupported timestamp value: {value!r}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=default_tz or timezone.utc)
    return parsed


def to_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def format_timestamp(value: datetime) -> str:
    return value.isoformat()


def age_hours(older: datetime, newer: datetime) -> float:
    return (to_utc(newer) - to_utc(older)).total_seconds() / 3600.0
