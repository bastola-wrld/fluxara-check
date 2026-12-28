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
from s2_files import band_file, pixel_values, scl_file

from fluxara_check import sentinel2
from fluxara_check.cdse import Copernicus as Login
from fluxara_check.cli import (
    SQUARE_COLUMNS,
    against_text,
    choose,
    compare_lines,
    compare_one,
    earlier_images,
    main,
    reference_row,
)
from fluxara_check.sites import Site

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

    def __init__(self, band, scl, broken=(), one_orbit=False):
        pages = [load_fixture(f"s2_small_page{n}.json") for n in (1, 2)]
        if one_orbit:  # made up: the pass of 2026-12-21 moved to the orbit of 2026-12-23
            for feature in pages[1]["features"]:
                feature["properties"]["sat:relative_orbit"] = 22
        self.pages = [FakeResponse(page) for page in pages] + [FakeResponse(LAST_PAGE)]
        self.level_1c = pages[0]["features"] + pages[1]["features"]
        self.band = band
        self.scl = scl
        self.l2a_searches = 0
        self.twice = False
        self.broken = set(broken)
        self.metadata = (FIXTURES / "s2_tile_metadata_short.xml").read_bytes()
        self.logins = 0
        self.downloads = []
        self.lose_first_download = False
        self.busy_l2a = 0  # this many Level-2A searches answer 429 first

    def post(self, url, **keywords):
        self.logins += 1
        return FakeResponse({"access_token": "token-1", "expires_in": 1800})

    def get(self, url, **keywords):
        if url.startswith(sentinel2.CATALOGUE_URL):
            assert "Authorization" not in keywords["headers"]  # the catalogue needs no login
            params = keywords.get("params") or {}
            if params.get("collections") == "sentinel-2-l2a":
                if self.busy_l2a:
                    self.busy_l2a -= 1
                    return FakeResponse({}, status=429)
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
            return Bytes(self.band(url) if callable(self.band) else self.band)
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


def image(day, tile, platform="sentinel-2b", orbit=65):
    return {
        "sensed_at": datetime.fromisoformat(f"{day}T10:23:39+00:00"), "platform": platform, "tile": tile,
        "product_id": f"{day}_{tile}", "relative_orbit": orbit,
    }


def test_earlier_images_are_the_same_tile_and_orbit_newest_first_and_at_most_six():
    days = [f"2026-12-{day:02d}" for day in range(1, 23, 2)]
    images = [image(day, "32SKA") for day in days] + [image("2026-12-21", "31SGR"), image("2026-12-20", "32SKA", orbit=22)]
    target = image("2026-12-23", "32SKA")
    found = earlier_images(images + [target], target)
    assert [str(i["sensed_at"].date()) for i in found] == days[::-1][:6]
    assert earlier_images(images, image("2026-12-01", "32SKA")) == []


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
    assert lines[:5] + lines[8:10] == [
        "hassi: 2026-10-01 to 2026-12-31, 92 days",
        "  Squares cut from 2 of 4 images in the catalogue: 2026-12-23",
        "  Seen 8.4 to 8.4 minutes after the recording started",
        "  Usable passes: 1 of 1",
        "    2026-12-23 10:14 sentinel-2c: usable (clear 100 percent in the middle 1 km, 2 squares)",
        "to-come: 2027-01-01 to 2027-03-31, 90 days",
        "  Sentinel 2 has no image: days after 2026-12-23 had not happened when this run was made",
    ]
    assert lines[5:8] == [
        "  Compared with an earlier pass of the same tile and orbit:",
        "    2026-12-23 32SKA: not compared (no earlier image of the same tile and orbit in the period)",
        "    2026-12-23 31SGR: not compared (no earlier image of the same tile and orbit in the period)",
    ]
    assert "Neither names a source." in "\n".join(lines)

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
    assert (first["comparison"], first["reference_product_id"], first["mbmp_file"]) == ("not compared", "", "")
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
        "compared_with": "the middle value of up to median_of usable earlier images of the same tile and orbit in the period",
        "comparison_method": "MBMP after Varon et al. 2021, doi:10.5194/amt-14-2771-2021",
        "median_of": 3,
        "most_reference_tries": 6,
        "kept_classes": [2, 4, 5, 7],
        "hot_ratio": 1.0,
        "hot_factor": 2.0,
        "hot_grow_pixels": 5,
        "dark_sigmas": 2.0,
        "b11_sigmas": 3.0,
        "b11_patch_noises": 1.0,
        "cloud_classes": [3, 8, 9, 10],
        "cloud_gap_pixels": 5,
        "cloudy_references_passed_over": True,
        "angles_and_patch_kept": True,
        "smallest_patch_pixels": 30,
        "near_m": 500.0,
        "fewest_kept": 0.5,
        "logins": 1,
        "retries": 0,
        "catalogue_retries": 0,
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


def squares_of(run_dir):
    with (run_dir / "s2_squares.csv").open(encoding="utf-8", newline="") as handle:
        return {(row["sensed_at"][:10], row["tile"]): row for row in csv.DictReader(handle)}


def test_the_newest_pass_is_compared_with_the_earlier_pass_of_its_orbit(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear, one_orbit=True)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert len(service.downloads) == 16  # the two earlier squares are judged and then fetched
    assert service.l2a_searches == 4
    lines = capsys.readouterr().out.splitlines()
    assert lines[5:8] == [
        "  Compared with an earlier pass of the same tile and orbit:",
        "    2026-12-23 32SKA against 2026-12-21: no dark patch near the site (noise 0)",
        "    2026-12-23 31SGR against 2026-12-21: no dark patch near the site (noise 0)",
    ]
    rows = squares_of(run_dir)
    assert len(rows) == 2  # the earlier squares are kept as files, not as rows
    row = rows[("2026-12-23", "32SKA")]
    assert row["reference_product_id"] == "S2B_MSIL1C_20261221T102339_N0513_R065_T32SKA_20261221T135444"
    assert row["reference_sensed_at"] == "2026-12-21T10:23:39.024000+00:00"
    assert row["reference_tries"] == "1"
    assert row["reference_b12_file"] == "site_0001/S2B_MSIL1C_20261221T102339_N0513_R065_T32SKA_20261221T135444_B12.tif"
    assert (row["kept_pct"], row["dark_pixels"], row["patch_pixels"], row["compare_problem"]) == ("100.0", "0", "", "")
    with rasterio.open(run_dir / "squares" / row["mbmp_file"]) as picture:
        assert (picture.width, picture.height, picture.dtypes[0]) == (200, 200, "float32")
        assert abs(float(numpy.nanmax(numpy.abs(picture.read(1))))) < 1e-6


def test_a_darker_band_12_at_the_site_is_a_dark_patch(tmp_path, clear, capsys):
    rng = numpy.random.default_rng(7)
    values = pixel_values().astype("float64")
    plain = band_file(tmp_path / "plain.jp2", values=values)
    earlier = band_file(tmp_path / "earlier.jp2", values=values * (1 + 0.01 * rng.standard_normal(values.shape)))
    later = values * (1 + 0.01 * rng.standard_normal(values.shape))
    later[145:153, 145:153] *= 0.85  # band 12 loses 15 percent of its light right at the site
    darker = band_file(tmp_path / "darker.jp2", values=later)

    def band(url):
        if "_B12.jp2" not in url:
            return plain
        return darker if "20261223" in url else earlier

    service = Copernicus(band, clear, one_orbit=True)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    out = capsys.readouterr().out
    line = re.search(r"    2026-12-23 32SKA against 2026-12-21: dark patch near the site \((\d+) pixels, 0 m from the site, strength (\S+), noise (\S+)\)", out)
    assert line, out
    assert 55 <= int(line.group(1)) <= 70  # the block of 64, and at 2 times the noise a few pixels touching it
    assert -0.17 < float(line.group(2)) < -0.13
    assert 0.01 < float(line.group(3)) < 0.02
    row = squares_of(run_dir)[("2026-12-23", "32SKA")]
    assert (row["comparison"], row["patch_distance_m"]) == ("dark patch near the site", "0")
    assert int(row["bright_patch_pixels"]) < int(row["patch_pixels"])
    assert float(row["patch_lowest"]) <= float(row["patch_strength"])
    # the patch is kept as a mask for its methane (D-066)
    assert row["patch_file"] == f"site_0001/{row['product_id']}_PATCH.tif"
    with rasterio.open(run_dir / "squares" / row["patch_file"]) as mask:
        kept = mask.read(1)
    assert kept.sum() == int(row["patch_pixels"]) and kept[100, 100] == 1 and kept[10, 10] == 0  # the site is at 100, 100
    # the short test metadata has no angle grids, which is said, not hidden
    assert row["sun_zenith"] == "" and "lacks the corner, the sun angles" in row["angle_problem"]


def angle_grids(sun_at, view_at):
    """Sun and band 12 view grids of 23 by 23 points at 5 km, as a tile metadata file has, made up."""
    def grid(value):
        rows = "".join(
            "<VALUES>" + " ".join(f"{value(row, col):.3f}" for col in range(23)) + "</VALUES>" for row in range(23)
        )
        return f"<Zenith><COL_STEP unit=\"m\">5000</COL_STEP><ROW_STEP unit=\"m\">5000</ROW_STEP><Values_List>{rows}</Values_List></Zenith>"
    return (
        f"<Tile_Angles><Sun_Angles_Grid>{grid(sun_at)}</Sun_Angles_Grid>"
        f'<Viewing_Incidence_Angles_Grids bandId="12" detectorId="3">{grid(view_at)}</Viewing_Incidence_Angles_Grids>'
        "</Tile_Angles>"
    ).encode()


def test_fetch_keeps_the_sun_and_view_angles_at_the_site(tmp_path, band, clear):
    service = Copernicus(band, clear)
    grids = angle_grids(lambda row, col: 50 + row + col / 100, lambda row, col: 2 + col / 10)
    service.metadata = service.metadata.replace(b"</n1:Geometric_Info>", grids + b"</n1:Geometric_Info>")
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    row = squares_of(run_dir)[("2026-12-23", "32SKA")]
    # the site is 799 columns and 3890 rows of 20 m from the corner: grid point 16 down, 3 across
    assert (float(row["sun_zenith"]), float(row["view_zenith"])) == (66.03, 2.3)
    assert row["angle_problem"] == ""


def test_a_cloudy_earlier_pass_is_not_used_and_its_bands_are_not_downloaded(tmp_path, band, capsys):
    cloudy = classes(tmp_path, "cloudy", 9)
    clear = classes(tmp_path, "clear", 5)
    service = Copernicus(band, lambda url: cloudy if "20261221" in url else clear, one_orbit=True)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert len(service.downloads) == 10  # only the scene classes of the two earlier squares
    out = capsys.readouterr().out
    assert "    2026-12-23 32SKA: not compared (none of the 1 earlier image of the same tile and orbit is usable)" in out
    row = squares_of(run_dir)[("2026-12-23", "32SKA")]
    assert (row["comparison"], row["reference_tries"], row["reference_product_id"]) == ("not compared", "1", "")


def test_an_earlier_square_already_fetched_is_used_again(tmp_path, band, clear, capsys):
    service = Copernicus(band, clear, one_orbit=True)
    code, run_dir = run_fetch(tmp_path / "run", service, "--limit", "4")
    assert code == 0
    assert len(service.downloads) == 16  # four squares, each fetched and judged once
    assert service.l2a_searches == 4
    rows = squares_of(run_dir)
    assert rows[("2026-12-23", "31SGR")]["comparison"] == "no dark patch near the site"
    assert rows[("2026-12-23", "31SGR")]["patch_file"] == ""  # no patch, no mask
    assert rows[("2026-12-21", "31SGR")]["compare_problem"] == "no earlier image of the same tile and orbit in the period"


def test_a_square_that_is_not_usable_is_not_compared(tmp_path, band, capsys):
    cloudy = classes(tmp_path, "cloudy", 9)
    service = Copernicus(band, cloudy, one_orbit=True)
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert len(service.downloads) == 8  # no earlier square is looked at
    assert "Compared with an earlier pass" not in capsys.readouterr().out
    assert squares_of(run_dir)[("2026-12-23", "32SKA")]["compare_problem"] == "the square is cloud"


def test_an_earlier_image_is_judged_and_fetched_only_once(tmp_path, band, clear):
    service = Copernicus(band, clear)
    login = Login(service, {"CDSE_USERNAME": "someone@example.org", "CDSE_PASSWORD": "x"}, lambda: STARTED, lambda _: None)
    site = Site("hassi", 31.8, 6.0, datetime(2026, 10, 1).date(), datetime(2026, 12, 31).date())
    earlier = sentinel2.parse_image(service.level_1c[2])
    known = {}
    first = reference_row(service, login, site, earlier, known, tmp_path / "squares", tmp_path / "raw")
    assert first["verdict"] == "usable" and first["b12_file"]
    asked = len(service.downloads)
    assert asked == 4
    assert reference_row(service, login, site, earlier, known, tmp_path / "squares", tmp_path / "raw") is first
    assert len(service.downloads) == asked


def test_a_busy_catalogue_does_not_leave_squares_not_judged(tmp_path, band, clear, capsys):
    # The real case of 23 Dec 2026: 10 Level-2A searches in a row answered 429.
    service = Copernicus(band, clear)
    service.busy_l2a = 3
    code, run_dir = run_fetch(tmp_path / "run", service, "--newest")
    assert code == 0
    assert "Usable passes: 1 of 1" in capsys.readouterr().out
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["fetch"]["catalogue_retries"] == 3
    assert {row["verdict"] for row in squares_of(run_dir).values()} == {"usable"}


def square_files(square_dir, name, seed, plume=False, cloud=False, cloud_rows=0, cloud_bottom=0):
    """A made up square of 200 pixels on disk, as fetch keeps it, and the row that names its files."""
    rng = numpy.random.default_rng(seed)
    b11 = 4800 * (1 + 0.015 * rng.standard_normal((200, 200)))
    b12 = 0.78 * b11 * (1 + 0.015 * rng.standard_normal((200, 200)))
    if plume:
        b12[98:106, 98:106] *= 0.9
    scl = numpy.full((200, 200), 9 if cloud else 5)
    scl[:cloud_rows, :] = 9  # cloud over the top rows of the square
    scl[200 - cloud_bottom:, :] = 9  # and over the bottom rows
    row = {"product_id": name, "verdict": "cloud" if cloud else "usable", "problem": None}
    for key, values in (("b11", b11), ("b12", b12), ("scl", scl)):
        with rasterio.open(
            square_dir / f"{name}_{key}.tif", "w", driver="GTiff", width=200, height=200, count=1, dtype="float32",
            crs="EPSG:32632", transform=rasterio.transform.from_origin(WEST_M, NORTH_M, 20, 20),
        ) as square:
            square.write(values.astype("float32"), 1)
        row[f"{key}_file"] = f"{square_dir.name}/{name}_{key}.tif"
    return row


WEST_M, NORTH_M = 212980, 3525180


def test_a_pass_is_compared_with_the_middle_of_its_three_newest_usable_earlier_passes(tmp_path):
    square_dir = tmp_path / "squares" / "site_0001"
    square_dir.mkdir(parents=True)
    days = ["2026-12-21", "2026-12-18", "2026-12-16", "2026-12-13", "2026-12-11"]
    images = [
        {"product_id": f"P{day}", "tile": "32SKA", "relative_orbit": 22, "sensed_at": datetime.fromisoformat(f"{day}T10:23:39+00:00")}
        for day in ["2026-12-23", *days]
    ]
    known = {}
    for number, image in enumerate(images[1:], start=1):
        row = square_files(square_dir, image["product_id"], number, cloud=image["sensed_at"].day in (18,))
        known[image["product_id"]] = {**row, "sensed_at": image["sensed_at"]}
    row = {name: None for name in SQUARE_COLUMNS}
    row.update(square_files(square_dir, "P2026-12-23", 0, plume=True))
    compare_one(None, None, None, images[0], row, images, known, square_dir, tmp_path / "raw")
    assert row["comparison"] == "dark patch near the site"
    assert (row["references"], row["reference_tries"]) == (3, 4)  # the cloudy pass of 18 Dec is passed over
    assert row["reference_days"] == "2026-12-21;2026-12-16;2026-12-13"
    assert row["reference_product_id"] == "P2026-12-21"
    assert row["mbmp_file"] == "site_0001/P2026-12-23_MBMP.tif"
    assert row["moved_patch_pixels"] == 0 and abs(row["patch_b11_change"]) < row["b11_noise"]


def test_the_earlier_days_are_named_one_or_as_a_middle_value():
    assert against_text("2026-12-21") == "2026-12-21"
    assert against_text("2026-12-21;2026-12-16") == "the middle of 2026-12-21 and 2026-12-16"
    assert against_text("2026-12-21;2026-12-16;2026-12-13") == "the middle of 2026-12-21, 2026-12-16 and 2026-12-13"


def test_a_patch_where_band_11_changed_too_is_named_but_not_counted():
    row = {name: None for name in SQUARE_COLUMNS}
    row.update({"sensed_at": datetime(2022, 10, 9, 18, 12, tzinfo=UTC), "tile": "12SVB", "verdict": "usable",
                "reference_days": "2022-10-04;2022-09-24", "references": 2, "comparison": "no dark patch near the site",
                "noise": 0.0071, "moved_patch_pixels": 49})
    assert compare_lines([row]) == [
        "    2022-10-09 12SVB against the middle of 2022-10-04 and 2022-09-24: no dark patch near the site (noise 0.0071)",
        "      a dark patch of 49 pixels where band 11 changed too, not counted",
    ]


def cloudy_case(tmp_path, target_cloud_rows=0):
    """The case of Casa Grande in November 2022: one earlier pass with so much cloud that, with 100 m around it, half the square is gone."""
    square_dir = tmp_path / "squares" / "site_0001"
    square_dir.mkdir(parents=True)
    days = ["2022-11-03", "2022-10-29", "2022-10-24", "2022-10-19"]
    images = [
        {"product_id": f"P{day}", "tile": "12SVB", "relative_orbit": 84, "sensed_at": datetime.fromisoformat(f"{day}T18:15:00+00:00")}
        for day in ["2022-11-08", *days]
    ]
    known = {}
    for number, image in enumerate(images[1:], start=1):
        row = square_files(square_dir, image["product_id"], number, cloud_rows=96 if number == 1 else 0)  # 96 rows and 5 more: 49.5 percent left
        known[image["product_id"]] = {**row, "sensed_at": image["sensed_at"]}
    row = {name: None for name in SQUARE_COLUMNS}
    row.update(square_files(square_dir, "P2022-11-08", 0, cloud_rows=target_cloud_rows))
    compare_one(None, None, None, images[0], row, images, known, square_dir, tmp_path / "raw")
    return row


def test_an_earlier_pass_that_leaves_too_little_clear_ground_is_passed_over(tmp_path):
    row = cloudy_case(tmp_path)
    assert row["comparison"] == "no dark patch near the site"
    assert row["cloudy_reference_days"] == "2022-11-03"
    assert row["reference_days"] == "2022-10-29;2022-10-24;2022-10-19"
    assert (row["references"], row["reference_tries"]) == (3, 4)
    assert row["kept_pct"] == 100.0


def test_a_pass_too_cloudy_itself_keeps_its_references_and_is_not_compared(tmp_path):
    row = cloudy_case(tmp_path, target_cloud_rows=110)
    assert row["cloudy_reference_days"] is None
    assert row["reference_days"] == "2022-11-03;2022-10-29;2022-10-24"
    assert row["comparison"] == "not compared"
    assert row["compare_problem"].startswith("only ")


def test_a_pass_over_a_cloudy_earlier_pass_says_so():
    row = {name: None for name in SQUARE_COLUMNS}
    row.update({"sensed_at": datetime(2022, 11, 8, 18, 15, tzinfo=UTC), "tile": "12SVB", "verdict": "usable",
                "reference_days": "2022-10-29;2022-10-24;2022-10-19", "references": 3, "comparison": "no dark patch near the site",
                "noise": 0.0071, "cloudy_reference_days": "2022-11-03"})
    assert compare_lines([row])[1] == "      passed over as too cloudy: 2022-11-03"


def test_earlier_passes_are_judged_together_not_one_by_one(tmp_path):
    # Cloud over the top of one earlier pass and the bottom of the next: each leaves 67.5 percent
    # clear ground alone, both together 35 percent, so the second is passed over.
    square_dir = tmp_path / "squares" / "site_0001"
    square_dir.mkdir(parents=True)
    days = ["2022-11-03", "2022-10-29", "2022-10-24", "2022-10-19"]
    images = [
        {"product_id": f"P{day}", "tile": "12SVB", "relative_orbit": 84, "sensed_at": datetime.fromisoformat(f"{day}T18:15:00+00:00")}
        for day in ["2022-11-08", *days]
    ]
    clouds = {1: {"cloud_rows": 60}, 2: {"cloud_bottom": 60}}
    known = {}
    for number, image in enumerate(images[1:], start=1):
        row = square_files(square_dir, image["product_id"], number, **clouds.get(number, {}))
        known[image["product_id"]] = {**row, "sensed_at": image["sensed_at"]}
    row = {name: None for name in SQUARE_COLUMNS}
    row.update(square_files(square_dir, "P2022-11-08", 0))
    compare_one(None, None, None, images[0], row, images, known, square_dir, tmp_path / "raw")
    assert row["cloudy_reference_days"] == "2022-10-29"
    assert row["reference_days"] == "2022-11-03;2022-10-24;2022-10-19"
    assert row["kept_pct"] == 67.5
