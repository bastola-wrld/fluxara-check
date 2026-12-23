"""Band files made for the tests. They copy the map grid of real tile 32SKA, not its pixels."""
import numpy
import rasterio
from rasterio.transform import from_origin

# The real band 12 of tile 32SKA, read on 23 Dec 2026: EPSG:32632, pixels of 20 m, top
# left corner at 199980 east and 3600000 north. The third demo site lies in it at row 3890,
# column 799. These made up files are 300 by 300 pixels, cut so that the site lies near
# their middle at row 149, column 149.
CRS = "EPSG:32632"
WEST = 199980 + (799 - 149) * 20
NORTH = 3600000 - (3890 - 149) * 20


def pixel_values(size=300):
    """Every pixel a different value, so that a square in the wrong place is noticed."""
    rows, cols = numpy.indices((size, size))
    return (rows * size + cols + 1).astype("uint32") % 60000 + 1


def band_file(path, size=300, west=WEST, north=NORTH, values=None):
    """Write a lossless JPEG 2000 band file and return its bytes. Made up values unless given."""
    values = (pixel_values(size) if values is None else values).astype("uint16")
    with rasterio.open(
        path, "w", driver="JP2OpenJPEG", width=size, height=size, count=1, dtype="uint16",
        crs=CRS, transform=from_origin(west, north, 20, 20), QUALITY="100", REVERSIBLE="YES",
    ) as band:
        band.write(values, 1)
    return path.read_bytes()


def scl_file(path, values, west=WEST, north=NORTH):
    """Write a lossless scene class file (8 bit, like the real SCL_20m) and return its bytes."""
    with rasterio.open(
        path, "w", driver="JP2OpenJPEG", width=values.shape[1], height=values.shape[0], count=1, dtype="uint8",
        crs=CRS, transform=from_origin(west, north, 20, 20), QUALITY="100", REVERSIBLE="YES",
    ) as band:
        band.write(values.astype("uint8"), 1)
    return path.read_bytes()
