"""Tests for the times EMIT looked at a site. No network: NASA's answers are saved files."""
from datetime import UTC, date, datetime, timedelta

from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check import emit_scenes
from fluxara_check.geometry import distance_to_outline_km
from fluxara_check.sites import Site

OLD_ID = "EMIT_L2B_CH4ENH_002_20250922T204933_2526514_006"
NEW_ID = "EMIT_L2B_CH4ENH_003_20250922T204933"
STARTED = datetime(2025, 9, 22, 20, 49, 33, tzinfo=UTC)

# The site of the first demo plume. Both versions of the scene hold it.
TEXAS = Site("texas", 32.2412, -102.0489, date(2025, 9, 1), date(2025, 9, 30))
# A place that only the wider outline of version 002 holds. Version 003 misses it by 6 km.
AT_THE_EDGE = Site("edge", 32.60, -101.95, date(2025, 9, 1), date(2025, 9, 30))


def scene(version):
    return load_fixture(f"emit_enh_{version}.json")["items"][0]


def answer(*items):
    return FakeResponse({"hits": len(items), "items": list(items)})


def both_versions():
    return FakeHTTP([answer(scene("002")), answer(scene("003"))])


# What we ask

def test_we_ask_for_scenes_of_one_version_in_the_period_around_the_site():
    params = emit_scenes.scene_params(TEXAS, "003")
    assert params["short_name"] == "EMITL2BCH4ENH"
    assert params["version"] == "003"
    assert params["temporal"] == "2025-09-01T00:00:00Z,2025-09-30T23:59:59Z"
    west, south, east, north = (float(part) for part in params["bounding_box"].split(","))
    assert west < -102.0489 < east
    assert south < 32.2412 < north
    assert 0.53 < north - south < 0.55  # 30 kilometres each way


def test_the_search_reaches_the_newer_outline_from_anywhere_inside_the_older_one():
    # When version 002 holds a site, the search must also find the version 003 entry of
    # the same scene. If it did not, the older outline would decide. So the search has to
    # reach further than the older outline sticks out, and that is furthest at a corner.
    old = emit_scenes.parse_scene(scene("002"))["outlines"][0]
    new = emit_scenes.parse_scene(scene("003"))["outlines"][0]
    sticks_out = max(distance_to_outline_km(latitude, longitude, new) for longitude, latitude in old)
    assert 15.0 < sticks_out < 15.5
    assert sticks_out * 1.9 < emit_scenes.SEARCH_MARGIN_KM
    # The newer outline lies inside the older one, to within a few metres.
    assert all(distance_to_outline_km(latitude, longitude, old) < 0.01 for longitude, latitude in new)


def test_both_versions_are_asked_and_their_pages_kept_apart(tmp_path):
    http = both_versions()
    emit_scenes.find_looks(http, TEXAS, tmp_path)
    assert [call[1]["params"]["version"] for call in http.calls] == ["002", "003"]
    saved = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*.json"))
    assert saved == ["v002/page_0001.json", "v003/page_0001.json"]


def test_version_002_is_not_asked_about_a_period_after_its_end(tmp_path):
    late = Site("late", 31.8, 6.0, date(2026, 10, 1), date(2026, 12, 31))
    http = FakeHTTP([answer()])
    looks, counts = emit_scenes.find_looks(http, late, tmp_path)
    assert [call[1]["params"]["version"] for call in http.calls] == ["003"]
    assert (looks, counts["looks"]) == ([], 0)


# Reading one scene

def test_parse_a_real_scene_of_version_002():
    parsed = emit_scenes.parse_scene(scene("002"))
    assert parsed["granule_id"] == OLD_ID
    assert parsed["started_at"] == STARTED
    assert parsed["ended_at"] == STARTED + timedelta(seconds=12)
    assert parsed["cloud_cover_pct"] == 77
    assert (parsed["orbit"], parsed["scene"], parsed["solar_zenith"]) == ("2526514", "6", "44.26")
    assert parsed["quicklook_url"].endswith(f"{OLD_ID}.png")
    assert len(parsed["outlines"]) == 1
    assert len(parsed["outlines"][0]) == 5


def test_parse_a_real_scene_of_version_003():
    parsed = emit_scenes.parse_scene(scene("003"))
    assert parsed["granule_id"] == NEW_ID
    assert parsed["started_at"] == STARTED
    assert parsed["cloud_cover_pct"] == 9
    assert parsed["quicklook_url"].endswith(f"{NEW_ID}.png")


def test_a_scene_without_outline_or_time_cannot_be_read():
    for part in ("SpatialExtent", "TemporalExtent"):
        item = scene("003")
        item["umm"][part] = {}
        assert emit_scenes.parse_scene(item) is None


# Looks

def test_two_versions_of_one_scene_are_one_look(tmp_path):
    looks, counts = emit_scenes.find_looks(both_versions(), TEXAS, tmp_path)
    assert len(looks) == 1
    look = looks[0]
    assert look["started_at"] == STARTED
    assert look["ended_at"] == STARTED + timedelta(seconds=12)
    assert (look["granule_v002"], look["granule_v003"]) == (OLD_ID, NEW_ID)
    assert (look["cloud_cover_v002"], look["cloud_cover_v003"]) == (77, 9)  # NASA's two answers
    assert (look["orbit"], look["scene"]) == ("2526514", "6")
    assert look["quicklook_url"].endswith(f"{NEW_ID}.png")  # the newer picture
    assert look["plumes_within_radius"] == 0
    assert counts == {
        "pages": 2, "entries": 2, "outside_outline": 0, "skipped": [], "looks": 1, "version_002_only": 0,
    }


def test_a_scene_known_in_one_version_only_is_still_a_look(tmp_path):
    only_old, counts = emit_scenes.find_looks(FakeHTTP([answer(scene("002")), answer()]), TEXAS, tmp_path / "a")
    assert (only_old[0]["granule_v002"], only_old[0]["granule_v003"]) == (OLD_ID, None)
    assert (only_old[0]["cloud_cover_v002"], only_old[0]["cloud_cover_v003"]) == (77, None)
    assert counts["version_002_only"] == 1  # this look rests on the older outline
    only_new, counts = emit_scenes.find_looks(FakeHTTP([answer(), answer(scene("003"))]), TEXAS, tmp_path / "b")
    assert (only_new[0]["granule_v002"], only_new[0]["granule_v003"]) == (None, NEW_ID)
    assert counts["version_002_only"] == 0


def test_the_newer_outline_decides_if_the_scene_holds_the_site(tmp_path):
    looks, counts = emit_scenes.find_looks(both_versions(), AT_THE_EDGE, tmp_path / "both")
    assert looks == []
    assert counts["outside_outline"] == 1
    # With version 002 alone its wider outline is all we have, and it holds the place.
    looks, _ = emit_scenes.find_looks(FakeHTTP([answer(scene("002")), answer()]), AT_THE_EDGE, tmp_path / "old")
    assert len(looks) == 1


def test_looks_come_back_oldest_first(tmp_path):
    later = scene("003")
    later["umm"]["GranuleUR"] = "EMIT_L2B_CH4ENH_003_20250926T101500"
    later["umm"]["TemporalExtent"]["RangeDateTime"] = {
        "BeginningDateTime": "2025-09-26T10:15:00Z", "EndingDateTime": "2025-09-26T10:15:12Z",
    }
    http = FakeHTTP([answer(scene("002")), answer(later, scene("003"))])
    looks, counts = emit_scenes.find_looks(http, TEXAS, tmp_path)
    assert [look["started_at"].day for look in looks] == [22, 26]
    assert counts["entries"] == 3


def test_a_scene_that_cannot_be_read_is_counted_and_named(tmp_path):
    broken = scene("003")
    broken["umm"]["GranuleUR"] = "BROKEN"
    broken["umm"]["SpatialExtent"] = {}
    looks, counts = emit_scenes.find_looks(FakeHTTP([answer(), answer(broken, scene("003"))]), TEXAS, tmp_path)
    assert len(looks) == 1
    assert counts["skipped"] == ["BROKEN"]


# Plumes and looks

def look_at(moment):
    return {"started_at": moment, "plumes_within_radius": 0}


def test_a_plume_belongs_to_the_look_of_the_same_pass():
    looks = [look_at(STARTED), look_at(STARTED + timedelta(days=4))]
    plumes = [{"observed_at": STARTED}, {"observed_at": STARTED + timedelta(seconds=40)}]
    assert emit_scenes.link_plumes(looks, plumes) == []
    assert [look["plumes_within_radius"] for look in looks] == [2, 0]


def test_a_plume_goes_to_the_nearest_of_two_scenes_in_one_pass():
    looks = [look_at(STARTED), look_at(STARTED + timedelta(seconds=12))]
    emit_scenes.link_plumes(looks, [{"observed_at": STARTED + timedelta(seconds=11)}])
    assert [look["plumes_within_radius"] for look in looks] == [0, 1]


def test_a_plume_from_another_pass_belongs_to_no_look():
    looks = [look_at(STARTED)]
    stray = {"observed_at": STARTED + timedelta(minutes=93)}  # one orbit later
    assert emit_scenes.link_plumes(looks, [stray]) == [stray]
    assert looks[0]["plumes_within_radius"] == 0
