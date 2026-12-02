"""Cron expression helpers: validation, plain-English description, next run times."""
import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cron_descriptor import Options, get_description
from croniter import croniter

MACROS = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *",
          "@weekly": "0 0 * * 0", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *"}


def normalize(expr: str) -> str:
    expr = " ".join((expr or "").split())
    return MACROS.get(expr.lower(), expr)


def validate(expr: str, tz: str):
    """Returns an error message, or None if the schedule is valid."""
    e = normalize(expr)
    if len(e.split()) != 5:
        return "Kubernetes cron schedules need exactly 5 fields: minute hour day-of-month month day-of-week"
    if not croniter.is_valid(e):
        return f"'{expr}' is not a valid cron expression"
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        return f"unknown time zone '{tz}'"
    return None


def describe(expr: str) -> str:
    try:
        opts = Options()
        opts.use_24hour_time_format = False
        opts.verbose = False
        return get_description(normalize(expr), opts)
    except Exception:  # noqa: BLE001
        return expr


def next_runs(expr: str, tz: str, count: int = 5, base: dt.datetime | None = None):
    try:
        zone = ZoneInfo(tz or "UTC")
        start = (base or dt.datetime.now(dt.timezone.utc)).astimezone(zone)
        it = croniter(normalize(expr), start)
        return [it.get_next(dt.datetime).isoformat() for _ in range(count)]
    except Exception:  # noqa: BLE001
        return []
