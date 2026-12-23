"""Tests for the command fluxara-check fetch. No network: a fake catalogue and a fake download host."""
import copy
import csv
import json
import re
from datetime import UTC, datetime, timedelta

import numpy
import pytest
import rasterio
import requests
from fakes import FIXTURES, FakeResponse, load_fixture
from s2_files import band_file, scl_file

from fluxara_check import sentinel2
from fluxara_check.cli import SQUARE_COLUMNS, choose, main

HEADER = "site_id,latitude,longitude,start,end\n"
SITES = HEADER + (
    "hassi,31.8,6.0,2026-10-01,2026-12-31\n"  # the saved catalogue pages are the real answer for this site
    "to-come,31.8,6.0,2027-01-01,2027-03-31\n"  # after the day of the run
)
STARTED = datetime(2026, 12, 23, 15, 0, 1, tzinfo=UTC)
LAST_PAGE = {"type": "FeatureCollection", "features": [], "links": [], "numberReturned": 0}
ENV = "CDSE_USERNAME=someone@example.org\nCDSE_PASSWORD=pass=word 1\n"


class Bytes:
    def __init__(self, content, status=200):
        self.status_code = status
        self.content = content
        self.headers = {}


def level_2a_like(image):
    """
    A Level-2A entry for a Level-1C one, made from the real Level-2A entry of 2026-12-21:
    the same recording, tile and strip start, as the real pair of that day has.
    """
    feature = copy.deepcopy(load_fixture("s2_l2a_page1.json")["features"][0])
    properties = image["properties"]
    feature["id"] = image["id"].replace("MSIL1C", "MSIL2A")
    feature["properties"]["grid:code"] = properties["grid:code"]
    feature["properties"]["eopf:datatake_id"] = properties["eopf:datatake_id"]
    start = properties["eopf:datastrip_id"].split("_")[-2]
    feature["properties"]["eopf:datastrip_id"] = f"S2X_OPER_MSI_L2A_DS_TEST_20261223T000000_{start}_N05.13"
    feature["assets"]["SCL_20m"]["alternate"]["https"]["href"] = f"https://download.dataspace.copernicus.eu/scl/{feature['id']}"
    return feature


class Copernicus:
    """The catalogue gives the two real pages. The download host gives made up files."""

    def __init__(self, band, scl, broken=()):
        self.pages = [FakeResponse(load_fixture(f"s2_small_page{n}.json")) for n in (1, 2)] + [FakeResponse(LAST_PAGE)]
        self.level_1c = load_fixture("s2_small_page1.json")["features"] + load_fixture("s2_small_page2.json")["features"]
        self.band = band
        self.scl = scl
        self.l2a_searches = 0
        self.twice = False
        self.broken = set(broken)
        self.metadata = (FIXTURES / "s2_tile_metadata_short.xml").read_bytes()
        self.logins = 0
        self.downloads = []
        self.lose_first_download = False

    def post(self, url, **keywords):
        self.logins += 1
        return FakeResponse({"access_token": "token-1", "expires_in": 1800})

    def get(self, url, **keywords):
        if url.startswith(sentinel2.CATALOGUE_URL):
            assert "Authorization" not in keywords["headers"]  # the catalogue needs no login
            params = keywords.get("params") or {}
            if params.get("collections") == "sentinel-2-l2a":
                self.l2a_searches += 1
                first, last = params["datetime"].split("/")
                same = [f for f in self.level_1c if first <= f["properties"]["datetime"][:19] + "Z" <= last]
                found = [level_2a_like(f) for f in same]
                if self.twice:
                    found += [{**copy.deepcopy(f), "id": f["id"] + "_AGAIN"} for f in found]
                return FakeResponse({"type": "FeatureCollection", "features": found, "links": []})
            return self.pages.pop(0)
        assert keywords["headers"]["Authorization"] == "Bearer token-1"
        if self.lose_first_download:
            self.lose_first_download = False
            raise requests.ConnectionError("Failed to resolve 'download.dataspace.copernicus.eu'")
        self.downloads.append(url)
        if any(part in url for part in self.broken):
            return Bytes(b"", status=404)
        if "/scl/" in url:
            return Bytes(self.scl(url) if callable(self.scl) else self.scl)
        if "MTD_TL.xml" not in url:
            return Bytes(self.band)
        # The short metadata file with the time moved to this image: 503.6 s after the start
        # of the recording, as in the real file of 2026-12-21.
        start = datetime.strptime(re.search(r"_(\d{8}T\d{6})_N", url).group(1), "%Y%m%dT%H%M%S")
        seen = (start + timedelta(seconds=503.617448)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return Bytes(re.sub(rb"2026-12-21T10:32:02.641448Z", seen.encode(), self.metadata))


def run_fetch(tmp_path, service, *options, env=ENV, sites=SITES):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "sites.csv").write_text(sites, encoding="utf-8")
    (tmp_path / ".env").write_text(env, encoding="utf-8")
    code = main(
        ["fetch", str(tmp_path / "sites.csv"), "--out", str(tmp_path / "data"), *options],
        http=service, clock=lambda: STARTED, sleep=lambda _: None, env_path=tmp_path / ".env",
    )
    return code, tmp_path / "data" / "runs" / "20261223T150001Z"


@pytest.fixture
def band(tmp_path):
    return band_file(tmp_path / "band.jp2")


def classes(tmp_path, name, value, centre=None):
    """A scene class file: every pixel value, and the middle 1 km around the site centre."""
    values = numpy.full((300, 300), value)
    if centre is not None:
        values[124:174, 124:174] = centre  # the site is at row 149, column 149
    return scl_file(tmp_path / f"{name}.jp2", values)


@pytest.fixture
def clear(tmp_path):
    return classes(tmp_path, "clear", 5)  # not vegetated


def image(day, tile, platform="sentinel-2b"):
    return {"sensed_at": datetime.fromisoformat(f"{day}T10:23:39+00:00"), "platform": platform, "tile": tile, "product_id": f"{day}_{tile}"}


def test_choose_takes_every_tile_of_the_newest_pass_or_the_newest_images():
    images = [image("2026-12-21", "31SGR"), image("2026-12-21", "32SKA"), image("2026-12-23", "31SGR"), image("2026-12-23", "32SKA")]
    assert [(str(i["sensed_at"].date()), i["tile"]) for i in choose(images, True, 5)] == [("2026-12-23", "32SKA"), ("2026-12-23", "31SGR")]
    assert [str(i["sensed_at"].date()) for i in choose(images, False, 3)] == ["2026-12-23", "2026-12-23", "2026-12-21"]
    assert choose(images, True, 1)[0]["tile"] == "32SKA"
    assert choose([], True, 5) == []


def test_fetch_newest_cuts_the_squares_of_the_newest_pass(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert service.logins == 1
    assert len(service.downloads) == 8  # metadata, band 11, band 12 and scene classes of two tiles
    assert service.l2a_searches == 2
    lines = capsys.readouterr().out.splitlines()
    assert lines[:7] == [
        "hassi: 2026-10-01 to 2026-12-31, 92 days",
        "  Squares cut from 2 of 4 images in the catalogue: 2026-12-23",
        "  Seen 8.4 to 8.4 minutes after the recording started",
        "  Usable passes: 1 of 1",
        "    2026-12-23 10:14 sentinel-2c: usable (clear 100 percent in the middle 1 km, 2 squares)",
        "to-come: 2027-01-01 to 2027-03-31, 90 days",
        "  Sentinel 2 has no image: days after 2026-12-23 had not happened when this run was made",
    ]
    assert "A usable square is not a search for methane" in "\n".join(lines)

    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == SQUARE_COLUMNS
    assert [row["tile"] for row in rows] == ["31SGR", "32SKA"]
    first = rows[0]
    assert first["problem"] == ""
    assert first["seen_at"] == "2026-12-23T10:22:54.617448+00:00"
    assert (first["site_row"], first["site_col"], first["b12_zero_pixels"]) == ("149", "149", "0")
    assert first["b12_file"] == "site_0001/S2C_MSIL1C_20261223T101431_N0513_R022_T31SGR_20261223T120816_B12.tif"
    assert first["l2a_product_id"] == "S2C_MSIL2A_20261223T101431_N0513_R022_T31SGR_20261223T120816"
    assert (first["verdict"], first["clear_pct"], first["cloud_pct"], first["judge_problem"]) == ("usable", "100.0", "0.0", "")
    with rasterio.open(run_dir / "squares" / first["b12_file"]) as square:
        assert (square.width, square.height) == (200, 200)
    kept = sorted(path.name for path in (run_dir / "squares" / "site_0001").iterdir())
    assert len(kept) == 6 and all(name.endswith(".tif") for name in kept)  # no whole band is kept


def test_fetch_writes_a_run_record_without_any_secret(tmp_path, band, clear):
    _, run_dir = run_fetch(tmp_path / "run", Copernicus(band, clear), "--limit", "3")
    text = (run_dir / "run.json").read_text(encoding="utf-8")
    record = json.loads(text)
    assert record["command"] == "fetch"
    assert record["fetch"] == {
        "catalogue_url": "https://stac.dataspace.copernicus.eu/v1/search",
        "collection": "sentinel-2-l1c",
        "newest_pass_only": False,
        "most_images_per_site": 3,
        "square_pixels": 200,
        "judged_from": "Level-2A scene classes (SCL) in the middle of the square",
        "judged_pixels": 50,
        "cloud_limit": 0.05,
        "water_limit": 0.5,
        "logins": 1,
        "retries": 0,
    }
    assert (record["sites"][0]["chosen"], record["sites"][0]["failed"]) == (3, 0)
    assert record["tables"]["squares"]["rows"] == 3
    for secret in ("pass=word", "token-1", "someone@example.org"):
        assert secret not in text
    for path in run_dir.rglob("*"):
        if path.is_file() and path.suffix in (".json", ".csv"):
            assert b"token-1" not in path.read_bytes()


def test_a_lost_connection_is_tried_again_and_counted(tmp_path, band, clear):
    service = Copernicus(band, clear)
    service.lose_first_download = True
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["fetch"]["retries"] == 1
    assert record["sites"][0]["failed"] == 0


def test_an_image_that_cannot_be_fetched_is_named_and_the_others_go_on(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear, broken=["S2C_MSIL1C_20261223T101431_N0513_R022_T31SGR_20261223T120816.SAFE"])
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    out = capsys.readouterr().out
    assert "Squares cut from 1 of 4 images in the catalogue: 2026-12-23" in out
    assert "Note: 1 image could not be fetched: FetchError: download.dataspace.copernicus.eu/" in out
    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        rows = {row["tile"]: row for row in csv.DictReader(handle)}
    assert rows["31SGR"]["problem"].endswith("answered 404")
    assert rows["31SGR"]["b12_file"] == ""
    assert rows["31SGR"]["verdict"] == "not judged"
    assert rows["32SKA"]["problem"] == ""
    assert rows["32SKA"]["verdict"] == "usable"
    # The pass is judged by the square that could be fetched.
    assert "    2026-12-23 10:14 sentinel-2c: usable (clear 100 percent in the middle 1 km, 2 squares)" in out


def test_two_tiles_that_disagree_give_the_pass_the_worse_verdict(tmp_path, band, capsys):
    # The real case of 2026-12-23 in Algeria: one tile said 93 percent cloud, the other 42.
    mostly = classes(tmp_path, "mostly", 5, centre=numpy.where(numpy.arange(2500).reshape(50, 50) < 1050, 9, 5))
    heavy = classes(tmp_path, "heavy", 5, centre=numpy.where(numpy.arange(2500).reshape(50, 50) < 2335, 9, 5))
    service = Copernicus(band, lambda url: heavy if "T31SGR" in url else mostly)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[3:5] == [
        "  Usable passes: 0 of 1",
        "    2026-12-23 10:14 sentinel-2c: cloud (cloud 42 to 93.4 percent in the middle 1 km, 2 squares)",
    ]
    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        verdicts = {row["tile"]: (row["verdict"], row["cloud_pct"]) for row in csv.DictReader(handle)}
    assert verdicts == {"31SGR": ("cloud", "93.4"), "32SKA": ("cloud", "42.0")}


def test_a_square_without_its_level_2a_image_is_not_judged(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear)
    service.level_1c = []  # the catalogue holds no Level-2A image yet
    code, _ = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    out = capsys.readouterr().out
    assert "    2026-12-23 10:14 sentinel-2c: not judged" in out
    assert "Note: 2 squares not judged: 0 Level-2A images match this square" in out


def test_fetch_without_a_login_in_env_stops_before_asking_anyone(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear)
    code, run_dir = run_fetch(tmp_path / "run", service, env="EARTHDATA_TOKEN=abc\n")
    assert code == 1
    assert service.downloads == [] and service.logins == 0
    assert not run_dir.exists()
    assert capsys.readouterr().err.splitlines() == [
        "Cannot log in: .env has no value for CDSE_USERNAME and CDSE_PASSWORD.",
        "Put your Copernicus email and password in .env as CDSE_USERNAME and CDSE_PASSWORD.",
    ]


@pytest.mark.parametrize("limit", ["0", "101", "five"])
def test_the_limit_must_be_a_small_whole_number(tmp_path, band, clear, limit, capsys):
    with pytest.raises(SystemExit) as stopped:
        run_fetch(tmp_path / "run", Copernicus(band, clear), "--limit", limit)
    assert stopped.value.code == 2
    assert "must be a whole number from 1 to 100" in capsys.readouterr().err


def test_a_square_with_two_matching_level_2a_images_is_not_judged(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear)
    service.twice = True
    code, _ = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    out = capsys.readouterr().out
    assert "Note: 2 squares not judged: 2 Level-2A images match this square" in out
