"""
Pictures for the report: a compared square as two halves side by side. The left half is the
pass in band 12, as the ground looks. The right half is the comparison: blue where band 12
got darker than on the earlier passes, orange where it got brighter, light grey where pixels
were left out. A red cross marks the site and a yellow ring the NEAR_M limit around it.

The pictures come from the squares fetch already keeps, so nothing is downloaded (D-060).
"""
import warnings

import numpy
import rasterio
from rasterio.errors import NotGeoreferencedWarning

from fluxara_check.mbmp import NEAR_M, PIXEL_M

# The colour of the comparison is full at this many times the noise of the square.
STRONGEST = 4.0
GAP = 6
LEFT_OUT = (225, 225, 225)
DARKER = (20, 60, 200)
BRIGHTER = (200, 90, 20)
SITE = (255, 0, 0)
RING = (255, 255, 0)


def grey(values):
    """Band 12 as grey, stretched between its 2nd and 98th percentile. No data is black."""
    values = numpy.asarray(values, dtype="float64")
    good = numpy.isfinite(values) & (values > 0)
    low, high = numpy.percentile(values[good], [2, 98]) if good.any() else (0.0, 1.0)
    scaled = numpy.clip((values - low) / max(high - low, 1e-9), 0, 1)
    scaled[~good] = 0
    return numpy.dstack([numpy.round(scaled * 255)] * 3).astype("uint8")


def change(values, noise):
    """The comparison in colour: white at no change, full blue or orange at STRONGEST times the noise."""
    values = numpy.asarray(values, dtype="float64")
    out = numpy.empty(values.shape + (3,), dtype="uint8")
    out[...] = LEFT_OUT
    good = numpy.isfinite(values)
    z = numpy.zeros(values.shape)
    z[good] = numpy.clip(values[good] / noise, -STRONGEST, STRONGEST) / STRONGEST
    for colour, part in ((DARKER, good & (z < 0)), (BRIGHTER, good & (z >= 0))):
        for channel in range(3):
            out[..., channel][part] = numpy.round(255 + (colour[channel] - 255) * numpy.abs(z[part])).astype("uint8")
    return out


def mark(picture):
    """Draw the site as a red cross in the middle, and the NEAR_M ring around it."""
    centre_row, centre_col = picture.shape[0] // 2, picture.shape[1] // 2
    rows, cols = numpy.ogrid[: picture.shape[0], : picture.shape[1]]
    picture[numpy.abs(numpy.hypot(rows - centre_row, cols - centre_col) - NEAR_M / PIXEL_M) < 0.6] = RING
    picture[centre_row, centre_col - 4 : centre_col + 5] = SITE
    picture[centre_row - 4 : centre_row + 5, centre_col] = SITE
    return picture


def square_picture(b12, comparison, noise):
    """The two halves side by side, with a white gap between them."""
    left, right = mark(grey(b12)), mark(change(comparison, noise))
    gap = numpy.full((left.shape[0], GAP, 3), 255, dtype="uint8")
    return numpy.hstack([left, gap, right])


def read_band(path):
    with rasterio.open(path) as square:
        return square.read(1)


def write_png(path, picture):
    """Write the picture as a PNG file. It has no map grid, which rasterio would warn about."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with rasterio.open(path, "w", driver="PNG", width=picture.shape[1], height=picture.shape[0], count=3, dtype="uint8") as out:
            out.write(picture.transpose(2, 0, 1))
