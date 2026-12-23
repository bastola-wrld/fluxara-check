"""Tests for the Sentinel 2 images of a site. No network: the catalogue's answers are saved files."""
import copy
import json
from datetime import UTC, date, datetime

import pytest
import requests
from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check import sentinel2
from fluxara_check.sites import Site

TODAY = date(2026, 12, 23)
# The third demo site. The two saved pages are the catalogue's real answer for it.
HASSI = Site("hassi", 31.8, 6.0, date(2026, 10, 1), date(2026, 12, 31))
# A place 3 km west of the edge of tile 32SKA. Tile 31SGR still holds it.
WEST = Site("west", 31.8, 5.80, date(2026, 10, 1), date(2026, 12, 31))
NEWEST = "S2C_MSIL1C_20261223T101431_N0513_R022_T32SKA_20261223T120816"
SEARCH = "https://stac.dataspace.copernicus.eu/v1/search"
# Made for the tests: the answer after the last image.
LAST_PAGE = {"type": "FeatureCollection", "features": [], "links": [], "numberReturned": 0}


def page(number):
    return load_fixture(f"s2_small_page{number}.json")


def real_features():
    """The four real entries: the passes of 23 and 21 December 2026, two tiles each."""
    return page(1)["features"] + page(2)["features"]


def answer(*features, links=()):
    """An answer made for a test, with these entries on one page."""
    return FakeResponse({"type": "FeatureCollection", "features": list(features), "links": list(links)})


def catalogue(*features):
    """A fake catalogue that sends these entries on one page."""
    return FakeHTTP([answer(*features)])


def two_real_pages():
    return FakeHTTP([FakeResponse(page(1)), FakeResponse(page(2)), FakeResponse(LAST_PAGE)])


def next_link(address, method="GET"):
    return {"rel": "next", "type": "application/geo+json", "method": method, "href": address}


def other_strip(feature):
    """
    A second image of the same tile in the same pass, made for the tests from a real
    entry: another product time in its name, another strip and another cloud cover.
    The real case, seen on 23 Dec 2026: for the pass of 2025-09-13T17:37:21Z the catalogue
    holds two Sentinel 2A images each of tiles 13SGR and 14SKA, with names that end in
    20250913T223037 and 20250914T001823 and with different cloud cover.
    """
    twin = copy.deepcopy(feature)
    twin["id"] = feature["id"][:-15] + "20261221T154210"
    twin["properties"]["eopf:datastrip_id"] = "S2B_OPER_MSI_L1C_DS_2BPS_20261221T154210_S20261221T102358_N05.13"
    twin["properties"]["processing:datetime"] = "2026-12-21T15:42:10.000000Z"
    twin["properties"]["eo:cloud_cover"] = 3.2
    return twin


# What we ask

def test_we_ask_for_level_1c_images_in_a_small_box_around_the_site():
    params = sentinel2.image_params(HASSI, date(2027, 6, 1))
    assert params["collections"] == "sentinel-2-l1c"
    assert params["limit"] == 100
    # Up to the midnight after the last day, so that the last second is not lost.
    assert params["datetime"] == "2026-10-01T00:00:00Z/2027-01-01T00:00:00Z"
    west, south, east, north = (float(part) for part in params["bbox"].split(","))
    assert west < 6.0 < east
    assert south < 31.8 < north
    assert 0.017 < north - south < 0.019  # one kilometre each way


def test_days_after_today_are_not_asked_for():
    params = sentinel2.image_params(HASSI, TODAY)
    assert params["datetime"] == "2026-10-01T00:00:00Z/2026-12-24T00:00:00Z"


def test_the_box_is_written_the_way_the_catalogue_answered_it():
    # The real answer names the question it answered. Ours has the same collection and box.
    asked = sentinel2.image_params(HASSI, TODAY)
    link = next(link for link in page(1)["links"] if link["rel"] == "next")
    assert link["href"].startswith(f"{SEARCH}?collections={asked['collections']}&bbox={asked['bbox']}&")


@pytest.mark.parametrize("longitude", [179.999, -179.999, 180.0, -180.0])
def test_a_box_at_the_date_line_stays_on_the_side_of_the_site(longitude):
    fiji = Site("fiji", -17.0, longitude, date(2026, 10, 1), date(2026, 10, 31))
    west, south, east, north = (float(part) for part in sentinel2.image_params(fiji, TODAY)["bbox"].split(","))
    assert -180.0 <= west <= longitude <= east <= 180.0
    assert 0.009 < east - west < 0.02
    assert south < -17.0 < north


# Reading the pages

def test_pages_are_followed_and_kept_as_they_came(tmp_path):
    http = two_real_pages()
    features, pages = sentinel2.fetch_features(http, sentinel2.image_params(HASSI, TODAY), tmp_path)
    assert (len(features), pages) == (4, 3)

    first, second, third = http.calls
    assert first[0] == SEARCH
    assert first[1]["params"]["limit"] == 100
    assert first[1]["headers"] == {"User-Agent": "fluxara-check"}
    assert first[1]["timeout"] == 60
    # The catalogue names the next page itself, and its address is used as it stands.
    assert second[0] == next(link["href"] for link in page(1)["links"] if link["rel"] == "next")
    assert second[0].endswith("&token=next:sentinel-2-l1c:S2C_MSIL1C_20261223T101431_N0513_R022_T31SGR_20261223T120816")
    assert second[1]["params"] is None
    assert third[0].endswith("&token=next:sentinel-2-l1c:S2B_MSIL1C_20261221T102339_N0513_R065_T31SGR_20261221T135444")
    assert second[1]["headers"] == third[1]["headers"] == {"User-Agent": "fluxara-check"}

    assert sorted(path.name for path in tmp_path.iterdir()) == ["page_0001.json", "page_0002.json", "page_0003.json"]
    assert json.loads((tmp_path / "page_0002.json").read_text(encoding="utf-8")) == page(2)


def test_a_page_without_a_next_link_is_the_last(tmp_path):
    http = catalogue(*real_features())
    features, pages = sentinel2.fetch_features(http, {}, tmp_path)
    assert (len(features), pages, len(http.calls)) == (4, 1, 1)


def test_an_empty_page_is_the_last_even_when_it_names_a_next_one(tmp_path):
    http = FakeHTTP([answer(links=[next_link(SEARCH + "?token=next:1")])])
    features, pages = sentinel2.fetch_features(http, {}, tmp_path)
    assert (features, pages, len(http.calls)) == ([], 1, 1)


@pytest.mark.parametrize("payload", [{"code": "NotFound"}, ["an entry"], {"features": "many"}])
def test_an_answer_without_a_list_of_images_is_refused(tmp_path, payload):
    http = FakeHTTP([FakeResponse(payload)])
    with pytest.raises(sentinel2.CatalogueError, match="no list of images"):
        sentinel2.fetch_features(http, {}, tmp_path)
    # Even this answer is kept, so that it can be looked at.
    assert [path.name for path in tmp_path.iterdir()] == ["page_0001.json"]


def test_a_next_link_that_leaves_the_catalogue_is_refused(tmp_path):
    http = FakeHTTP([answer(*real_features(), links=[next_link("https://example.org/v1/search?token=1")])])
    with pytest.raises(sentinel2.CatalogueError, match="leaves the catalogue"):
        sentinel2.fetch_features(http, {}, tmp_path)
    assert len(http.calls) == 1


def test_a_next_link_that_is_not_a_plain_link_is_refused(tmp_path):
    http = FakeHTTP([answer(*real_features(), links=[next_link(SEARCH + "?token=1", method="POST")])])
    with pytest.raises(sentinel2.CatalogueError, match="not a plain link"):
        sentinel2.fetch_features(http, {}, tmp_path)
    assert len(http.calls) == 1


def test_the_same_next_page_twice_is_refused(tmp_path):
    one, two, *_ = real_features()
    again = next_link(SEARCH + "?token=next:1")
    http = FakeHTTP([answer(one, links=[again]), answer(two, links=[again])])
    with pytest.raises(sentinel2.CatalogueError, match="same next page twice"):
        sentinel2.fetch_features(http, {}, tmp_path)
    assert len(http.calls) == 2


def test_paging_stops_after_too_many_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(sentinel2, "MOST_PAGES", 2)
    one, two, three, _ = real_features()
    http = FakeHTTP([
        answer(one, links=[next_link(SEARCH + "?token=next:1")]),
        answer(two, links=[next_link(SEARCH + "?token=next:2")]),
        answer(three),
    ])
    with pytest.raises(sentinel2.CatalogueError, match="more than 2 pages"):
        sentinel2.fetch_features(http, {}, tmp_path)
    assert len(http.calls) == 2


def test_an_error_from_the_catalogue_stops_the_search_and_keeps_the_pages(tmp_path):
    http = FakeHTTP([FakeResponse(page(1)), FakeResponse({}, status=503)])
    with pytest.raises(requests.HTTPError):
        sentinel2.fetch_features(http, {}, tmp_path)
    assert [path.name for path in tmp_path.iterdir()] == ["page_0001.json"]


# Outlines

def test_outer_rings_reads_one_shape_or_several():
    square = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
    hole = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.4]]
    far = [[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 5.0]]
    corners = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)]
    assert sentinel2.outer_rings({"type": "Polygon", "coordinates": [square, hole]}) == [corners]
    two = sentinel2.outer_rings({"type": "MultiPolygon", "coordinates": [[square, hole], [far]]})
    assert two == [corners, [(5.0, 5.0), (6.0, 5.0), (6.0, 6.0), (5.0, 5.0)]]
    assert sentinel2.outer_rings({"type": "Point", "coordinates": [0.0, 0.0]}) == []
    assert sentinel2.outer_rings(None) == []


def test_depth_inside_is_the_distance_to_the_nearest_edge():
    # A box of 0.4 by 0.2 degrees on the equator. One degree is 111.195 km.
    ring = [(-0.2, -0.1), (0.2, -0.1), (0.2, 0.1), (-0.2, 0.1), (-0.2, -0.1)]
    middle = Site("s", 0.0, 0.0, date(2026, 1, 1), date(2026, 1, 2))
    assert sentinel2.depth_inside_km(middle, ring) == pytest.approx(11.1195, abs=0.001)
    near_the_east = Site("s", 0.0, 0.15, date(2026, 1, 1), date(2026, 1, 2))
    assert sentinel2.depth_inside_km(near_the_east, ring) == pytest.approx(5.5598, abs=0.001)
    outside = Site("s", 0.0, 0.3, date(2026, 1, 1), date(2026, 1, 2))
    assert sentinel2.depth_inside_km(outside, ring) is None


def test_depth_inside_agrees_with_the_ellipsoid_for_a_real_outline():
    # This outline has nine corners, because the edge of the satellite's view cuts the tile.
    ring = sentinel2.outer_rings(page(1)["features"][0]["geometry"])[0]
    assert len(ring) == 9
    # Checked on 23 Dec 2026 against distances on the WGS84 ellipsoid: 15.99 km, and for
    # forty places in four real outlines never more than 0.09 km apart.
    assert sentinel2.depth_inside_km(HASSI, ring) == pytest.approx(15.99, abs=0.1)
    assert sentinel2.depth_inside_km(WEST, ring) is None


# Reading one image

def test_a_real_entry_is_read_as_the_catalogue_gives_it():
    image = sentinel2.parse_image(page(1)["features"][0])
    rings = image.pop("rings")
    assert [len(ring) for ring in rings] == [9]
    files = image.pop("files")
    product = "https://download.dataspace.copernicus.eu/odata/v1/Products(c9bef7fc-f3a0-4a33-ac65-4da0783ffb8a)/"
    assert all(address.startswith(product) for address in files.values())
    assert files["B11"].endswith("_B11.jp2)/$value")
    assert files["B12"].endswith("_B12.jp2)/$value")
    assert files["metadata"].endswith("Nodes(MTD_TL.xml)/$value")
    assert image == {
        "sensed_at": datetime(2026, 12, 23, 10, 14, 31, 25000, tzinfo=UTC),
        "platform": "sentinel-2c",
        "relative_orbit": 22,
        "tile": "32SKA",
        "cloud_cover_tile_pct": 47.47,
        "sun_elevation_deg": 31.995678303302,
        "product_id": NEWEST,
        "datastrip_id": "S2C_OPER_MSI_L1C_DS_2CPS_20261223T120816_S20261223T101452_N05.13",
        "datatake_id": "GS2C_20261223T101431_012004_N05.13",
        "processing_version": "05.13",
        "processed_at": datetime(2026, 12, 23, 12, 8, 16, tzinfo=UTC),
    }


def test_the_time_of_an_image_is_the_start_of_the_recording_in_its_name():
    # ESA's naming rules: the first date in a product name is the start of the recording.
    for feature in real_features():
        image = sentinel2.parse_image(feature)
        parts = image["product_id"].split("_")
        assert image["sensed_at"].strftime("%Y%m%dT%H%M%S") == parts[2]
        assert f"R{image['relative_orbit']:03d}" == parts[4]
        assert "T" + image["tile"] == parts[5]


def test_the_two_tiles_of_one_pass_have_the_same_time_and_their_own_cloud_cover():
    first, second = (sentinel2.parse_image(feature) for feature in page(1)["features"])
    assert (first["tile"], second["tile"]) == ("32SKA", "31SGR")
    assert first["sensed_at"] == second["sensed_at"]
    assert (first["cloud_cover_tile_pct"], second["cloud_cover_tile_pct"]) == (47.47, 42.99)


@pytest.mark.parametrize("missing", ["id", "geometry", "datetime", "platform", "grid:code"])
def test_an_entry_without_a_part_we_need_is_not_an_image(missing):
    feature = page(1)["features"][0]
    if missing in feature:
        del feature[missing]
    else:
        del feature["properties"][missing]
    assert sentinel2.parse_image(feature) is None


@pytest.mark.parametrize(("part", "value"), [("id", ["a", "list"]), ("platform", 2), ("datetime", 20261223)])
def test_an_entry_with_a_part_of_the_wrong_kind_is_not_an_image(part, value):
    feature = page(1)["features"][0]
    if part in feature:
        feature[part] = value
    else:
        feature["properties"][part] = value
    assert sentinel2.parse_image(feature) is None


# The images of a site

def test_the_real_pages_give_four_images_of_two_passes(tmp_path):
    images, counts = sentinel2.find_images(two_real_pages(), HASSI, TODAY, tmp_path)
    # Oldest first, though the catalogue sends the newest first.
    assert [
        (str(image["sensed_at"].date()), image["platform"], image["tile"], image["edge_km"], image["tile_products"])
        for image in images
    ] == [
        ("2026-12-21", "sentinel-2b", "31SGR", 25.7, 1),
        ("2026-12-21", "sentinel-2b", "32SKA", 16.0, 1),
        ("2026-12-23", "sentinel-2c", "31SGR", 24.4, 1),
        ("2026-12-23", "sentinel-2c", "32SKA", 16.0, 1),
    ]
    assert images[3]["product_id"] == NEWEST
    assert all("rings" not in image for image in images)
    assert counts == {
        "asked": sentinel2.image_params(HASSI, TODAY),
        "pages": 3,
        "entries": 4,
        "skipped": [],
        "repeated": 0,
        "outside_period": 0,
        "outside_outline": 0,
        "images": 4,
        "passes": 2,
        "days": 2,
        "tiles_with_several_images": 0,
    }


def test_a_tile_whose_outline_misses_the_site_is_left_out(tmp_path):
    # The catalogue answers by a box around the site, so a neighbouring tile can come too.
    images, counts = sentinel2.find_images(catalogue(*real_features()), WEST, TODAY, tmp_path)
    assert [image["tile"] for image in images] == ["31SGR", "31SGR"]
    assert (counts["entries"], counts["outside_outline"], counts["images"], counts["passes"]) == (4, 2, 2, 2)


def test_only_the_days_asked_about_count(tmp_path):
    # The search runs to the midnight after the last day, so every day is checked here.
    until_the_22nd = Site("hassi", 31.8, 6.0, date(2026, 10, 1), date(2026, 12, 22))
    images, counts = sentinel2.find_images(catalogue(*real_features()), until_the_22nd, TODAY, tmp_path)
    assert {str(image["sensed_at"].date()) for image in images} == {"2026-12-21"}
    assert (counts["outside_period"], counts["images"], counts["days"]) == (2, 2, 1)

    from_the_22nd = Site("hassi", 31.8, 6.0, date(2026, 12, 22), date(2026, 12, 31))
    images, counts = sentinel2.find_images(catalogue(*real_features()), from_the_22nd, TODAY, tmp_path)
    assert {str(image["sensed_at"].date()) for image in images} == {"2026-12-23"}
    assert (counts["outside_period"], counts["images"], counts["days"]) == (2, 2, 1)


def test_days_after_today_do_not_count(tmp_path):
    http = catalogue(*real_features())
    images, counts = sentinel2.find_images(http, HASSI, date(2026, 12, 22), tmp_path)
    assert http.calls[0][1]["params"]["datetime"] == "2026-10-01T00:00:00Z/2026-12-23T00:00:00Z"
    assert counts["asked"] == http.calls[0][1]["params"]  # the record holds the question that was sent
    assert {str(image["sensed_at"].date()) for image in images} == {"2026-12-21"}
    assert counts["outside_period"] == 2


def test_two_images_of_one_tile_in_one_pass_are_both_kept_and_marked(tmp_path):
    of_the_21st = page(2)["features"]  # one pass, tiles 32SKA and 31SGR
    twin = other_strip(of_the_21st[0])
    images, counts = sentinel2.find_images(catalogue(*of_the_21st, twin), HASSI, TODAY, tmp_path)
    assert [(image["tile"], image["tile_products"], image["product_id"][-15:]) for image in images] == [
        ("31SGR", 1, "20261221T135444"),
        ("32SKA", 2, "20261221T135444"),
        ("32SKA", 2, "20261221T154210"),
    ]
    # Neither is preferred: each keeps what the catalogue says about it.
    assert [image["cloud_cover_tile_pct"] for image in images] == [0.01, 0.0, 3.2]
    assert (counts["images"], counts["passes"], counts["days"]) == (3, 1, 1)
    assert counts["tiles_with_several_images"] == 1


def test_an_entry_that_comes_twice_counts_once(tmp_path):
    features = real_features()
    http = catalogue(*features, copy.deepcopy(features[0]))
    images, counts = sentinel2.find_images(http, HASSI, TODAY, tmp_path)
    assert (counts["entries"], counts["repeated"], counts["images"]) == (5, 1, 4)
    assert all(image["tile_products"] == 1 for image in images)


def test_entries_that_cannot_be_read_are_named_and_left_out(tmp_path):
    good, no_outline, bad_time, _ = real_features()
    no_outline["geometry"] = None
    bad_time["properties"]["datetime"] = "yesterday"
    http = catalogue(good, no_outline, bad_time, "not an entry")
    images, counts = sentinel2.find_images(http, HASSI, TODAY, tmp_path)
    assert [image["product_id"] for image in images] == [good["id"]]
    assert counts["skipped"] == [no_outline["id"], bad_time["id"], None]
    assert (counts["entries"], counts["images"]) == (4, 1)


def test_a_site_without_images_gives_an_empty_list(tmp_path):
    images, counts = sentinel2.find_images(catalogue(), HASSI, TODAY, tmp_path)
    assert images == []
    assert (counts["pages"], counts["entries"], counts["images"], counts["passes"], counts["days"]) == (1, 0, 0, 0, 0)
