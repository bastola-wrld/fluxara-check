"""Tests for the days on which Sentinel 2 could have taken an image of a site."""
from datetime import date

from fluxara_check.coverage import S2_RECORD_START, check_emit_scenes, check_s2_images
from fluxara_check.sites import Site

TODAY = date(2026, 12, 23)
NOT_YET = "days after 2026-12-23 had not happened when this run was made"


def site(start, end, latitude=31.8):
    return Site("s", latitude, 6.0, date.fromisoformat(start), date.fromisoformat(end))


def test_a_period_in_the_past_is_whole():
    check = check_s2_images(site("2025-09-01", "2025-09-30"), TODAY)
    assert (check.answer, check.days_in_record) == ("whole", 30)
    assert check.reason == "the whole period is inside the record"


def test_days_after_today_do_not_count():
    running = check_s2_images(site("2026-10-01", "2026-12-31"), TODAY)
    assert (running.answer, running.days_in_record, running.reason) == ("part", 84, NOT_YET)
    to_come = check_s2_images(site("2027-01-01", "2027-03-31"), TODAY)
    assert (to_come.answer, to_come.days_in_record, to_come.reason) == ("none", 0, NOT_YET)
    today_only = check_s2_images(site("2026-12-23", "2026-12-23"), TODAY)
    assert (today_only.answer, today_only.days_in_record) == ("whole", 1)


def test_the_record_starts_with_the_first_image_in_the_catalogue():
    assert S2_RECORD_START == date(2015, 6, 27)
    before = check_s2_images(site("2014-01-01", "2014-12-31"), TODAY)
    assert (before.answer, before.days_in_record) == ("none", 0)
    assert before.reason == "the record starts on 2015-06-27"
    across = check_s2_images(site("2015-06-01", "2015-07-31"), TODAY)
    assert (across.answer, across.days_in_record) == ("part", 35)  # 27 June to 31 July
    assert across.reason == "the record starts on 2015-06-27"


def test_what_stops_emit_does_not_stop_sentinel_2():
    # EMIT recorded nothing in these months. Sentinel 2 did.
    pause = site("2022-10-01", "2022-12-31")
    assert check_emit_scenes(pause, TODAY).answer == "none"
    assert (check_s2_images(pause, TODAY).answer, check_s2_images(pause, TODAY).days_in_record) == ("whole", 92)
    # EMIT never sees this far north. The catalogue holds Sentinel 2 images there.
    north = site("2025-06-01", "2025-06-30", latitude=57.5)
    assert check_emit_scenes(north, TODAY).answer == "none"
    assert (check_s2_images(north, TODAY).answer, check_s2_images(north, TODAY).days_in_record) == ("whole", 30)
