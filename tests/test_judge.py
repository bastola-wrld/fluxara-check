"""Tests for judging a square from its Level-2A scene classes."""
import copy
from datetime import date

import numpy
import pytest
from fakes import FakeResponse, load_fixture

from fluxara_check import sentinel2
from fluxara_check.judge import CLASSES, judge, pass_verdict
from fluxara_check.sites import Site


def square(counts, fill=5):
    """A square of 200 by 200 scene classes whose middle 1 km holds these counts of classes."""
    values = numpy.full((200, 200), fill)
    middle = numpy.concatenate([numpy.full(number, value) for value, number in counts.items()])
    assert middle.size == 2500
    values[75:125, 75:125] = middle.reshape(50, 50)
    return values


# The middle 1 km of the real squares of the run of 23 Dec 2026, as the probe counted them.
REAL = {
    "texas 13SGR": ({4: 131, 5: 2369}, "usable", 100.0),
    "south africa 35JNL": ({4: 515, 5: 1985}, "usable", 100.0),
    "algeria 31SGR": ({5: 165, 8: 290, 9: 2045}, "cloud", 6.6),
    "algeria 32SKA": ({5: 1460, 8: 592, 9: 448}, "cloud", 58.4),
    "turkmenistan 39SYC": ({8: 321, 9: 2179}, "cloud", 0.0),
    "north sea 31VDD": ({6: 2500}, "water", 0.0),
}


@pytest.mark.parametrize("name", REAL)
def test_the_real_squares_get_the_verdict_seen_by_eye(name):
    counts, verdict, clear = REAL[name]
    result = judge(square(counts))
    assert (result["verdict"], result["clear_pct"]) == (verdict, clear)


def test_the_shares_behind_a_verdict_are_kept():
    assert judge(square({5: 1460, 8: 592, 9: 448})) == {
        "verdict": "cloud",
        "no_data_pixels": 0,
        "clear_pct": 58.4,
        "cloud_pct": 41.6,
        "water_pct": 0.0,
        "other_pct": 0.0,
    }


def test_only_the_middle_1_km_counts():
    # Cloud everywhere around a clear middle, as can happen at the edge of a cloud.
    assert judge(square({5: 2500}, fill=9))["verdict"] == "usable"


def test_the_cloud_limit_is_5_percent():
    assert judge(square({5: 2376, 9: 124}))["verdict"] == "usable"  # 4.96 percent
    assert judge(square({5: 2375, 9: 125}))["verdict"] == "cloud"  # 5.00 percent


@pytest.mark.parametrize("value", [3, 8, 9, 10])
def test_shadow_and_thin_cirrus_count_as_cloud(value):
    assert judge(square({5: 2000, value: 500}))["verdict"] == "cloud"


def test_one_pixel_without_data_is_enough_for_no_data():
    assert judge(square({5: 2499, 0: 1}))["verdict"] == "no data"
    assert judge(square({5: 2499, 1: 1}))["verdict"] == "no data"


def test_water_needs_half_of_the_middle():
    assert judge(square({5: 1251, 6: 1249}))["verdict"] == "usable"
    assert judge(square({5: 1250, 6: 1250}))["verdict"] == "water"


def test_other_classes_are_counted_but_do_not_decide():
    # Seen in the real squares: a few dark area and unclassified pixels.
    result = judge(square({5: 2400, 2: 50, 7: 50}))
    assert (result["verdict"], result["other_pct"]) == ("usable", 4.0)


def test_the_classes_are_the_twelve_of_level_2a():
    # The same names, in the same order, as the real SCL entry in the catalogue.
    real = load_fixture("s2_l2a_page1.json")["features"][0]["assets"]["SCL_20m"]["classification:classes"]
    assert [item["value"] for item in real] == list(CLASSES)


@pytest.mark.parametrize(("verdicts", "expected"), [
    (["usable", "usable"], "usable"),
    (["usable", "cloud"], "cloud"),
    (["water", "usable"], "water"),
    (["cloud", "water"], "cloud"),
    (["no data", "usable"], "usable"),  # the site lies at the edge of one tile only
    (["no data", "no data"], "no data"),
    (["not judged", "cloud"], "cloud"),
    (["not judged"], "not judged"),
    ([], "not judged"),
])
def test_a_pass_takes_the_worst_verdict_of_its_squares_with_data(verdicts, expected):
    assert pass_verdict(verdicts) == expected


# Matching a Level-2A image to its Level-1C image

L1C = load_fixture("s2_small_page2.json")["features"][0]  # 2026-12-21, tile 32SKA
L2A = load_fixture("s2_l2a_page1.json")["features"][0]  # its real Level-2A image
HASSI = Site("hassi", 31.8, 6.0, date(2026, 10, 1), date(2026, 12, 31))


class Catalogue:
    def __init__(self, *features):
        self.features = list(features)
        self.calls = []

    def get(self, url, **keywords):
        self.calls.append(keywords.get("params"))
        return FakeResponse({"type": "FeatureCollection", "features": self.features, "links": []})


def test_the_strip_start_is_read_from_a_strip_name():
    assert sentinel2.strip_start("S2B_OPER_MSI_L1C_DS_2BPS_20261221T135444_S20261221T102342_N05.13") == "S20261221T102342"
    assert sentinel2.strip_start(L2A["properties"]["eopf:datastrip_id"]) == "S20261221T102342"
    assert sentinel2.strip_start(None) is None


def test_the_real_level_2a_image_is_found_for_its_level_1c_image(tmp_path):
    image = sentinel2.parse_image(L1C)
    catalogue = Catalogue(L2A)
    found = sentinel2.find_l2a(catalogue, HASSI, image, tmp_path)
    assert [feature["id"] for feature in found] == ["S2B_MSIL2A_20261221T102339_N0513_R065_T32SKA_20261221T141457"]
    asked = catalogue.calls[0]
    assert asked["collections"] == "sentinel-2-l2a"
    assert asked["datetime"] == "2026-12-21T10:22:39Z/2026-12-21T10:24:39Z"


@pytest.mark.parametrize("change", ["tile", "recording", "strip"])
def test_a_level_2a_image_of_another_tile_recording_or_strip_does_not_match(tmp_path, change):
    other = copy.deepcopy(L2A)
    properties = other["properties"]
    if change == "tile":
        properties["grid:code"] = "MGRS-31SGR"
    elif change == "recording":
        properties["eopf:datatake_id"] = "GS2B_20261221T102339_051143_N05.13"
    else:
        properties["eopf:datastrip_id"] = properties["eopf:datastrip_id"].replace("S20261221T102342", "S20261221T103101")
    found = sentinel2.find_l2a(Catalogue(other), HASSI, sentinel2.parse_image(L1C), tmp_path)
    assert found == []
