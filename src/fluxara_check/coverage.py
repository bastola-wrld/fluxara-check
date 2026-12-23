"""
What NASA's EMIT records can answer for a site, before any data is fetched.

This module reads no images and asks no server. It only applies dated facts that NASA
publishes about its own records. Each fact below names its source.
"""
from dataclasses import dataclass
from datetime import date

# NASA EMIT L2B Estimated Methane Plume Complexes, version 002 (short name EMITL2BCH4PLM).
# NASA's catalogue page gives: temporal extent 2022-08-09 to 2026-08-31, data state
# COMPLETE, spatial extent N 54, S -54. So this plume list holds nothing after August 2026
# and nothing beyond 54 degrees north or south.
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-002 (read 23 Dec 2026)
EMIT_RECORD_START = date(2022, 8, 9)
EMIT_RECORD_END = date(2026, 8, 31)
EMIT_MAX_LATITUDE = 54.0

# NASA: from 13 September 2022 through 6 January 2023 a power issue outside of EMIT paused
# operations, and no data were acquired in that time.
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-001 (read 23 Dec 2026)
EMIT_NO_DATA = [(date(2022, 9, 13), date(2023, 1, 6))]


@dataclass(frozen=True)
class RecordCheck:
    """
    On how many of the days asked about a record could hold an observation.

    answer is "whole", "part" or "none". It is about the record, not about the site:
    "whole" does not mean that EMIT looked at the site, and never that there was no leak.
    """

    answer: str
    days_in_record: int
    reason: str


def days_shared(first, last, other_first, other_last):
    """How many days two periods have in common. Both end days count."""
    return max((min(last, other_last) - max(first, other_first)).days + 1, 0)


def check_days(site, record_end, end_reason):
    """
    Count the days of a site's period on which a record that ends on record_end can hold
    data. end_reason says why the days after record_end do not count.
    """
    if abs(site.latitude) > EMIT_MAX_LATITUDE:
        limit = f"{EMIT_MAX_LATITUDE:g}"
        return RecordCheck("none", 0, f"EMIT data stop at {limit} degrees north and south")

    reasons = []
    if site.start < EMIT_RECORD_START:
        reasons.append(f"the record starts on {EMIT_RECORD_START}")
    if site.end > record_end:
        reasons.append(end_reason)

    first = max(site.start, EMIT_RECORD_START)
    last = min(site.end, record_end)
    days = days_shared(site.start, site.end, EMIT_RECORD_START, record_end)
    for gap_first, gap_last in EMIT_NO_DATA:
        lost = days_shared(first, last, gap_first, gap_last) if days else 0
        if lost:
            days -= lost
            reasons.append(f"EMIT recorded no data from {gap_first} to {gap_last}")

    if days == site.days:
        return RecordCheck("whole", days, "the whole period is inside the record")
    answer = "part" if days else "none"
    return RecordCheck(answer, days, " and ".join(reasons))


def check_emit_record(site):
    """Say on how many days of the site's period NASA's plume list could hold a plume."""
    return check_days(site, EMIT_RECORD_END, f"the record ends on {EMIT_RECORD_END}")


def check_emit_scenes(site, today):
    """
    Say on how many days of the site's period EMIT could have taken a scene by today.
    EMIT is still observing, so this record has no last day. Days after today have not
    happened yet, so they do not count.
    """
    return check_days(site, today, f"days after {today} had not happened when this run was made")
