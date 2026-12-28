"""The square around a site, cut from one band of a Sentinel 2 image, and the tile's own metadata."""
import pathlib
from xml.etree import ElementTree

import numpy
import rasterio
from rasterio.io import MemoryFile
from rasterio.warp import transform
from rasterio.windows import Window

from fluxara_check.emit import to_utc_time
from fluxara_check.tables import file_sha256

# 100 pixels each way. Bands 11 and 12 have pixels of 20 m, so the square is 4 km by
# 4 km. Checked on 23 Dec 2026 on a real band of tile 32SKA: 5490 by 5490 pixels of
# 20 m in EPSG:32632, read with rasterio 1.5.2 and GDAL 3.12.2.
HALF_PIXELS = 100
WANTED = ("SENSING_TIME", "CLOUDY_PIXEL_PERCENTAGE", "DEGRADED_MSI_DATA_PERCENTAGE", "HORIZONTAL_CS_CODE")


def read_tile_metadata(data):
    """
    The facts we use from a tile's metadata file (MTD_TL.xml). seen_at is the tile's own
    sensing time, the moment the satellite saw this tile. In the probe of 23 Dec 2026 it
    was 8 min 23.6 s after the start of the recording that the catalogue gives.
    """
    found = {}
    for element in ElementTree.fromstring(data).iter():
        name = element.tag.rsplit("}", 1)[-1]
        if name in WANTED and name not in found:
            found[name] = (element.text or "").strip()

    def number(name):
        return float(found[name]) if found.get(name) else None

    seen = found.get("SENSING_TIME")
    return {
        "seen_at": to_utc_time(seen.replace("Z", "+00:00")) if seen else None,
        "cloudy_pixels_pct": number("CLOUDY_PIXEL_PERCENTAGE"),
        "degraded_data_pct": number("DEGRADED_MSI_DATA_PERCENTAGE"),
        "crs": found.get("HORIZONTAL_CS_CODE"),
    }


def cut_square(data, latitude, longitude, out_path, half=HALF_PIXELS):
    """
    Cut the square of 2 x half pixels centred on the site from one band file (bytes) and
    save it as a GeoTIFF with its map grid. Parts of the square outside the tile are 0,
    which is also the value Sentinel 2 gives where it has no data.
    """
    with MemoryFile(data, ext="jp2") as memory, memory.open() as band:
        xs, ys = transform("EPSG:4326", band.crs, [longitude], [latitude])
        row, col = band.index(xs[0], ys[0])
        window = Window(col - half, row - half, 2 * half, 2 * half)
        values = numpy.zeros((2 * half, 2 * half), dtype=band.dtypes[0])

        top, left = max(row - half, 0), max(col - half, 0)
        bottom, right = min(row + half, band.height), min(col + half, band.width)
        if top < bottom and left < right:
            part = band.read(1, window=Window(left, top, right - left, bottom - top))
            values[top - (row - half):bottom - (row - half), left - (col - half):right - (col - half)] = part
        inside_pixels = max(bottom - top, 0) * max(right - left, 0)
        profile = {
            "driver": "GTiff",
            "width": 2 * half,
            "height": 2 * half,
            "count": 1,
            "dtype": band.dtypes[0],
            "crs": band.crs,
            "transform": band.window_transform(window),
            "compress": "deflate",
        }
        pixel_m = band.res[0]

    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out_path, "w", **profile) as square:
        square.write(values, 1)
    return {
        "row": int(row),
        "col": int(col),
        "x": float(xs[0]),
        "y": float(ys[0]),
        "pixel_m": float(pixel_m),
        "outside_pixels": int(values.size - inside_pixels),
        "zero_pixels": int((values == 0).sum()),
        "sha256": file_sha256(out_path),
    }
