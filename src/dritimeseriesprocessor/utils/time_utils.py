from datetime import date, datetime, time, timedelta


def to_datetime(d: date) -> datetime:
    """Convert a date to midnight datetime"""
    return datetime.combine(d, time.min)


def extend_date_range(start_date: datetime, end_date: datetime, margin_days: int = 1) -> tuple[datetime, datetime]:
    """Widen a processing window so aggregation buckets on its edges get all of their source data.

    A bucket labelled T covers (T - period, T] or [T, T + period), depending on the time anchors of the source data
    and of the aggregated output. So a bucket at either edge of the window can need source data from outside it,
    and without that data it is built from a partial set of values.

    Args:
        start_date: Start of the requested window.
        end_date: End of the requested window.
        margin_days: Days to read either side of the window. The default of one day covers any aggregation period
            up to and including daily, which is as coarse as anything currently aggregates to. Aggregating to
            monthly would need a wider margin.

    Returns:
        The widened start and end dates to read data for.
    """
    margin = timedelta(days=margin_days)
    return start_date - margin, end_date + margin


def split_into_calendar_years(start: date | datetime, end: date | datetime) -> list[tuple[datetime, datetime]]:
    """Split a date range into calendar-year chunks, oldest first.

    Args:
        start: First day of the range (inclusive)
        end: Last day of the range (inclusive)

    Returns:
        A list of (start, end) datetimes, one per calendar year touched by the range. Empty if `end` is before `start`.
    """
    start_day = _to_date(start)
    end_day = _to_date(end)
    if end_day < start_day:
        return []

    chunks = []
    for year in range(start_day.year, end_day.year + 1):
        chunk_start = max(start_day, date(year, 1, 1))
        chunk_end = min(end_day, date(year, 12, 31))
        chunks.append((to_datetime(chunk_start), to_datetime(chunk_end)))
    return chunks


def plan_date_ranges(
    start: date | datetime, end: date | datetime, whole_range: bool
) -> list[tuple[datetime, datetime]]:
    """Split a date range into calendar years, or keep it as one range if `whole_range` is set.

    Args:
        start: First day of the range (inclusive)
        end: Last day of the range (inclusive)
        whole_range: Keep the range whole instead of splitting it into calendar years.

    Returns:
        A list of (start, end) midnight datetimes, oldest first. Empty if `end` is before `start`.
    """
    if not whole_range:
        return split_into_calendar_years(start, end)

    start_day = _to_date(start)
    end_day = _to_date(end)
    if end_day < start_day:
        return []
    return [(to_datetime(start_day), to_datetime(end_day))]


def _to_date(value: date | datetime) -> date:
    """Return the date of a datetime, or a date unchanged."""
    return value.date() if isinstance(value, datetime) else value
