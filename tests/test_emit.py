"""Tests for asking NASA about plumes near a site. No network: NASA's answers are saved files."""
import json
from datetime import UTC, date, datetime

import pytest
import requests
from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check import emit
from fluxara_check.sites import Site

OLD_ID = "EMIT_L2B_CH4PLM_002_20250922T204933_003374"
NEW_ID = "EMIT_L2B_CH4PLM_002_20260829T090046_006173"

# The middle of the plume in emit_cmr_granules.json, seen on 22 September 2025.
ON_THE_PLUME = Site("texas", 32.2412, -102.0489, date(2025, 9, 1), date(2025, 9, 30))


def one_item(name):
    return load_fixture(name)["items"][0]


def answer(*items, bookmark=None):
    headers = {"CMR-Search-After": bookmark} if bookmark else {}
    return FakeResponse({"hits": len(items), "items": list(items)}, headers=headers)


# What we ask

def test_we_ask_for_the_product_the_period_and_a_box_around_the_site():
    params = emit.search_params(ON_THE_PLUME, 5.0)
    assert params["short_name"] == "EMITL2BCH4PLM"
    assert params["version"] == "002"
    assert params["temporal"] == "2025-09-01T00:00:00Z,2025-09-30T23:59:59Z"
    assert params["sort_key"] == "start_date"
    west, south, east, north = (float(part) for part in params["bounding_box"].split(","))
    assert west < -102.0489 < east
    assert south < 32.2412 < north
    assert north - south == pytest.approx(2 * 5.0 / 111.195, abs=1e-4)


def test_the_question_goes_to_nasa_with_our_name_and_a_time_limit(tmp_path):
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"))])
    emit.find_plumes(http, ON_THE_PLUME, 5.0, tmp_path)
    url, keywords = http.calls[0]
    assert url == "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
    assert keywords["params"] == emit.search_params(ON_THE_PLUME, 5.0)
    assert keywords["headers"] == {"Client-Id": "fluxara-check"}
    assert keywords["timeout"] == 60


# Pages

def test_a_page_that_is_not_full_is_the_last_one(tmp_path):
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"), bookmark='["abc"]')])
    items, pages = emit.fetch_items(http, {}, tmp_path)
    assert (len(items), pages, len(http.calls)) == (1, 1, 1)


def test_full_pages_are_followed_by_their_bookmark(tmp_path, monkeypatch):
    monkeypatch.setattr(emit, "PAGE_SIZE", 1)
    http = FakeHTTP([
        answer(one_item("emit_cmr_granules.json"), bookmark='["one"]'),
        answer(one_item("emit_cmr_newest.json"), bookmark='["two"]'),
        answer(),
    ])
    items, pages = emit.fetch_items(http, {"page_size": 1}, tmp_path)
    assert [item["umm"]["GranuleUR"] for item in items] == [OLD_ID, NEW_ID]
    assert pages == 3
    assert [call[1]["headers"].get("CMR-Search-After") for call in http.calls] == [None, '["one"]', '["two"]']


def test_a_full_page_without_a_bookmark_ends_the_search(tmp_path, monkeypatch):
    monkeypatch.setattr(emit, "PAGE_SIZE", 1)
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"))])
    items, pages = emit.fetch_items(http, {}, tmp_path)
    assert (len(items), pages) == (1, 1)


def test_every_page_is_saved_exactly_as_nasa_sent_it(tmp_path, monkeypatch):
    monkeypatch.setattr(emit, "PAGE_SIZE", 1)
    answers = [answer(one_item("emit_cmr_granules.json"), bookmark='["one"]'), answer()]
    emit.fetch_items(FakeHTTP(answers), {}, tmp_path / "deep" / "folder")
    saved = sorted((tmp_path / "deep" / "folder").iterdir())
    assert [path.name for path in saved] == ["page_0001.json", "page_0002.json"]
    assert [path.read_bytes() for path in saved] == [reply.content for reply in answers]
    assert json.loads(saved[0].read_text(encoding="utf-8"))["items"][0]["umm"]["GranuleUR"] == OLD_ID


def test_an_error_from_nasa_stops_the_search(tmp_path):
    http = FakeHTTP([FakeResponse({"errors": ["too busy"]}, status=503)])
    with pytest.raises(requests.HTTPError, match="503"):
        emit.fetch_items(http, {}, tmp_path)
    assert list(tmp_path.iterdir()) == []      # a failed page is not saved as if it were data


# Reading one plume

def test_parse_a_real_plume():
    plume = emit.parse_plume(one_item("emit_cmr_granules.json"))
    assert plume["granule_id"] == OLD_ID
    assert plume["observed_at"] == datetime(2025, 9, 22, 20, 49, 33, tzinfo=UTC)
    assert plume["revision_date"] == datetime(2026, 2, 4, 17, 31, 2, 516000, tzinfo=UTC)
    assert plume["plume_id"] == "3374"
    assert plume["cloud_cover_pct"] == 9
    assert plume["software_version"] == "v0.1.2"
    assert plume["cmr_concept_id"] == "G3961087459-LPCLOUD"
    assert plume["metadata_url"].startswith("https://")
    assert plume["metadata_url"].endswith("EMIT_L2B_CH4PLMMETA_002_20250922T204933_003374.json")
    assert plume["quicklook_url"].endswith("EMIT_L2B_CH4PLM_002_20250922T204933_003374.png")
    assert len(plume["outlines"]) == 1
    assert len(plume["outlines"][0]) == 35
    assert plume["outlines"][0][0] == (-102.05006, 32.24679)     # (longitude, latitude)


def test_cloud_cover_of_zero_stays_zero():
    plume = emit.parse_plume(one_item("emit_cmr_newest.json"))
    assert plume["granule_id"] == NEW_ID
    assert plume["cloud_cover_pct"] == 0
    assert plume["observed_at"] == datetime(2026, 8, 29, 9, 0, 46, tzinfo=UTC)


def test_the_metadata_link_does_not_depend_on_the_order_of_links():
    item = one_item("emit_cmr_newest.json")
    item["umm"]["RelatedUrls"].reverse()
    plume = emit.parse_plume(item)
    assert plume["metadata_url"].startswith("https://")
    assert plume["metadata_url"].endswith("EMIT_L2B_CH4PLMMETA_002_20260829T090046_006173.json")


@pytest.mark.parametrize("part", ["SpatialExtent", "TemporalExtent"])
def test_a_plume_without_outline_or_time_cannot_be_read(part):
    item = one_item("emit_cmr_granules.json")
    item["umm"][part] = {}
    assert emit.parse_plume(item) is None


# Plumes near a site

def test_a_site_inside_the_outline_finds_the_plume_at_distance_zero(tmp_path):
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"))])
    plumes, counts = emit.find_plumes(http, ON_THE_PLUME, 5.0, tmp_path)
    assert [(plume["granule_id"], plume["distance_km"]) for plume in plumes] == [(OLD_ID, 0.0)]
    assert counts == {"pages": 1, "in_box": 1, "within_radius": 1, "skipped": []}


def test_distance_is_measured_to_the_outline(tmp_path):
    # 0.03 degrees east of the outline's eastern edge at -102.04193: about 2.82 km.
    site = Site("east", 32.2412, -102.01193, date(2025, 9, 1), date(2025, 9, 30))
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"))])
    plumes, _ = emit.find_plumes(http, site, 5.0, tmp_path)
    assert plumes[0]["distance_km"] == pytest.approx(2.82, abs=0.03)
    assert plumes[0]["distance_km"] == round(plumes[0]["distance_km"], 3)


def test_a_plume_in_the_box_but_beyond_the_radius_is_left_out(tmp_path):
    site = Site("east", 32.2412, -102.01193, date(2025, 9, 1), date(2025, 9, 30))
    http = FakeHTTP([answer(one_item("emit_cmr_granules.json"))])
    plumes, counts = emit.find_plumes(http, site, 2.0, tmp_path)
    assert plumes == []
    assert counts == {"pages": 1, "in_box": 1, "within_radius": 0, "skipped": []}


def test_a_plume_that_cannot_be_read_is_counted_and_named(tmp_path):
    broken = one_item("emit_cmr_granules.json")
    broken["umm"]["GranuleUR"] = "BROKEN"
    broken["umm"]["SpatialExtent"] = {}
    http = FakeHTTP([answer(broken, one_item("emit_cmr_granules.json"))])
    plumes, counts = emit.find_plumes(http, ON_THE_PLUME, 5.0, tmp_path)
    assert [plume["granule_id"] for plume in plumes] == [OLD_ID]
    assert counts == {"pages": 1, "in_box": 2, "within_radius": 1, "skipped": ["BROKEN"]}


def test_plumes_come_back_oldest_first(tmp_path):
    later = one_item("emit_cmr_granules.json")
    later["umm"]["GranuleUR"] = "LATER"
    later["umm"]["TemporalExtent"] = {"SingleDateTime": "2025-09-29T10:00:00Z"}
    http = FakeHTTP([answer(later, one_item("emit_cmr_granules.json"))])
    plumes, _ = emit.find_plumes(http, ON_THE_PLUME, 5.0, tmp_path)
    assert [plume["granule_id"] for plume in plumes] == [OLD_ID, "LATER"]
