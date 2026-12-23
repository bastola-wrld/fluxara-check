"""Tests for the command fluxara-check fetch. No network: a fake catalogue and a fake download host."""
import csv
import json
import re
from datetime import UTC, datetime, timedelta

import pytest
import rasterio
import requests
from fakes import FIXTURES, FakeResponse, load_fixture
from s2_files import band_file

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


class Copernicus:
    """The catalogue gives the two real pages. The download host gives made up files."""

    def __init__(self, band, broken=()):
        self.pages = [FakeResponse(load_fixture(f"s2_small_page{n}.json")) for n in (1, 2)] + [FakeResponse(LAST_PAGE)]
        self.band = band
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
            return self.pages.pop(0)
        assert keywords["headers"]["Authorization"] == "Bearer token-1"
        if self.lose_first_download:
            self.lose_first_download = False
            raise requests.ConnectionError("Failed to resolve 'download.dataspace.copernicus.eu'")
        self.downloads.append(url)
        if any(part in url for part in self.broken):
            return Bytes(b"", status=404)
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


def image(day, tile, platform="sentinel-2b"):
    return {"sensed_at": datetime.fromisoformat(f"{day}T10:23:39+00:00"), "platform": platform, "tile": tile, "product_id": f"{day}_{tile}"}


def test_choose_takes_every_tile_of_the_newest_pass_or_the_newest_images():
    images = [image("2026-12-21", "31SGR"), image("2026-12-21", "32SKA"), image("2026-12-23", "31SGR"), image("2026-12-23", "32SKA")]
    assert [(str(i["sensed_at"].date()), i["tile"]) for i in choose(images, True, 5)] == [("2026-12-23", "32SKA"), ("2026-12-23", "31SGR")]
    assert [str(i["sensed_at"].date()) for i in choose(images, False, 3)] == ["2026-12-23", "2026-12-23", "2026-12-21"]
    assert choose(images, True, 1)[0]["tile"] == "32SKA"
    assert choose([], True, 5) == []


def test_fetch_newest_cuts_the_squares_of_the_newest_pass(tmp_path, band, capsys):
    service = Copernicus(band)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert service.logins == 1
    assert len(service.downloads) == 6  # metadata, band 11 and band 12 of two tiles
    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == [
        "hassi: 2026-10-01 to 2026-12-31, 92 days",
        "  Squares cut from 2 of 4 images in the catalogue: 2026-12-23",
        "  Seen 8.4 to 8.4 minutes after the recording started",
        "to-come: 2027-01-01 to 2027-03-31, 90 days",
        "  Sentinel 2 has no image: days after 2026-12-23 had not happened when this run was made",
    ]
    assert "A square is not a search for methane" in "\n".join(lines)

    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == SQUARE_COLUMNS
    assert [row["tile"] for row in rows] == ["31SGR", "32SKA"]
    first = rows[0]
    assert first["problem"] == ""
    assert first["seen_at"] == "2026-12-23T10:22:54.617448+00:00"
    assert (first["site_row"], first["site_col"], first["b12_zero_pixels"]) == ("149", "149", "0")
    assert first["b12_file"] == "site_0001/S2C_MSIL1C_20261223T101431_N0513_R022_T31SGR_20261223T120816_B12.tif"
    with rasterio.open(run_dir / "squares" / first["b12_file"]) as square:
        assert (square.width, square.height) == (200, 200)
    kept = sorted(path.name for path in (run_dir / "squares" / "site_0001").iterdir())
    assert len(kept) == 4 and all(name.endswith(".tif") for name in kept)  # no whole band is kept


def test_fetch_writes_a_run_record_without_any_secret(tmp_path, band):
    _, run_dir = run_fetch(tmp_path / "run", Copernicus(band), "--limit", "3")
    text = (run_dir / "run.json").read_text(encoding="utf-8")
    record = json.loads(text)
    assert record["command"] == "fetch"
    assert record["fetch"] == {
        "catalogue_url": "https://stac.dataspace.copernicus.eu/v1/search",
        "collection": "sentinel-2-l1c",
        "newest_pass_only": False,
        "most_images_per_site": 3,
        "square_pixels": 200,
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


def test_a_lost_connection_is_tried_again_and_counted(tmp_path, band):
    service = Copernicus(band)
    service.lose_first_download = True
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["fetch"]["retries"] == 1
    assert record["sites"][0]["failed"] == 0


def test_an_image_that_cannot_be_fetched_is_named_and_the_others_go_on(tmp_path, band, capsys):
    service = Copernicus(band, broken=["S2C_MSIL1C_20261223T101431_N0513_R022_T31SGR_20261223T120816.SAFE"])
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    out = capsys.readouterr().out
    assert "Squares cut from 1 of 4 images in the catalogue: 2026-12-23" in out
    assert "Note: 1 image could not be fetched: FetchError: download.dataspace.copernicus.eu/" in out
    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        rows = {row["tile"]: row for row in csv.DictReader(handle)}
    assert rows["31SGR"]["problem"].endswith("answered 404")
    assert rows["31SGR"]["b12_file"] == ""
    assert rows["32SKA"]["problem"] == ""


def test_fetch_without_a_login_in_env_stops_before_asking_anyone(tmp_path, band, capsys):
    service = Copernicus(band)
    code, run_dir = run_fetch(tmp_path / "run", service, env="EARTHDATA_TOKEN=abc\n")
    assert code == 1
    assert service.downloads == [] and service.logins == 0
    assert not run_dir.exists()
    assert capsys.readouterr().err.splitlines() == [
        "Cannot log in: .env has no value for CDSE_USERNAME and CDSE_PASSWORD.",
        "Put your Copernicus email and password in .env as CDSE_USERNAME and CDSE_PASSWORD.",
    ]


@pytest.mark.parametrize("limit", ["0", "101", "five"])
def test_the_limit_must_be_a_small_whole_number(tmp_path, band, limit, capsys):
    with pytest.raises(SystemExit) as stopped:
        run_fetch(tmp_path / "run", Copernicus(band), "--limit", limit)
    assert stopped.value.code == 2
    assert "must be a whole number from 1 to 100" in capsys.readouterr().err
