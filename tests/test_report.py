"""
Tests for the one page report. The run folders are made here with the real records and rows
of the runs of 23 December 2026 for the first demo site: emit run 20261223T193628Z and fetch
run 20261223T192834Z, as read by the step 8 probe.
"""
import copy
import json
import math
import warnings
from datetime import UTC, datetime

import numpy
import pytest
import rasterio

from fluxara_check import methane, report
from fluxara_check.cli import SQUARE_COLUMNS, main, make_amounts, make_pictures
from fluxara_check.tables import file_sha256, write_table

SITE_ID = "demo-whole"
EMIT_COMMIT = "61669ba2eae68ed28314ac7e21d52be9813feacc"
FETCH_COMMIT = "d2dff21206dc080340d776171afd8fe7f07e7995"
MADE = datetime(2026, 12, 23, 20, 0, 0, tzinfo=UTC)
CODE = {"version": "0.1.0", "commit": "abcdef1234567890", "changed_since_commit": False, "python": "3.12.16"}

PLUME_COLUMNS = [
    "site_id", "granule_id", "observed_at", "distance_km", "plume_id", "cloud_cover_pct", "software_version",
    "metadata_url", "quicklook_url", "cmr_concept_id", "revision_date",
]
LOOK_COLUMNS = [
    "site_id", "started_at", "ended_at", "granule_v002", "granule_v003", "cloud_cover_v002", "cloud_cover_v003",
    "orbit", "scene", "solar_zenith", "plumes_within_radius", "quicklook_url",
]
PLUME = {
    "site_id": SITE_ID,
    "granule_id": "EMIT_L2B_CH4PLM_002_20250922T204933_003374",
    "observed_at": "2025-09-22T20:49:33+00:00",
    "distance_km": "0.0",
    "plume_id": "3374",
    "cloud_cover_pct": "9",
    "software_version": "v0.1.2",
    "metadata_url": "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20250922T204933_003374/EMIT_L2B_CH4PLMMETA_002_20250922T204933_003374.json",
    "quicklook_url": "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-public/EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20250922T204933_003374/EMIT_L2B_CH4PLM_002_20250922T204933_003374.png",
    "cmr_concept_id": "G3961087459-LPCLOUD",
    "revision_date": "2026-02-04T17:31:02.516000+00:00",
}
LOOK = {
    "site_id": SITE_ID,
    "started_at": "2025-09-22T20:49:33+00:00",
    "ended_at": "2025-09-22T20:49:45+00:00",
    "granule_v002": "EMIT_L2B_CH4ENH_002_20250922T204933_2526514_006",
    "granule_v003": "EMIT_L2B_CH4ENH_003_20250922T204933",
    "cloud_cover_v002": "77",
    "cloud_cover_v003": "9",
    "orbit": "2526514",
    "scene": "6",
    "solar_zenith": "44.26",
    "plumes_within_radius": "1",
    "quicklook_url": "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-public/EMITL2BCH4ENH.003/EMIT_L2B_CH4ENH_003_20250922T204933/EMIT_L2B_CH4ENH_003_20250922T204933.png",
}
EMIT_SITE = {
    "end": "2025-09-30",
    "latitude": 32.2412,
    "longitude": -102.0489,
    "look_search": {"entries": 5, "looks": 1, "outside_outline": 2, "pages": 2, "plumes_without_a_look": 0, "skipped": [], "version_002_only": 0},
    "number": 1,
    "plume_list": {"answer": "whole", "days_asked": 30, "days_in_record": 30, "reason": "the whole period is inside the record"},
    "raw_pages": "raw/site_0001",
    "scenes": {"answer": "whole", "days_asked": 30, "days_in_record": 30, "reason": "the whole period is inside the record"},
    "site_id": SITE_ID,
    "start": "2025-09-01",
}
EMIT_SETTINGS = {
    "page_size": 500, "plume_product": "EMITL2BCH4PLM", "plume_version": "002", "radius_km": 5.0,
    "scene_product": "EMITL2BCH4ENH", "scene_search_km": 30.0, "scene_versions": ["002", "003"],
    "search_url": "https://cmr.earthdata.nasa.gov/search/granules.umm_json",
}
FETCH_SITE = {
    "chosen": 2,
    "failed": 0,
    "image_search": {
        "asked": {"bbox": "-102.05953,32.23221,-102.03827,32.25019", "collections": "sentinel-2-l1c",
                  "datetime": "2025-09-01T00:00:00Z/2025-10-01T00:00:00Z", "limit": 100},
        "days": 12, "entries": 28, "images": 28, "outside_outline": 0, "outside_period": 0, "pages": 1,
        "passes": 13, "repeated": 0, "skipped": [], "tiles_with_several_images": 2,
    },
    "images": {"answer": "whole", "days_asked": 30, "days_in_record": 30, "reason": "the whole period is inside the record"},
    "number": 1,
    "site_id": SITE_ID,
}
FETCH_SETTINGS = {
    "b11_sigmas": 3.0, "catalogue_url": "https://stac.dataspace.copernicus.eu/v1/search", "cloud_limit": 0.05,
    "collection": "sentinel-2-l1c",
    "compared_with": "the middle value of up to median_of usable earlier images of the same tile and orbit in the period",
    "comparison_method": "MBMP after Varon et al. 2021, doi:10.5194/amt-14-2771-2021", "dark_sigmas": 2.0,
    "fewest_kept": 0.5, "hot_factor": 2.0, "hot_grow_pixels": 5, "hot_ratio": 1.0,
    "judged_from": "Level-2A scene classes (SCL) in the middle of the square", "judged_pixels": 50, "kept_classes": [2, 4, 5, 7],
    "logins": 1, "median_of": 3, "most_images_per_site": 5, "most_reference_tries": 6, "near_m": 500.0, "newest_pass_only": True,
    "b11_patch_noises": 1.0, "cloud_classes": [3, 8, 9, 10], "cloud_gap_pixels": 5, "cloudy_references_passed_over": True,
    "retries": 0, "smallest_patch_pixels": 30, "square_pixels": 200, "water_limit": 0.5,
}


def square(tile, product, reference, bright):
    """A real row of s2_squares.csv of the run of 19:28, for one tile, with the columns step 9 added."""
    row = dict.fromkeys(SQUARE_COLUMNS, "")
    row.update({
        "site_id": SITE_ID, "sensed_at": "2025-09-28T17:21:31.025000+00:00", "seen_at": "2025-09-28T17:35:22.745752+00:00",
        "platform": "sentinel-2c", "tile": tile, "product_id": product, "verdict": "usable", "clear_pct": "100.0",
        "cloud_pct": "0.0", "water_pct": "0.0", "other_pct": "0.0", "no_data_pixels": "0",
        "reference_product_id": reference, "reference_sensed_at": "2025-09-23T17:19:29.024000+00:00", "reference_tries": "1",
        "references": "1", "reference_days": "2025-09-23",
        "comparison": "no dark patch near the site", "kept_pct": "100.0", "noise": "0.0166", "b11_noise": "0.0498",
        "dark_pixels": "432", "bright_patch_pixels": bright, "hot_pixels_target": "0", "hot_pixels_reference": "0",
        "mbmp_file": f"site_0001/{product}_MBMP.tif",
    })
    return row


SQUARES = [
    square("13SGR", "S2C_MSIL1C_20250928T172131_N0511_R012_T13SGR_20250928T205537",
           "S2B_MSIL1C_20250923T171929_N0511_R012_T13SGR_20250923T221620", "10"),
    square("14SKA", "S2C_MSIL1C_20250928T172131_N0511_R012_T14SKA_20250928T205537",
           "S2B_MSIL1C_20250923T171929_N0511_R012_T14SKA_20250923T221620", "6"),
]


def code(commit, changed=False):
    return {"changed_since_commit": changed, "commit": commit, "python": "3.12.16", "version": "0.1.0"}


def make_emit(runs, name, commit=EMIT_COMMIT, changed=False, plumes=(PLUME,), looks=(LOOK,), site=EMIT_SITE):
    run_dir = runs / name
    plumes_hash = write_table(list(plumes), PLUME_COLUMNS, run_dir / "emit_plumes.csv", sort_by=["site_id", "observed_at"])
    looks_hash = write_table(list(looks), LOOK_COLUMNS, run_dir / "emit_looks.csv", sort_by=["site_id", "started_at"])
    record = {
        "code": code(commit, changed), "command": "emit", "emit": EMIT_SETTINGS, "sites": [site],
        "started_at": f"{name[:4]}-{name[4:6]}-{name[6:8]}T{name[9:11]}:{name[11:13]}:{name[13:15]}+00:00",
        "tables": {
            "looks": {"file": "emit_looks.csv", "rows": len(looks), "sha256": looks_hash},
            "plumes": {"file": "emit_plumes.csv", "rows": len(plumes), "sha256": plumes_hash},
        },
        "tool": "fluxara-check",
    }
    (run_dir / "run.json").write_text(json.dumps(record), encoding="utf-8")
    return run_dir


def make_fetch(runs, name, commit=FETCH_COMMIT, changed=False, rows=SQUARES, site=FETCH_SITE, settings=FETCH_SETTINGS):
    run_dir = runs / name
    rows = [dict(row) for row in rows]
    squares_hash = write_table(rows, SQUARE_COLUMNS, run_dir / "s2_squares.csv", sort_by=["site_id", "sensed_at", "tile", "product_id"])
    record = {
        "code": code(commit, changed), "command": "fetch", "fetch": settings, "sites": [site],
        "started_at": f"{name[:4]}-{name[4:6]}-{name[6:8]}T{name[9:11]}:{name[11:13]}:{name[13:15]}+00:00",
        "tables": {"squares": {"file": "s2_squares.csv", "rows": len(rows), "sha256": squares_hash}},
        "tool": "fluxara-check",
    }
    (run_dir / "run.json").write_text(json.dumps(record), encoding="utf-8")
    return run_dir


@pytest.fixture
def runs(tmp_path):
    runs = tmp_path / "data" / "runs"
    make_emit(runs, "20261223T193628Z")
    make_fetch(runs, "20261223T192834Z")
    return runs


def write(runs, skipped=()):
    emit, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    return report.build_report(SITE_ID, emit, fetch, MADE, CODE, passed_over), passed_over


def test_the_report_of_the_real_runs(runs):
    text, passed_over = write(runs)
    assert passed_over == []
    lines = text.splitlines()
    assert lines[:3] == [
        "# Site check: demo-whole",
        "",
        "Made 2026-12-23 20:00 UTC by fluxara-check 0.1.0, commit abcdef1.",
    ]
    for line in [
        "## In short",
        "* Sentinel 2 was compared with earlier passes on 1 clear day.",
        "* No dark patch showed near the site. That does not mean there was no gas: in tests, plumes smaller than about 7 t/h were missed.",
        "* EMIT saw a plume near the site on 1 day: 2025-09-22.",
        "* Point: 32.2412, -102.0489",
        "* Period: 2025-09-01 to 2025-09-30 (30 days)",
        "* Plume list (version 002): the whole period is inside the record.",
        "* Plumes within 5 km of the site: 1",
        "* Days EMIT looked at the site: 1 (2025-09-22)",
        "* Images in the Copernicus catalogue for the period: 28, in 13 passes on 12 days.",
        "* Passes checked (the newest pass only): 1",
        "  * 2025-09-28 17:21 UTC sentinel-2c: usable (2 squares)",
        "* 2025-09-28 14SKA against 2025-09-23: no dark patch near the site (noise 0.0166, biggest bright patch 6 pixels)",
        "* 2025-09-28 13SGR against 2025-09-23: no dark patch near the site (noise 0.0166, biggest bright patch 10 pixels)",
        "* No small plume: a dark patch needs 30 or more pixels of 20 m, within 0.5 km of the site.",
        "  this comparison found the release of 7.18 t/h and none of the releases of 5.02, 3.49, 1.68",
        "* EMIT run 20261223T193628Z, commit 61669ba: emit_plumes.csv sha256 "
        + json.loads((runs / "20261223T193628Z" / "run.json").read_text())["tables"]["plumes"]["sha256"][:16]
        + ", emit_looks.csv sha256 "
        + json.loads((runs / "20261223T193628Z" / "run.json").read_text())["tables"]["looks"]["sha256"][:16],
        "* NASA EMIT L2B Estimated Methane Plume Complexes 60 m V002, doi:10.5067/EMIT/EMITL2BCH4PLM.002, from NASA's LP DAAC.",
        "* Contains modified Copernicus Sentinel data 2025.",
        "* Neither the European Union nor NASA has reviewed or endorsed this report.",
    ]:
        assert line in lines, line
    assert (
        "  * 2025-09-22 20:49 UTC, 0.0 km from the site, plume 3374, cloud 9 percent in NASA's scene. NASA's picture: "
        + PLUME["quicklook_url"]
    ) in lines
    assert "DRAFT" not in text
    assert "Runs passed over" not in text
    assert text.endswith("\n") and "\t" not in text


@pytest.mark.parametrize("word", ["leak", "prove", "first", "emitter", "culprit", "violat", "operator", "polluter", "guilty"])
def test_the_report_never_uses_words_that_accuse_or_overclaim(runs, word):
    text, _ = write(runs)
    assert word not in text.lower()


def test_a_dark_patch_and_a_hot_spot_are_written_as_observations(tmp_path):
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z")
    rows = copy.deepcopy(SQUARES)
    rows[0].update({"comparison": "dark patch near the site", "patch_pixels": "36", "patch_distance_m": "0",
                    "patch_strength": "-0.0999", "patch_lowest": "-0.1001"})
    rows[1].update({"hot_pixels_reference": "13", "hot_nearest_m": "377"})
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert (
        "* 2025-09-28 13SGR against 2025-09-23: dark patch near the site: 36 pixels, 0 m from the site, band 12 on"
        " average 10.0 percent darker (noise 0.0166, biggest bright patch 10 pixels)"
    ) in text
    assert (
        "  * Hot spot on 2025-09-23: 13 pixels brighter in band 12 than in band 11, nearest 377 m from the site."
        " A flame can do this. Left out of the comparison."
    ) in text
    assert "Methane does this, and so can other things." in text
    assert (
        "* A dark patch showed near the site on 1 day: 2025-09-28. Each is a sign to look closer, not proof of gas."
        " Under each one it says what would back it up."
    ) in text
    assert (
        "  * To check: this is a sign to look closer, not proof of gas. There is no later clear pass in this report."
        " EMIT did not look that day."
    ) in text
    assert text.count("  * To check:") == 1
    assert text.index("## In short") < text.index("## The site")


def two_days(tmp_path, dark_later, plumes):
    """A dark patch on 22 September 2025 on tile 13SGR, and the next clear pass of that tile on 28 September."""
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z", plumes=plumes)
    earlier = copy.deepcopy(SQUARES[0])
    earlier.update({"sensed_at": "2025-09-22T17:21:31.025000+00:00", "product_id": "S2C_EARLIER_T13SGR",
                    "comparison": "dark patch near the site", "patch_pixels": "50", "patch_distance_m": "20",
                    "patch_strength": "-0.03"})
    later = copy.deepcopy(SQUARES[0])
    if dark_later:
        later.update({"comparison": "dark patch near the site", "patch_pixels": "40", "patch_distance_m": "40",
                      "patch_strength": "-0.02"})
    make_fetch(runs, "20261223T192834Z", rows=[earlier, later])
    return write(runs)[0]


def test_a_dark_patch_says_what_the_next_pass_and_emit_saw(tmp_path):
    text = two_days(tmp_path, dark_later=False, plumes=(dict(PLUME, observed_at="2025-09-22T20:49:33+00:00"),))
    assert (
        "  * To check: this is a sign to look closer, not proof of gas. The next clear pass, 2025-09-28, shows none."
        " EMIT saw a plume near the site that day."
    ) in text


def test_a_dark_patch_seen_again_and_emit_without_a_plume(tmp_path):
    text = two_days(tmp_path / "a", dark_later=True, plumes=())
    assert (
        "  * To check: this is a sign to look closer, not proof of gas. The next clear pass, 2025-09-28, shows a dark"
        " patch too. EMIT looked that day and saw no plume near the site."
    ) in text
    assert "* A dark patch showed near the site on 2 days: 2025-09-28, 2025-09-22." in text
    assert "* EMIT looked at the site on 1 day and saw no plume near it." in text
    assert text.count("  * To check:") == 2


def test_the_next_pass_is_of_the_same_tile(tmp_path):
    # A pass of another tile on 25 September lies between, with a dark patch of its own.
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z", plumes=())
    earlier = copy.deepcopy(SQUARES[0])
    earlier.update({"sensed_at": "2025-09-22T17:21:31.025000+00:00", "product_id": "S2C_EARLIER_T13SGR",
                    "comparison": "dark patch near the site", "patch_pixels": "50", "patch_distance_m": "20",
                    "patch_strength": "-0.03"})
    between = copy.deepcopy(SQUARES[1])
    between.update({"sensed_at": "2025-09-25T17:21:31.025000+00:00", "product_id": "S2C_BETWEEN_T14SKA",
                    "comparison": "dark patch near the site", "patch_pixels": "45", "patch_distance_m": "30",
                    "patch_strength": "-0.03"})
    make_fetch(runs, "20261223T192834Z", rows=[earlier, between, copy.deepcopy(SQUARES[0])])
    text, _ = write(runs)
    assert "  * To check: this is a sign to look closer, not proof of gas. The next clear pass, 2025-09-28, shows none." in text
    assert "The next clear pass, 2025-09-25" not in text
    assert text.count("There is no later clear pass in this report.") == 1  # the pass of tile 14SKA


def test_a_pass_without_a_usable_square_is_not_compared(tmp_path):
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z", plumes=(), looks=())
    rows = copy.deepcopy(SQUARES)
    for row in rows:
        row.update({"verdict": "cloud", "comparison": "not compared", "compare_problem": "the square is cloud"})
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert "* Plumes within 5 km of the site: none" in text
    assert "* Days EMIT looked at the site: none" in text
    assert "  * 2025-09-28 17:21 UTC sentinel-2c: cloud (2 squares)" in text
    assert "No square was usable, so nothing was compared." in text
    assert "* No clear pass of Sentinel 2 could be compared, so this report says nothing about gas from it." in text
    assert "* EMIT did not look at the site in this period." in text


def test_the_newest_usable_runs_are_taken_and_every_newer_one_passed_over_is_named(runs):
    make_emit(runs, "20261223T200000Z", changed=True)
    make_fetch(runs, "20261223T200100Z", changed=True)
    failed = copy.deepcopy(FETCH_SITE)
    failed["failed"] = 2
    make_fetch(runs, "20261223T200200Z", site=failed)
    old_limits = dict(FETCH_SETTINGS, smallest_patch_pixels=5, hot_grow_pixels=2)
    make_fetch(runs, "20261223T200300Z", settings=old_limits)
    step_8 = {key: value for key, value in FETCH_SETTINGS.items() if key not in ("median_of", "b11_patch_noises")}
    make_fetch(runs, "20261223T200350Z", settings=dict(step_8, dark_sigmas=3.0, near_m=1000.0))
    step_9 = {key: value for key, value in FETCH_SETTINGS.items() if key not in ("b11_patch_noises",)}
    make_fetch(runs, "20261223T200355Z", settings=step_9)
    step_10 = {key: value for key, value in FETCH_SETTINGS.items() if key not in ("cloudy_references_passed_over",)}
    make_fetch(runs, "20261223T200358Z", settings=step_10)  # the run of d030475, whose table has no cloudy_reference_days
    edited = make_fetch(runs, "20261223T200400Z")
    with (edited / "s2_squares.csv").open("a", encoding="utf-8") as handle:
        handle.write("one more line\n")
    missing = make_fetch(runs, "20261223T200500Z")
    (missing / "s2_squares.csv").unlink()
    make_emit(runs, "20261223T130000Z")  # an older usable run of each kind is not taken
    make_fetch(runs, "20261223T130000Z")
    emit, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    assert (emit[0].name, fetch[0].name) == ("20261223T193628Z", "20261223T192834Z")
    assert passed_over == [
        ("20261223T200000Z", "emit", "made from code changed since commit 61669ba"),
        ("20261223T200500Z", "fetch", "s2_squares.csv is missing"),
        ("20261223T200400Z", "fetch", "s2_squares.csv was changed after the run"),
        ("20261223T200358Z", "fetch", "made by code older than D-056, which let one cloudy earlier pass stop clear passes being compared"),
        ("20261223T200355Z", "fetch", "made by code older than step 10, whose limits counted false patches at a second test site"),
        ("20261223T200350Z", "fetch", "made by code older than step 9, whose limits missed a known release of 7.18 t/h"),
        ("20261223T200300Z", "fetch", "made by code older than the finished step 7"),
        ("20261223T200200Z", "fetch", "2 images of the site could not be fetched"),
        ("20261223T200100Z", "fetch", "made from code changed since commit d2dff21"),
    ]
    text = report.build_report(SITE_ID, emit, fetch, MADE, CODE, passed_over)
    assert "* fetch run 20261223T200300Z: made by code older than the finished step 7" in text


def test_runs_of_other_sites_and_other_commands_are_not_named(runs):
    other = copy.deepcopy(EMIT_SITE)
    other["site_id"] = "somewhere-else"
    make_emit(runs, "20261223T200000Z", site=other)
    report_dir = runs / "20261223T200100Z"
    report_dir.mkdir()
    (report_dir / "run.json").write_text(json.dumps({"command": "report", "site_id": SITE_ID}), encoding="utf-8")
    broken = runs / "20261223T200200Z"
    broken.mkdir()
    (broken / "run.json").write_text("{not json", encoding="utf-8")
    _, _, passed_over = report.choose_runs(runs, SITE_ID)
    assert passed_over == []


def test_an_emit_run_older_than_step_3_is_passed_over(runs):
    old = runs / "20261223T200000Z"
    old.mkdir()
    (old / "run.json").write_text(json.dumps({
        "code": code(EMIT_COMMIT), "command": "emit", "sites": [EMIT_SITE],
        "table": {"file": "emit_plumes.csv", "rows": 1, "sha256": "x"},
    }), encoding="utf-8")
    _, _, passed_over = report.choose_runs(runs, SITE_ID)
    assert passed_over == [("20261223T200000Z", "emit", "made by code older than step 3, which has no list of the days EMIT looked")]


@pytest.mark.parametrize(("change", "why"), [
    ({"bbox": "-102.15953,32.23221,-102.13827,32.25019"}, "asked about another place than the emit run"),
    ({"bbox": "-102.05953,32.23321,-102.03827,32.25119"}, "asked about another place than the emit run"),
    ({"datetime": "2025-08-01T00:00:00Z/2025-10-01T00:00:00Z"}, "asked about another period than the emit run"),
    ({"datetime": "2025-09-01T00:00:00Z/2025-09-30T00:00:00Z"}, "asked about another period than the emit run"),
])
def test_a_fetch_run_for_another_place_or_period_is_passed_over(runs, change, why):
    other = copy.deepcopy(FETCH_SITE)
    other["image_search"]["asked"].update(change)
    make_fetch(runs, "20261223T200000Z", site=other)
    _, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    assert fetch[0].name == "20261223T192834Z"
    assert passed_over == [("20261223T200000Z", "fetch", why)]


def test_a_period_that_ends_after_the_run_ends_on_the_day_of_the_run(tmp_path):
    runs = tmp_path / "runs"
    site = dict(EMIT_SITE, start="2026-12-01", end="2026-12-31")
    make_emit(runs, "20261223T193628Z", site=site)
    asked = copy.deepcopy(FETCH_SITE)
    asked["image_search"]["asked"]["datetime"] = "2026-12-01T00:00:00Z/2026-12-24T00:00:00Z"
    make_fetch(runs, "20261223T192834Z", site=asked)
    _, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    assert (fetch[0].name, passed_over) == ("20261223T192834Z", [])


def test_without_an_emit_run_or_a_fetch_run_no_report_is_made(tmp_path):
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z", changed=True)
    with pytest.raises(report.ReportError) as stopped:
        report.choose_runs(runs, SITE_ID)
    assert stopped.value.problems == [
        "No usable emit run holds demo-whole. Run: fluxara-check emit <site list>",
        "  Passed over emit run 20261223T193628Z: made from code changed since commit 61669ba",
    ]
    make_emit(runs, "20261223T193700Z")
    with pytest.raises(report.ReportError) as stopped:
        report.choose_runs(runs, SITE_ID)
    assert stopped.value.problems[0].startswith("No usable fetch run holds demo-whole for the same place and period.")


def test_a_report_from_uncommitted_code_says_it_is_a_draft(runs):
    emit, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    text = report.build_report(SITE_ID, emit, fetch, MADE, dict(CODE, changed_since_commit=True), passed_over)
    assert "DRAFT: the code that wrote this report was not committed, so it cannot be traced." in text


def test_the_report_command_writes_the_report_and_a_run_record(runs, capsys):
    out_dir = runs.parent
    code_run = main(["report", SITE_ID, "--out", str(out_dir)], clock=lambda: MADE)
    assert code_run == 0
    run_dir = runs / "20261223T200000Z"
    text = (run_dir / "report.md").read_text(encoding="utf-8")
    assert text.startswith("# Site check: demo-whole\n")
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["command"] == "report"
    assert [(i["run"], i["command"], i["commit"]) for i in record["inputs"]] == [
        ("20261223T193628Z", "emit", EMIT_COMMIT), ("20261223T192834Z", "fetch", FETCH_COMMIT),
    ]
    assert record["passed_over"] == []
    assert len(record["report"]["sha256"]) == 64
    assert capsys.readouterr().out.splitlines() == [
        f"Report:     {run_dir / 'report.md'}",
        f"Page:       {run_dir / 'report.html'} (0 pictures)",
        "Made from:  emit run 20261223T193628Z and fetch run 20261223T192834Z",
        f"Run record: {run_dir / 'run.json'}",
    ]


def test_the_report_command_says_why_it_cannot_write_a_report(tmp_path, capsys):
    (tmp_path / "data" / "runs").mkdir(parents=True)
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE) == 2
    assert capsys.readouterr().err.splitlines() == [
        "Cannot write a report for demo-whole:",
        "No usable emit run holds demo-whole. Run: fluxara-check emit <site list>",
    ]
    assert list((tmp_path / "data" / "runs").iterdir()) == []


def test_a_pass_compared_with_three_earlier_passes_names_them_all(tmp_path):
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z")
    rows = copy.deepcopy(SQUARES)
    rows[0].update({"references": "3", "reference_days": "2025-09-23;2025-09-18;2024-12-30",
                    "hot_pixels_reference": "2", "hot_nearest_m": "391"})
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert (
        "* 2025-09-28 13SGR against the middle of 2025-09-23, 2025-09-18 and 2024-12-30: no dark patch near the site"
        " (noise 0.0166, biggest bright patch 10 pixels)"
    ) in text
    assert "  * Hot spot on 2025-09-23, 2025-09-18, 2024-12-30: 2 pixels brighter in band 12 than in band 11," in text
    assert "* Contains modified Copernicus Sentinel data 2024, 2025." in text  # the year of every image used
    assert "With several earlier passes, the middle value of their changes is used, pixel by pixel." in text


def test_a_bright_patch_of_one_pixel_is_one_pixel(tmp_path):
    # The real report of 23 Dec 2026 said "biggest bright patch 1 pixels".
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z")
    rows = copy.deepcopy(SQUARES)
    rows[0]["bright_patch_pixels"] = "1"
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert "no dark patch near the site (noise 0.0166, biggest bright patch 1 pixel)" in text
    assert "## Comparison with earlier passes" in text.splitlines()


def test_a_dark_patch_where_band_11_changed_too_is_named_and_not_counted(tmp_path):
    # The real case of 9 Oct 2022 at Casa Grande.
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z")
    rows = copy.deepcopy(SQUARES)
    rows[0]["moved_patch_pixels"] = "49"
    rows[1]["moved_patch_pixels"] = "0"
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert (
        "  * A dark patch of 49 pixels near the site where band 11 changed too, as ground and shadow make it"
        " and methane does not. Not counted."
    ) in text
    assert text.count("where band 11 changed too") == 1
    assert "Cloud, shadow and 100 m around them are left out." in text
    assert "13 of 17 passes from 9 October to 30 November 2019 did." in text
    assert "  counted as false. Four sites are not yet a rate of error." in text


def test_an_earlier_pass_passed_over_for_cloud_is_named(tmp_path):
    # The real case of 8 Nov 2022 at Casa Grande, whose earlier pass of 3 Nov was 42 percent cloud.
    runs = tmp_path / "runs"
    make_emit(runs, "20261223T193628Z")
    rows = copy.deepcopy(SQUARES)
    rows[0]["cloudy_reference_days"] = "2025-09-18"
    make_fetch(runs, "20261223T192834Z", rows=rows)
    text, _ = write(runs)
    assert (
        "  * Earlier passes not used because cloud or shadow would have left too little clear ground: 2025-09-18."
    ) in text
    assert text.count("Earlier passes not used") == 1


def square_files(fetch_dir, row, dark):
    """The band 12 square and the comparison of a row on disk, as fetch keeps them."""
    profile = {"driver": "GTiff", "width": 200, "height": 200, "count": 1, "crs": "EPSG:32613",
               "transform": rasterio.transform.from_origin(600000, 3570000, 20, 20)}
    comparison = numpy.zeros((200, 200), dtype="float32")
    if dark:
        comparison[80:100, 98:104] = -0.05
    for key, values in (("b12_file", numpy.full((200, 200), 4000, dtype="uint16")), ("mbmp_file", comparison)):
        path = fetch_dir / "squares" / row[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(path, "w", dtype=values.dtype, **profile) as square:
            square.write(values, 1)


def two_days_on_disk(runs):
    """A dark patch on 22 September 2025 and the newest pass on 28 September, with their squares on disk."""
    make_emit(runs, "20261223T193628Z", plumes=())
    earlier = copy.deepcopy(SQUARES[0])
    earlier.update({"sensed_at": "2025-09-22T17:21:31.025000+00:00", "product_id": "S2C_EARLIER_T13SGR",
                    "comparison": "dark patch near the site", "patch_pixels": "120", "patch_distance_m": "0",
                    "patch_strength": "-0.05", "b12_file": "site_0001/earlier_B12.tif",
                    "mbmp_file": "site_0001/earlier_MBMP.tif"})
    later = copy.deepcopy(SQUARES[0])
    later.update({"b12_file": "site_0001/later_B12.tif", "mbmp_file": "site_0001/later_MBMP.tif"})
    other_tile = copy.deepcopy(SQUARES[1])
    other_tile.update({"b12_file": "site_0001/other_B12.tif", "mbmp_file": "site_0001/other_MBMP.tif"})
    fetch_dir = make_fetch(runs, "20261223T192834Z", rows=[earlier, later, other_tile])
    square_files(fetch_dir, earlier, dark=True)
    square_files(fetch_dir, later, dark=False)
    square_files(fetch_dir, other_tile, dark=False)


def test_the_squares_shown_are_each_dark_patch_and_the_newest_pass():
    def row(day, tile, comparison, mbmp="x.tif", verdict="usable"):
        return {"sensed_at": f"2025-09-{day}T17:00:00+00:00", "tile": tile, "comparison": comparison,
                "mbmp_file": mbmp, "verdict": verdict}
    rows = [
        row("28", "14SKA", "no dark patch near the site"), row("28", "13SGR", "no dark patch near the site"),
        row("25", "14SKA", "dark patch near the site"), row("25", "13SGR", "dark patch near the site"),
        row("22", "13SGR", "no dark patch near the site"), row("20", "13SGR", "dark patch near the site", mbmp=""),
        row("29", "13SGR", "not compared", verdict="cloud"),
    ]
    shown = report.picture_rows(rows)
    assert [(r["sensed_at"][8:10], r["tile"]) for r in shown] == [("28", "13SGR"), ("25", "13SGR")]
    assert report.picture_name(shown[1]) == "pictures/2025-09-25T17-00_13SGR.png"
    assert report.picture_rows([]) == []


def test_the_report_command_draws_the_pictures_and_writes_one_page(tmp_path, capsys):
    runs = tmp_path / "data" / "runs"
    two_days_on_disk(runs)
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE) == 0
    run_dir = runs / "20261223T200000Z"
    text = (run_dir / "report.md").read_text(encoding="utf-8")
    for name, day in (("pictures/2025-09-22T17-21_13SGR.png", "2025-09-22"), ("pictures/2025-09-28T17-21_13SGR.png", "2025-09-28")):
        assert f"  * ![{day} 13SGR: the pass in band 12, and the comparison]({name})" in text
        assert (run_dir / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert text.count("  * ![") == 2
    assert "No picture" not in text
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", rasterio.errors.NotGeoreferencedWarning)
        with rasterio.open(run_dir / "pictures/2025-09-22T17-21_13SGR.png") as picture:
            drawn = picture.read().transpose(1, 2, 0)
    assert tuple(drawn[90, 206 + 101]) == (78, 108, 214)  # the dark patch, 3 times the noise of 0.0166: three quarters blue
    assert tuple(drawn[150, 206 + 150]) == (255, 255, 255)  # no change
    assert tuple(drawn[90, 101]) == (0, 0, 0)  # band 12 is even everywhere, so its stretch is flat
    assert "The red cross is the site and the" in text
    page = (run_dir / "report.html").read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>")
    assert page.count('src="data:image/png;base64,') == 2
    assert "picture missing" not in page
    assert "<h2>In short</h2>" in page
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert [picture["file"] for picture in record["pictures"]] == ["pictures/2025-09-22T17-21_13SGR.png", "pictures/2025-09-28T17-21_13SGR.png"]
    assert record["page"]["sha256"] == file_sha256(run_dir / "report.html")
    assert f"Page:       {run_dir / 'report.html'} (2 pictures)" in capsys.readouterr().out


def test_a_square_that_cannot_be_read_says_why_there_is_no_picture(runs):
    text, _ = write_with_pictures(runs)
    assert "  * No picture: RasterioIOError: " in text
    assert "  * ![" not in text
    assert "In each picture" not in text


def write_with_pictures(runs):
    emit, fetch, passed_over = report.choose_runs(runs, SITE_ID)
    found, drawn = make_pictures(fetch, SITE_ID)
    return report.build_report(SITE_ID, emit, fetch, MADE, CODE, passed_over, found), drawn


def test_the_page_is_the_report_in_html_with_its_pictures_inside():
    lines = [
        "# Site check: a <b> site", "", "A line", "that goes on.", "", "## In short", "",
        "* A & B", "  * under it", "  * ![day: the pass](pictures/a.png)", "  * ![gone](pictures/b.png)", "", "Last words.",
    ]
    text = "".join(line + "\n" for line in lines)
    page = report.to_html(text, {"pictures/a.png": b"PNGDATA"})
    assert "<title>Site check: a &lt;b&gt; site</title>" in page
    assert "<h1>Site check: a &lt;b&gt; site</h1>" in page
    assert "<p>A line that goes on.</p>" in page
    assert "<h2>In short</h2>" in page
    assert "<li>A &amp; B</li>" in page and '<li class="sub">under it</li>' in page
    assert '<li class="sub"><img alt="day: the pass" src="data:image/png;base64,UE5HREFUQQ=="></li>' in page
    assert '<li class="sub">gone (picture missing)</li>' in page
    assert "<p>Last words.</p>" in page
    assert page.count("<ul>") == page.count("</ul>") == 1
    assert page.endswith("</body></html>\n")


# Methane under a dark patch (step 14, D-066)

GREY = 3.0e-22  # cm2 per molecule: a made up absorber whose answer is exact


def grey_table(platform="sentinel-2c"):
    """A methane table for one satellite from a grey absorber in band 12, so that the amount is known."""
    model_layers = methane.layers()
    cross = {}
    for gas in methane.GASES:
        cross[gas] = {}
        for band in methane.WINDOWS:
            value = GREY if (gas, band) == ("CH4", "B12") else 0.0
            cross[gas][band] = numpy.full((len(model_layers), methane.wavenumbers(band).size), value)
    bands = {"B11": (numpy.arange(1539.0, 1683.0), numpy.ones(144)), "B12": (numpy.arange(2078.0, 2321.0), numpy.ones(243))}
    return methane.build_table(cross, {platform: bands}, heights=(0.0, 250.0, 500.0), air_masses=(2.0, 2.5, 3.0, 3.5))


def grey_amount(change, amf):
    return -math.log(1 + change) / (amf * GREY * methane.AVOGADRO * 1e-4)


def patch_on_disk(runs, settings=None, elevation=None, **changes):
    """The dark patch of 22 September 2025 with its squares, its patch mask and its angles on disk."""
    site = dict(EMIT_SITE, elevation_m=elevation)
    make_emit(runs, "20261223T193628Z", plumes=(), site=site)
    row = copy.deepcopy(SQUARES[0])
    row.update({"sensed_at": "2025-09-22T17:21:31.025000+00:00", "seen_at": "2025-09-22T17:35:22.745752+00:00",
                "product_id": "S2C_EARLIER_T13SGR",
                "comparison": "dark patch near the site", "patch_pixels": "120", "patch_distance_m": "0",
                "patch_strength": "-0.05", "b12_file": "site_0001/earlier_B12.tif",
                "mbmp_file": "site_0001/earlier_MBMP.tif", "patch_file": "site_0001/earlier_PATCH.tif",
                "sun_zenith": "60.0", "view_zenith": "0.0"})
    row.update(changes)
    fetch_dir = make_fetch(runs, "20261223T192834Z", rows=[row], settings=settings or dict(FETCH_SETTINGS, angles_and_patch_kept=True))
    square_files(fetch_dir, row, dark=True)
    mask = numpy.zeros((200, 200), dtype="uint8")
    mask[80:100, 98:104] = 1
    with rasterio.open(fetch_dir / "squares" / "site_0001" / "earlier_PATCH.tif", "w", driver="GTiff", width=200,
                       height=200, count=1, dtype="uint8", crs="EPSG:32613",
                       transform=rasterio.transform.from_origin(600000, 3570000, 20, 20)) as square:
        square.write(mask, 1)
    return fetch_dir


def test_kg_are_shown_to_two_figures():
    assert [report.kg_text(kg) for kg in (287.0, 1234.0, 4.56, 0.0123, 99.6, 0.0)] == ["290", "1,200", "4.6", "0.012", "100", "0"]


def test_the_amount_line_says_what_it_is_and_what_it_is_not():
    facts = {"kg": 287.4, "pixels": 120, "outside_pixels": 0, "peak_mol_m2": 0.412, "sun_zenith": 58.15,
             "view_zenith": 9.99, "air_mass": 2.91, "platform": "sentinel-2a"}
    line = report.amount_text(facts, None, height_given=True)
    assert line == (
        "  * Methane that would explain this darkening, if it is methane: about 290 kg in the 120 pixels of the patch,"
        " at most 0.41 mol/m2 in one pixel. Worked out for sentinel-2a with the sun 58.1 and the view 10.0 degrees from"
        " overhead. It is the gas in the air at the moment of the pass, not a rate, and it may read up to about 10 percent low."
    )
    assert "(the site list gives no ground height, so sea level is used)" in report.amount_text(facts, None, False)
    assert report.amount_text(dict(facts, outside_pixels=3), None, True).endswith(" 3 pixels darker than the table reaches are left out.")
    assert report.amount_text(None, "no methane table at data/methane", True) == "  * No amount of methane: no methane table at data/methane."


def test_the_amount_is_the_table_summed_over_the_patch(tmp_path):
    runs = tmp_path / "runs"
    fetch_dir = patch_on_disk(runs)
    found = make_amounts((fetch_dir, json.loads((fetch_dir / "run.json").read_text())), SITE_ID, 250.0, grey_table(), None)
    facts, problem = found["S2C_EARLIER_T13SGR"]
    assert problem is None
    expected = grey_amount(-0.05, 3.0)  # sun 60 degrees, view straight down: air mass factor 3
    assert facts["peak_mol_m2"] == pytest.approx(expected, rel=0.01)
    assert facts["kg"] == pytest.approx(120 * expected * 400 * 0.01604, rel=0.01)
    assert (facts["pixels"], facts["outside_pixels"], facts["air_mass"]) == (120, 0, pytest.approx(3.0))


@pytest.mark.parametrize(("settings", "changes", "table", "reason"), [
    (None, {}, None, "no methane table here"),
    (FETCH_SETTINGS, {}, "grey", "the fetch run was made by code older than step 14, which kept no angles or patch mask"),
    (None, {"patch_file": ""}, "grey", "the fetch run kept no mask of the patch"),
    (None, {"sun_zenith": "", "angle_problem": "the point is outside the tile's angle grid"}, "grey",
     "the fetch run kept no sun and view angles (the point is outside the tile's angle grid)"),
    (None, {"sun_zenith": "80.0"}, "grey", "no pixel of the patch is inside the table (air mass factor 6.76, ground 250 m, or darker than 10 mol/m2)"),
    (None, {"platform": "sentinel-2b"}, "grey", "the methane table has no sentinel-2b"),
])
def test_why_a_patch_has_no_amount_is_said(tmp_path, settings, changes, table, reason):
    runs = tmp_path / "runs"
    fetch_dir = patch_on_disk(runs, settings=settings, **changes)
    record = json.loads((fetch_dir / "run.json").read_text())
    found = make_amounts((fetch_dir, record), SITE_ID, 250.0, grey_table() if table else None, "no methane table here")
    assert found == {"S2C_EARLIER_T13SGR": (None, reason)}


def test_the_report_command_gives_the_methane_of_a_dark_patch(tmp_path, capsys):
    runs = tmp_path / "data" / "runs"
    patch_on_disk(runs, elevation=250.0)
    methane.save_table(tmp_path / "data" / "methane", grey_table(), {"note": "test"})
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE) == 0
    run_dir = runs / "20261223T200000Z"
    text = (run_dir / "report.md").read_text(encoding="utf-8")
    kg = report.kg_text(120 * grey_amount(-0.05, 3.0) * 400 * 0.01604)
    assert f"  * Methane that would explain this darkening, if it is methane: about {kg} kg in the 120 pixels of the patch," in text
    assert "so sea level is used" not in text  # the site list gave 250 m
    assert "* Amounts of methane from a table built after Varon et al. 2021" in text
    assert "* No rate. An amount of methane is given only under a dark patch" in text
    for word in ("leak", "prove", "first", "emitter", "culprit", "violat", "operator", "polluter", "guilty"):
        assert word not in text.lower()
    record = json.loads((run_dir / "run.json").read_text())
    assert record["methane_table"]["sha256"] == file_sha256(tmp_path / "data" / "methane" / "methane_table.npz")
    assert "Methane:    worked out for 1 of 1 dark patch" in capsys.readouterr().out


def test_without_a_table_the_report_says_so_and_goes_on(tmp_path):
    runs = tmp_path / "data" / "runs"
    patch_on_disk(runs)
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE) == 0
    text = (runs / "20261223T200000Z" / "report.md").read_text(encoding="utf-8")
    assert "  * No amount of methane: no methane table at " in text
    assert "Amounts of methane from a table" not in text
    assert json.loads((runs / "20261223T200000Z" / "run.json").read_text())["methane_table"] is None


def test_the_ground_height_is_used_for_the_table(tmp_path):
    runs = tmp_path / "runs"
    fetch_dir = patch_on_disk(runs)
    record = json.loads((fetch_dir / "run.json").read_text())
    found = make_amounts((fetch_dir, record), SITE_ID, 2000.0, grey_table(), None)  # the made up table stops at 500 m
    assert found["S2C_EARLIER_T13SGR"][1].startswith("no pixel of the patch is inside the table (air mass factor 3.00, ground 2000 m")


@pytest.mark.parametrize(("elevation", "said"), [
    (None, "degrees from overhead (the site list gives no ground height, so sea level is used)."),
    (2000.0, "  * No amount of methane: no pixel of the patch is inside the table (air mass factor 3.00, ground 2000 m"),
])
def test_the_report_takes_the_ground_height_from_the_site_list(tmp_path, elevation, said):
    runs = tmp_path / "data" / "runs"
    patch_on_disk(runs, elevation=elevation)
    methane.save_table(tmp_path / "data" / "methane", grey_table(), {"note": "test"})
    assert main(["report", SITE_ID, "--out", str(tmp_path / "data")], clock=lambda: MADE) == 0
    assert said in (runs / "20261223T200000Z" / "report.md").read_text(encoding="utf-8")
