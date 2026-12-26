"""Tests for the pictures of a compared square: band 12 beside the comparison, with the site marked."""
import numpy
import pytest
import rasterio

from fluxara_check import pictures


def test_band_12_is_grey_between_its_2nd_and_98th_percentile_and_no_data_is_black():
    values = numpy.tile(numpy.arange(1, 101, dtype="float64"), (100, 1))
    values[0, 0] = 0
    out = pictures.grey(values)
    assert out.shape == (100, 100, 3) and out.dtype == numpy.uint8
    assert tuple(out[0, 0]) == (0, 0, 0)
    assert tuple(out[5, 99]) == (255, 255, 255) and tuple(out[5, 1]) == (0, 0, 0)
    assert (out[..., 0] == out[..., 2]).all()


def test_the_comparison_is_blue_when_darker_orange_when_brighter_and_grey_when_left_out():
    values = numpy.array([[0.0, -0.04, 0.04, -1.0, numpy.nan, -0.02]])
    out = pictures.change(values, noise=0.01)
    assert tuple(out[0, 0]) == (255, 255, 255)
    assert tuple(out[0, 1]) == pictures.DARKER
    assert tuple(out[0, 2]) == pictures.BRIGHTER
    assert tuple(out[0, 3]) == pictures.DARKER  # stronger than 4 times the noise is drawn as 4 times
    assert tuple(out[0, 4]) == pictures.LEFT_OUT
    assert tuple(out[0, 5]) == (138, 158, 228)  # half way to blue at 2 times the noise


def test_the_site_is_a_red_cross_in_the_middle_with_the_500_m_ring_around_it():
    out = pictures.mark(numpy.zeros((200, 200, 3), dtype="uint8"))
    assert tuple(out[100, 100]) == pictures.SITE and tuple(out[100, 104]) == pictures.SITE and tuple(out[96, 100]) == pictures.SITE
    assert tuple(out[100, 125]) == pictures.RING and tuple(out[75, 100]) == pictures.RING
    assert tuple(out[100, 112]) == (0, 0, 0) and tuple(out[100, 140]) == (0, 0, 0)


@pytest.mark.filterwarnings("ignore::rasterio.errors.NotGeoreferencedWarning")
def test_the_two_halves_sit_side_by_side_with_a_white_gap(tmp_path):
    b12 = numpy.full((200, 200), 4000.0)
    comparison = numpy.zeros((200, 200))
    comparison[90:100, 100:120] = -0.05
    out = pictures.square_picture(b12, comparison, 0.01)
    assert out.shape == (200, 406, 3)
    assert (out[:, 200:206] == 255).all()
    assert tuple(out[95, 206 + 110]) == pictures.DARKER
    path = tmp_path / "square.png"
    pictures.write_png(path, out)
    assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    with rasterio.open(path) as square:
        assert (square.read().transpose(1, 2, 0) == out).all()
