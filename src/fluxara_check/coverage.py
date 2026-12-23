"""
What each record can answer for a site, before any data is fetched.

This module reads no images and asks no server. It only applies dated facts that the
keepers of the records publish about them. Each fact below names its source.
"""
from dataclasses import dataclass
from datetime import date

# NASA EMIT L2B Estimated Methane Plume Complexes, version 002 (short name EMITL2BCH4PLM).
# NASA's catalogue page gives: temporal extent 2022-08-09 to 2026-08-31, data state
# COMPLETE, spatial extent N 54, S -54. So this plume list holds nothing after August 2026
# and nothing beyond 54 degrees north or south.
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-002 (read 23 Dec 2026)
# NASA's search service named no other version of this product on 23 Dec 2026, so no
# plume list exists for the days after August 2026.
# https://cmr.earthdata.nasa.gov/search/collections.umm_json?short_name=EMITL2BCH4PLM
EMIT_RECORD_START = date(2022, 8, 9)
EMIT_RECORD_END = date(2026, 8, 31)
EMIT_MAX_LATITUDE = 54.0

# NASA: from 13 September 2022 through 6 January 2023 a power issue outside of EMIT paused
# operations, and no data were acquired in that time.
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-001 (read 23 Dec 2026)
EMIT_NO_DATA = [(date(2022, 9, 13), date(2023, 1, 6))]

# Sentinel 2 Level-1C in the catalogue of the Copernicus Data Space. The collection gives
# its temporal extent as 2015-06-27T10:25:31Z with no end, and its spatial extent as the
# whole globe. Where Sentinel 2 took no image, the catalogue simply holds none.
# https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l1c (read 23 Dec 2026)
S2_RECORD_START = date(2015, 6, 27)


@dataclass(frozen=True)
class RecordCheck:
    """
    On how many of the days asked about a record could hold an observation.

    answer is "whole", "part" or "none". It is about the record, not about the site:
    "whole" does not mean that a satellite looked at the site, and never that there was
    no leak.
    """

    answer: str
    days_in_record: int
    reason: str


def days_shared(first, last, other_first, other_last):
    """How many days two periods have in common. Both end days count."""
    return max((min(last, other_last) - max(first, other_first)).days + 1, 0)


def not_yet(today):
    """Why the days after the day of a run do not count."""
    return f"days after {today} had not happened when this run was made"


def check_days(site, record_start, record_end, end_reason, emit_pauses=()):
    """
    Count the days of a site's period on which a record can hold data. The record runs
    from record_start to record_end, and end_reason says why the days after record_end
    do not count. emit_pauses lists periods in which EMIT recorded nothing.
    """
    reasons = []
    if site.start < record_start:
        reasons.append(f"the record starts on {record_start}")
    if site.end > record_end:
        reasons.append(end_reason)

    first = max(site.start, record_start)
    last = min(site.end, record_end)
    days = days_shared(site.start, site.end, record_start, record_end)
    for gap_first, gap_last in emit_pauses:
        lost = days_shared(first, last, gap_first, gap_last) if days else 0
        if lost:
            days -= lost
            reasons.append(f"EMIT recorded no data from {gap_first} to {gap_last}")

    if days == site.days:
        return RecordCheck("whole", days, "the whole period is inside the record")
    answer = "part" if days else "none"
    return RecordCheck(answer, days, " and ".join(reasons))


def beyond_emit(site):
    """EMIT rides on the space station, which never passes over the far north or south."""
    if abs(site.latitude) > EMIT_MAX_LATITUDE:
        limit = f"{EMIT_MAX_LATITUDE:g}"
        return RecordCheck("none", 0, f"EMIT data stop at {limit} degrees north and south")
    return None


def check_emit_record(site):
    """Say on how many days of the site's period NASA's plume list could hold a plume."""
    end_reason = f"the record ends on {EMIT_RECORD_END}"
    return beyond_emit(site) or check_days(
        site, EMIT_RECORD_START, EMIT_RECORD_END, end_reason, EMIT_NO_DATA
    )


def check_emit_scenes(site, today):
    """
    Say on how many days of the site's period EMIT could have taken a scene by today.
    EMIT is still observing, so this record has no last day. Days after today have not
    happened yet, so they do not count.
    """
    return beyond_emit(site) or check_days(
        site, EMIT_RECORD_START, today, not_yet(today), EMIT_NO_DATA
    )


def check_s2_images(site, today):
    """
    Say on how many days of the site's period Sentinel 2 could have taken an image by
    today. Sentinel 2 is still observing, so days after today do not count.
    """
    return check_days(site, S2_RECORD_START, today, not_yet(today))
