"""Tests for the days on which EMIT could have taken a scene. This record has no last day."""
from datetime import date

import pytest

from fluxara_check.coverage import check_emit_record, check_emit_scenes
from fluxara_check.sites import Site

TODAY = date(2026, 12, 23)
NOT_YET = "days after 2026-12-23 had not happened when this run was made"


def site(start, end, latitude=32.0):
    return Site("s", latitude, -102.0, date.fromisoformat(start), date.fromisoformat(end))


def test_scenes_go_on_after_the_plume_list_ends():
    late = site("2026-10-01", "2026-11-30")
    assert check_emit_record(late).answer == "none"
    scenes = check_emit_scenes(late, TODAY)
    assert (scenes.answer, scenes.days_in_record) == ("whole", 61)
    assert scenes.reason == "the whole period is inside the record"


def test_a_period_across_the_end_of_the_plume_list_is_whole_for_scenes():
    across = site("2026-08-01", "2026-09-30")
    assert (check_emit_record(across).answer, check_emit_record(across).days_in_record) == ("part", 31)
    scenes = check_emit_scenes(across, TODAY)
    assert (scenes.answer, scenes.days_in_record) == ("whole", 61)


def test_days_after_today_do_not_count():
    running = check_emit_scenes(site("2026-10-01", "2026-12-31"), TODAY)
    assert (running.answer, running.days_in_record) == ("part", 84)  # 1 October to 23 December
    assert running.reason == NOT_YET
    to_come = check_emit_scenes(site("2027-01-01", "2027-03-31"), TODAY)
    assert (to_come.answer, to_come.days_in_record, to_come.reason) == ("none", 0, NOT_YET)
    today_only = check_emit_scenes(site("2026-12-23", "2026-12-23"), TODAY)
    assert (today_only.answer, today_only.days_in_record) == ("whole", 1)


def test_scenes_start_with_emit():
    check = check_emit_scenes(site("2022-08-01", "2022-08-31"), TODAY)
    assert (check.answer, check.days_in_record) == ("part", 23)  # 9 to 31 August
    assert check.reason == "the record starts on 2022-08-09"


def test_scenes_have_the_same_pause():
    inside = check_emit_scenes(site("2022-10-01", "2022-12-31"), TODAY)
    assert (inside.answer, inside.days_in_record) == ("none", 0)
    assert inside.reason == "EMIT recorded no data from 2022-09-13 to 2023-01-06"
    into = check_emit_scenes(site("2022-09-01", "2022-09-30"), TODAY)
    assert (into.answer, into.days_in_record) == ("part", 12)  # 1 to 12 September


@pytest.mark.parametrize("latitude", [54.01, -60.0])
def test_scenes_have_the_same_latitude_limit(latitude):
    check = check_emit_scenes(site("2026-10-01", "2026-11-30", latitude), TODAY)
    assert (check.answer, check.days_in_record) == ("none", 0)
    assert check.reason == "EMIT data stop at 54 degrees north and south"
