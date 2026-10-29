from datetime import UTC, datetime


def utc_now() -> datetime:
    """Returns the current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def utc_now_iso() -> str:
    """Returns the current UTC datetime as an ISO-8601 formatted string."""
    return utc_now().isoformat()


def format_iso(dt: datetime | None) -> str | None:
    """Safely formats a datetime object to ISO-8601 string."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()
