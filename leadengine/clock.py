"""Times are stored in UTC and shown in the time of this computer."""

from __future__ import annotations

from datetime import datetime, timezone


def local(when: datetime | None) -> datetime | None:
    """A stored time (UTC, without a zone) as the clock on the wall here shows it."""
    if when is None:
        return None
    return (when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when).astimezone()


def to_utc(when: datetime) -> datetime:
    """A time somebody typed here (their own clock) -> the way it is stored."""
    return when.astimezone(timezone.utc).replace(tzinfo=None)


def show(when: datetime | str | None, fmt: str = "%d %b %H:%M") -> str:
    """Template filter: {{ job.created_at|local('%d %b %H:%M') }}; also takes a stored "2026-12-23T03:01:28"."""
    if isinstance(when, str):
        try:
            when = datetime.fromisoformat(when)
        except ValueError:
            return when
    return local(when).strftime(fmt) if when else ""
