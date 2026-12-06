"""Timezone-aware date boundary and cross-midnight interval utilities using ZoneInfo."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Kolkata"


def get_user_zone(user_or_tz: object = None) -> ZoneInfo:
    """Resolve a user's configured ZoneInfo, defaulting safely to Asia/Kolkata."""
    raw_tz = getattr(user_or_tz, "timezone", user_or_tz) if user_or_tz is not None else None
    tz_name = str(raw_tz or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def validate_timezone_name(tz_name: str) -> str:
    """Validate an IANA timezone string or raise ValueError."""
    cleaned = (tz_name or "").strip()
    if not cleaned:
        raise ValueError("timezone cannot be empty.")
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone '{cleaned}'.") from exc
    return cleaned


def user_today(tz: ZoneInfo, at_utc: datetime | None = None) -> date:
    """Return the current calendar date in the user's local timezone."""
    ref = at_utc or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return ref.astimezone(tz).date()


def local_day_bounds_utc(local_date: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Convert a local calendar date [00:00, next 00:00) into UTC instants."""
    start_local = datetime.combine(local_date, time.min, tzinfo=tz)
    end_local = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def local_date_range_bounds_utc(
    start_date: date, end_date: date, tz: ZoneInfo
) -> tuple[datetime, datetime]:
    """Convert an inclusive local date range [start_date, end_date] into UTC bounds."""
    start_utc, _ = local_day_bounds_utc(start_date, tz)
    _, end_utc = local_day_bounds_utc(end_date, tz)
    return start_utc, end_utc


def parse_iso_datetime_in_tz(
    value: object, field_name: str, default_tz: tzinfo = timezone.utc
) -> datetime | None:
    """Parse ISO-8601 timestamp, attaching default_tz if naive, normalized to UTC."""
    if value is None or value == "":
        return None
    try:
        raw = str(value).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)
        return dt.astimezone(timezone.utc)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 datetime.") from exc


def clip_interval_seconds_by_local_day(
    start_dt: datetime,
    end_dt: datetime,
    total_seconds: int,
    tz: ZoneInfo,
) -> dict[date, int]:
    """Split an active study interval across local calendar midnights proportionally."""
    if total_seconds <= 0:
        return {}

    start_utc = (
        start_dt.replace(tzinfo=timezone.utc)
        if start_dt.tzinfo is None
        else start_dt.astimezone(timezone.utc)
    )
    end_utc = (
        end_dt.replace(tzinfo=timezone.utc)
        if end_dt.tzinfo is None
        else end_dt.astimezone(timezone.utc)
    )

    if end_utc <= start_utc:
        return {start_utc.astimezone(tz).date(): total_seconds}

    start_local = start_utc.astimezone(tz)
    end_local = end_utc.astimezone(tz)
    if start_local.date() == end_local.date():
        return {start_local.date(): total_seconds}

    total_wall = (end_utc - start_utc).total_seconds()
    slices: list[tuple[date, float]] = []
    cur_date = start_local.date()
    while cur_date <= end_local.date():
        day_start_utc, day_end_utc = local_day_bounds_utc(cur_date, tz)
        ov_start = max(start_utc, day_start_utc)
        ov_end = min(end_utc, day_end_utc)
        ov_secs = (ov_end - ov_start).total_seconds()
        if ov_secs > 0:
            slices.append((cur_date, ov_secs))
        cur_date += timedelta(days=1)

    if not slices or total_wall <= 0:
        return {start_local.date(): total_seconds}

    out: dict[date, int] = {}
    allocated = 0
    for idx, (day_key, ov_secs) in enumerate(slices):
        if idx == len(slices) - 1:
            part = total_seconds - allocated
        else:
            part = int(round((ov_secs / total_wall) * total_seconds))
            part = max(0, min(part, total_seconds - allocated))
        if part > 0:
            out[day_key] = out.get(day_key, 0) + part
        allocated += part
    return out
