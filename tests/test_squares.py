"""Tests for cutting the square around a site and reading a tile's metadata."""
from datetime import UTC, datetime

import pytest
import rasterio
from fakes import FIXTURES
from s2_files import CRS, NORTH, WEST, band_file, pixel_values

from fluxara_check.squares import cut_square, read_tile_metadata

# The third demo site.
LATITUDE, LONGITUDE = 31.8, 6.0


def test_the_tile_metadata_gives_the_time_the_tile_was_seen():
    # Made from the real file of tile 32SKA of 2026-12-21: its real values, a shorter layout.
    facts = read_tile_metadata((FIXTURES / "s2_tile_metadata_short.xml").read_bytes())
    assert facts == {
        "seen_at": datetime(2026, 12, 21, 10, 32, 2, 641448, tzinfo=UTC),
        "cloudy_pixels_pct": 0.0,
        "degraded_data_pct": 0.0316,
        "crs": "EPSG:32632",
    }
    # The catalogue gives 10:23:39.024 for the same image: the start of the recording.
    started = datetime(2026, 12, 21, 10, 23, 39, 24000, tzinfo=UTC)
    assert int((facts["seen_at"] - started).total_seconds()) == 503  # 8 min 23.6 s


def test_the_first_value_of_a_fact_counts():
    facts = read_tile_metadata(b"<a><CLOUDY_PIXEL_PERCENTAGE>1.5</CLOUDY_PIXEL_PERCENTAGE><b><CLOUDY_PIXEL_PERCENTAGE>9</CLOUDY_PIXEL_PERCENTAGE></b></a>")
    assert facts["cloudy_pixels_pct"] == 1.5


def test_missing_facts_are_none():
    facts = read_tile_metadata(b"<a><b>nothing we use</b></a>")
    assert facts == {"seen_at": None, "cloudy_pixels_pct": None, "degraded_data_pct": None, "crs": None}


def test_the_square_is_cut_around_the_site_and_keeps_its_place_on_the_map(tmp_path):
    data = band_file(tmp_path / "band.jp2")
    facts = cut_square(data, LATITUDE, LONGITUDE, tmp_path / "out" / "square.tif")
    # The same place as in the real tile, moved by the corner of the made up file.
    assert (facts["row"], facts["col"]) == (149, 149)
    assert (facts["pixel_m"], facts["outside_pixels"], facts["zero_pixels"]) == (20.0, 0, 0)
    with rasterio.open(tmp_path / "out" / "square.tif") as square:
        assert (square.width, square.height, square.crs.to_string()) == (200, 200, CRS)
        assert (square.transform.c, square.transform.f) == (WEST + 49 * 20, NORTH - 49 * 20)
        assert (square.read(1) == pixel_values()[49:249, 49:249]).all()
    assert len(facts["sha256"]) == 64


def test_a_square_over_the_edge_of_the_tile_is_filled_with_zero(tmp_path):
    # The tile's west edge is moved 2 km east of the site: 100 pixel columns are outside.
    data = band_file(tmp_path / "band.jp2", west=WEST + 149 * 20 + 10)
    facts = cut_square(data, LATITUDE, LONGITUDE, tmp_path / "square.tif")
    assert facts["col"] == -1
    with rasterio.open(tmp_path / "square.tif") as square:
        values = square.read(1)
    assert (values[:, :101] == 0).all()
    assert (values[:, 101:] > 0).all()
    assert facts["outside_pixels"] == 200 * 101
    assert facts["zero_pixels"] == 200 * 101


def test_the_same_band_gives_the_same_file(tmp_path):
    data = band_file(tmp_path / "band.jp2")
    first = cut_square(data, LATITUDE, LONGITUDE, tmp_path / "one.tif")["sha256"]
    second = cut_square(data, LATITUDE, LONGITUDE, tmp_path / "two.tif")["sha256"]
    assert first == second


def test_a_file_that_is_not_an_image_is_refused(tmp_path):
    with pytest.raises(rasterio.errors.RasterioError):
        cut_square(b"<html>not an image</html>", LATITUDE, LONGITUDE, tmp_path / "square.tif")
