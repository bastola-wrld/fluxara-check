"""Tests for the command fluxara-check s2."""
import csv
import hashlib
import json
from datetime import UTC, date, datetime

import pytest
from fakes import FakeHTTP, FakeResponse, load_fixture

from fluxara_check.cli import IMAGE_COLUMNS, count_text, describe_images, main
from fluxara_check.coverage import RecordCheck
from fluxara_check.sites import Site

HEADER = "site_id,latitude,longitude,start,end\n"
STARTED = datetime(2026, 12, 23, 15, 0, 1, tzinfo=UTC)
FINISHED = datetime(2026, 12, 23, 15, 0, 4, tzinfo=UTC)
THREE_SITES = HEADER + (
    "hassi,31.8,6.0,2026-10-01,2026-12-31\n"  # the saved pages are the real answer for this site
    "too-early,31.8,6.0,2014-01-01,2014-12-31\n"  # before the first Sentinel 2 image
    "to-come,31.8,6.0,2027-01-01,2027-03-31\n"  # after the day of the run
)
# Made for the tests: the answer after the last image.
LAST_PAGE = {"type": "FeatureCollection", "features": [], "links": [], "numberReturned": 0}
NOT_YET = "days after 2026-12-23 had not happened when this run was made"
WHOLE = RecordCheck("whole", 30, "the whole period is inside the record")
SEPTEMBER = Site("texas", 32.2412, -102.0489, date(2025, 9, 1), date(2025, 9, 30))


def real_catalogue():
    """A fake catalogue with the two real pages and then an empty last page."""
    return FakeHTTP([
        FakeResponse(load_fixture("s2_small_page1.json")),
        FakeResponse(load_fixture("s2_small_page2.json")),
        FakeResponse(LAST_PAGE),
    ])


def clock(*moments):
    """A clock for tests: each call gives the next moment."""
    waiting = list(moments)
    return lambda: waiting.pop(0)


def run_s2(tmp_path, sites, http, waited=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "sites.csv"
    path.write_text(sites, encoding="utf-8")
    out_dir = tmp_path / "data"
    sleep = (lambda seconds: waited.append(seconds)) if waited is not None else (lambda _: None)
    code = main(["s2", str(path), "--out", str(out_dir)], http=http, clock=clock(STARTED, FINISHED), sleep=sleep)
    return code, path, out_dir / "runs" / "20261223T150001Z"


def image(day, tile, tile_products=1, platform="sentinel-2a", hour=17):
    """An image as find_images gives it, with only the parts that the screen uses."""
    moment = datetime.fromisoformat(f"{day}T{hour:02d}:37:21+00:00")
    return {"sensed_at": moment, "platform": platform, "tile": tile, "tile_products": tile_products}


# What is printed

def test_s2_says_on_which_days_sentinel_2_took_an_image(tmp_path, capsys):
    http = real_catalogue()
    code, _, run_dir = run_s2(tmp_path, THREE_SITES, http)
    assert code == 0
    assert len(http.calls) == 3  # three pages for the first site, and no question for the others
    # Days after the day of the run are not asked for.
    assert http.calls[0][1]["params"]["datetime"] == "2026-10-01T00:00:00Z/2026-12-24T00:00:00Z"
    lines = capsys.readouterr().out.splitlines()
    took = "  Sentinel 2 took images on 2 days, in 2 passes: 2026-12-21, 2026-12-23"
    assert lines[:7] == [
        "hassi: 2026-10-01 to 2026-12-31, 92 days",
        f"{took} (it could take images on 84 of the 92 days: {NOT_YET})",
        "  In the catalogue: 4 images in 2 tiles (31SGR, 32SKA)",
        "too-early: 2014-01-01 to 2014-12-31, 365 days",
        "  Sentinel 2 has no image: the record starts on 2015-06-27",
        "to-come: 2027-01-01 to 2027-03-31, 90 days",
        f"  Sentinel 2 has no image: {NOT_YET}",
    ]
    assert lines[7] == ""
    assert lines[8] == f"{'Images:':<11} {run_dir / 's2_images.csv'}"
    assert lines[9].split()[0] == "sha256"
    assert lines[10] == f"{'Run record:':<11} {run_dir / 'run.json'}"


def test_s2_says_how_to_read_the_result(tmp_path, capsys):
    run_s2(tmp_path, THREE_SITES, real_catalogue())
    out = capsys.readouterr().out
    assert "whose outline contains the site" in out
    assert "Cloud may have hidden the site" in out
    assert "it is not judged yet" in out
    assert "An image of a site is not a search for methane" in out
    assert "The newest images may not be in the catalogue yet" in out


def test_several_images_of_one_tile_in_a_pass_get_a_note():
    # The real case of 2025-09-13: two tiles came twice in the Sentinel 2A pass of that day.
    images = [
        image("2025-09-11", "13SGR", platform="sentinel-2c"),
        image("2025-09-13", "13SGR", platform="sentinel-2b", hour=16),
        image("2025-09-13", "13SGR", 2),
        image("2025-09-13", "13SGR", 2),
        image("2025-09-13", "14SKA", 2),
        image("2025-09-13", "14SKA", 2),
    ]
    assert describe_images(SEPTEMBER, WHOLE, images, 0) == [
        "texas: 2025-09-01 to 2025-09-30, 30 days",
        "  Sentinel 2 took images on 2 days, in 3 passes: 2025-09-11, 2025-09-13",
        "  In the catalogue: 6 images in 2 tiles (13SGR, 14SKA)",
        "  Note: in 1 pass the same tile comes more than once: 2025-09-13",
    ]


def test_one_image_is_written_in_the_singular():
    lines = describe_images(SEPTEMBER, WHOLE, [image("2025-09-11", "13SGR")], 0)
    assert lines[1:] == [
        "  Sentinel 2 took images on 1 day, in 1 pass: 2025-09-11",
        "  In the catalogue: 1 image in 1 tile (13SGR)",
    ]


def test_no_image_in_the_catalogue_is_said_plainly():
    assert describe_images(SEPTEMBER, WHOLE, [], 0)[1:] == [
        "  Sentinel 2: the catalogue holds no image of the site",
    ]


def test_entries_that_could_not_be_read_get_a_note():
    # Without this a change in the catalogue's format could look like "no image".
    assert describe_images(SEPTEMBER, WHOLE, [], 2)[1:] == [
        "  Sentinel 2: no image could be read from the catalogue's answer",
        "  Note: 2 entries of the catalogue could not be read, so more images may exist",
    ]
    lines = describe_images(SEPTEMBER, WHOLE, [image("2025-09-11", "13SGR")], 1)
    assert lines[3] == "  Note: 1 entry of the catalogue could not be read, so more images may exist"


def test_count_text_knows_words_that_do_not_take_an_s():
    assert [count_text(number, "pass", "passes") for number in (0, 1, 2)] == ["0 passes", "1 pass", "2 passes"]
    assert [count_text(number, "day") for number in (0, 1, 2)] == ["0 days", "1 day", "2 days"]


# What is written

def test_s2_writes_one_line_for_each_image(tmp_path, capsys):
    _, _, run_dir = run_s2(tmp_path, THREE_SITES, real_catalogue())
    path = run_dir / "s2_images.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == IMAGE_COLUMNS
    assert rows[0][:5] == ["site_id", "sensed_at", "platform", "relative_orbit", "tile"]
    assert len(rows) == 5
    assert dict(zip(rows[0], rows[4], strict=True)) == {
        "site_id": "hassi",
        "sensed_at": "2026-12-23T10:14:31.025000+00:00",
        "platform": "sentinel-2c",
        "relative_orbit": "22",
        "tile": "32SKA",
        "cloud_cover_tile_pct": "47.47",
        "sun_elevation_deg": "31.995678303302",
        "edge_km": "16.0",
        "tile_products": "1",
        "product_id": "S2C_MSIL1C_20261223T101431_N0513_R022_T32SKA_20261223T120816",
        "datastrip_id": "S2C_OPER_MSI_L1C_DS_2CPS_20261223T120816_S20261223T101452_N05.13",
        "processing_version": "05.13",
        "processed_at": "2026-12-23T12:08:16+00:00",
    }
    # Oldest first, and inside one pass by tile.
    assert [(row[1][:10], row[4]) for row in rows[1:]] == [
        ("2026-12-21", "31SGR"), ("2026-12-21", "32SKA"), ("2026-12-23", "31SGR"), ("2026-12-23", "32SKA"),
    ]
    printed = capsys.readouterr().out
    assert f"sha256 {hashlib.sha256(path.read_bytes()).hexdigest()}" in printed


def test_s2_writes_a_run_record(tmp_path):
    _, path, run_dir = run_s2(tmp_path, THREE_SITES, real_catalogue())
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert (record["tool"], record["command"]) == ("fluxara-check", "s2")
    assert record["started_at"] == "2026-12-23T15:00:01+00:00"
    assert record["finished_at"] == "2026-12-23T15:00:04+00:00"
    assert record["site_list"] == {
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "sites": 3,
    }
    assert record["s2"] == {
        "catalogue_url": "https://stac.dataspace.copernicus.eu/v1/search",
        "collection": "sentinel-2-l1c",
        "page_limit": 100,
        "search_radius_km": 1.0,
    }
    table = run_dir / "s2_images.csv"
    assert record["tables"] == {
        "images": {"file": "s2_images.csv", "sha256": hashlib.sha256(table.read_bytes()).hexdigest(), "rows": 4},
    }

    hassi, too_early, to_come = record["sites"]
    assert (hassi["number"], hassi["site_id"], hassi["raw_pages"]) == (1, "hassi", "raw/site_0001")
    assert hassi["images"] == {"answer": "part", "days_in_record": 84, "days_asked": 92, "reason": NOT_YET}
    assert hassi["image_search"] == {
        "asked": {
            "collections": "sentinel-2-l1c",
            "bbox": "5.98942,31.79101,6.01058,31.80899",
            "datetime": "2026-10-01T00:00:00Z/2026-12-24T00:00:00Z",
            "limit": 100,
        },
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
    assert too_early["images"]["reason"] == "the record starts on 2015-06-27"
    assert (too_early["image_search"], to_come["image_search"]) == (None, None)


def test_s2_keeps_the_pages_as_they_came(tmp_path):
    _, _, run_dir = run_s2(tmp_path, THREE_SITES, real_catalogue())
    kept = sorted(str(path.relative_to(run_dir)) for path in (run_dir / "raw").rglob("*.json"))
    assert kept == [
        "raw/site_0001/s2_images/page_0001.json",
        "raw/site_0001/s2_images/page_0002.json",
        "raw/site_0001/s2_images/page_0003.json",
    ]
    first = json.loads((run_dir / "raw/site_0001/s2_images/page_0001.json").read_text(encoding="utf-8"))
    assert first == load_fixture("s2_small_page1.json")


def test_the_same_answers_give_the_same_table(tmp_path):
    _, _, first = run_s2(tmp_path / "one", THREE_SITES, real_catalogue())
    _, _, second = run_s2(tmp_path / "two", THREE_SITES, real_catalogue())
    assert (first / "s2_images.csv").read_bytes() == (second / "s2_images.csv").read_bytes()


# When something is wrong

def test_s2_says_so_when_the_catalogue_fails(tmp_path, capsys):
    busy = [FakeResponse({}, status=503) for _ in range(5)]  # the first answer and 4 more tries
    http = FakeHTTP([FakeResponse(load_fixture("s2_small_page1.json")), *busy])
    waited = []
    code, _, run_dir = run_s2(tmp_path, THREE_SITES, http, waited)
    assert code == 1
    assert waited == [5, 15, 30, 60]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        "The Copernicus catalogue did not answer as expected: 503 error",
        "Try again later. Pages already received are kept in the run folder.",
    ]
    assert (run_dir / "raw/site_0001/s2_images/page_0001.json").exists()
    assert not (run_dir / "s2_images.csv").exists()
    assert not (run_dir / "run.json").exists()


def test_s2_says_so_when_the_catalogue_answers_in_another_form(tmp_path, capsys):
    code, _, _ = run_s2(tmp_path, THREE_SITES, FakeHTTP([FakeResponse({"code": "NotFound"})]))
    assert code == 1
    assert capsys.readouterr().err.splitlines()[0] == (
        "The Copernicus catalogue did not answer as expected: the answer holds no list of images"
    )


def test_s2_says_when_an_entry_could_not_be_read(tmp_path, capsys):
    good, broken = load_fixture("s2_small_page1.json")["features"]
    broken["properties"]["datetime"] = "yesterday"
    answer = {"type": "FeatureCollection", "features": [good, broken], "links": []}
    code, _, run_dir = run_s2(tmp_path, THREE_SITES, FakeHTTP([FakeResponse(answer)]))
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2:4] == [
        "  In the catalogue: 1 image in 1 tile (32SKA)",
        "  Note: 1 entry of the catalogue could not be read, so more images may exist",
    ]
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["sites"][0]["image_search"]["skipped"] == [broken["id"]]


def test_s2_refuses_a_list_with_problems_and_asks_nobody(tmp_path, capsys):
    http = real_catalogue()
    code, path, run_dir = run_s2(tmp_path, HEADER + "a,95,6.0,2026-10-01,2026-12-31\n", http)
    assert code == 2
    assert http.calls == []
    assert not run_dir.exists()
    assert capsys.readouterr().err.splitlines() == [
        f"{path} has 1 problem(s):",
        "  Line 2: latitude '95' must be a number from -90 to 90",
    ]


def test_help_names_every_command(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--help"])
    assert stopped.value.code == 0
    assert "{sites,emit,s2,fetch,report,wind,methane-table}" in capsys.readouterr().out


def test_a_busy_catalogue_is_asked_again_and_the_run_goes_on(tmp_path, capsys):
    busy = FakeResponse({}, status=429, headers={"Retry-After": "20"})
    pages = [FakeResponse(load_fixture(f"s2_small_page{n}.json")) for n in (1, 2)]
    http = FakeHTTP([busy, pages[0], pages[1], FakeResponse(LAST_PAGE), *([FakeResponse(LAST_PAGE)] * 4)])
    waited = []
    code, _, run_dir = run_s2(tmp_path, THREE_SITES, http, waited)
    assert code == 0
    assert waited == [20]
    assert (run_dir / "s2_images.csv").exists()
