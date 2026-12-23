"""Tests for what the EMIT plume record can answer. Every expected number is counted by hand."""
from datetime import date

import pytest

from fluxara_check.coverage import check_emit_record
from fluxara_check.sites import Site


def site(start, end, latitude=32.0):
    return Site("s", latitude, -102.0, date.fromisoformat(start), date.fromisoformat(end))


def test_whole_period_inside_the_record():
    check = check_emit_record(site("2025-01-01", "2025-03-31"))
    assert (check.answer, check.days_in_record) == ("whole", 90)   # 31 + 28 + 31
    assert check.reason == "the whole period is inside the record"


def test_period_that_runs_past_the_end_of_the_record():
    check = check_emit_record(site("2026-07-01", "2026-09-30"))
    assert (check.answer, check.days_in_record) == ("part", 62)    # July 31 + August 31
    assert check.reason == "the record ends on 2026-08-31"


def test_period_that_starts_before_the_record():
    check = check_emit_record(site("2022-08-01", "2022-08-31"))
    assert (check.answer, check.days_in_record) == ("part", 23)    # 9 to 31 August
    assert check.reason == "the record starts on 2022-08-09"


@pytest.mark.parametrize("start, end, reason", [
    ("2026-10-01", "2026-12-31", "the record ends on 2026-08-31"),
    ("2026-09-01", "2026-09-01", "the record ends on 2026-08-31"),
    ("2022-01-01", "2022-06-30", "the record starts on 2022-08-09"),
    ("2022-08-08", "2022-08-08", "the record starts on 2022-08-09"),
])
def test_period_outside_the_record(start, end, reason):
    check = check_emit_record(site(start, end))
    assert (check.answer, check.days_in_record, check.reason) == ("none", 0, reason)


@pytest.mark.parametrize("day", ["2022-08-09", "2026-08-31"])
def test_first_and_last_day_of_the_record_count(day):
    check = check_emit_record(site(day, day))
    assert (check.answer, check.days_in_record) == ("whole", 1)


# The months in which EMIT was switched off: 13 September 2022 to 6 January 2023

def test_period_inside_the_pause_has_no_days():
    check = check_emit_record(site("2022-10-01", "2022-12-31"))
    assert (check.answer, check.days_in_record) == ("none", 0)
    assert check.reason == "EMIT recorded no data from 2022-09-13 to 2023-01-06"


def test_period_that_runs_into_the_pause():
    check = check_emit_record(site("2022-09-01", "2022-09-30"))
    assert (check.answer, check.days_in_record) == ("part", 12)    # 1 to 12 September


def test_both_end_days_of_the_pause_are_lost():
    before = check_emit_record(site("2022-09-12", "2022-09-13"))
    after = check_emit_record(site("2023-01-06", "2023-01-07"))
    assert (before.answer, before.days_in_record) == ("part", 1)
    assert (after.answer, after.days_in_record) == ("part", 1)


def test_period_longer_than_the_whole_record():
    check = check_emit_record(site("2022-01-01", "2026-12-31"))
    # 9 Aug 2022 to 31 Aug 2026 is 1,484 days. The pause takes 116 of them.
    assert (check.answer, check.days_in_record) == ("part", 1368)
    assert check.reason == (
        "the record starts on 2022-08-09 and the record ends on 2026-08-31"
        " and EMIT recorded no data from 2022-09-13 to 2023-01-06"
    )


# Latitude: EMIT data stop at 54 degrees north and south

@pytest.mark.parametrize("latitude", [54.0, -54.0, 0.0, 51.6])
def test_latitude_inside_the_emit_range(latitude):
    check = check_emit_record(site("2025-01-01", "2025-03-31", latitude))
    assert check.answer == "whole"


@pytest.mark.parametrize("latitude", [54.01, -54.01, 57.5, -90.0])
def test_latitude_outside_the_emit_range(latitude):
    check = check_emit_record(site("2025-01-01", "2025-03-31", latitude))
    assert (check.answer, check.days_in_record) == ("none", 0)
    assert check.reason == "EMIT data stop at 54 degrees north and south"
