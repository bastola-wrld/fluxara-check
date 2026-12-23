"""The Sentinel 2 images that the Copernicus catalogue holds over a site."""
import logging
import pathlib
from collections import Counter
from datetime import timedelta

from fluxara_check.emit import HTTP_TIMEOUT, to_utc_time
from fluxara_check.geometry import (
    origin_is_inside,
    origin_to_segment,
    search_box,
    to_local_km,
)

log = logging.getLogger(__name__)

# The catalogue of the Copernicus Data Space. Searching it needed no login on
# 23 Dec 2026. The image files themselves name a login in the same answers.
# https://documentation.dataspace.copernicus.eu/APIs/STAC.html (read 23 Dec 2026)
CATALOGUE_URL = "https://stac.dataspace.copernicus.eu/v1/search"

# Level-1C is the light the satellite measured at the top of the atmosphere, laid on a
# map and cut into tiles of about 110 km by 110 km that overlap their neighbours.
# https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l1c (read 23 Dec 2026)
COLLECTION = "sentinel-2-l1c"

# Seen in the catalogue's own answers on 23 Dec 2026: it accepted 100 images in one
# answer. For a box of 1 km around a site it also sent a neighbouring tile whose outline
# does not hold the site, so every outline is checked here against the site itself.
PAGE_LIMIT = 100
SEARCH_RADIUS_KM = 1.0
MOST_PAGES = 200  # for one site. A fault in the paging can then never run for ever.
WHO = {"User-Agent": "fluxara-check"}  # tells the catalogue which tool is asking
UNREADABLE = (AttributeError, IndexError, KeyError, TypeError, ValueError)


class CatalogueError(Exception):
    """The catalogue answered in a way this code does not understand."""


def image_params(site, today):
    """
    What we ask the catalogue: Level-1C images that touch a small box around the site,
    recorded from the first day asked about up to the midnight after the last one.
    Days after today are not asked for.
    """
    west, south, east, north = search_box(site.latitude, site.longitude, SEARCH_RADIUS_KM)
    if west > east:
        # The box crosses the date line. Any box that holds the site finds every image
        # that holds it, so keep the part on the site's own side.
        west, east = (west, 180.0) if site.longitude >= 0 else (-180.0, east)
    until = min(site.end, today) + timedelta(days=1)
    return {
        "collections": COLLECTION,
        "bbox": f"{west:.5f},{south:.5f},{east:.5f},{north:.5f}",
        "datetime": f"{site.start}T00:00:00Z/{until}T00:00:00Z",
        "limit": PAGE_LIMIT,
    }


def next_page(payload, asked):
    """
    The address of the next page, as the catalogue itself names it. None on the last page.
    asked holds the addresses already used, so that no page is ever asked for twice.
    """
    links = [link for link in payload.get("links") or [] if isinstance(link, dict)]
    following = [link for link in links if link.get("rel") == "next"]
    if not following:
        return None
    address = following[0].get("href") or ""
    plain = (following[0].get("method") or "GET").upper() == "GET"
    if not plain:
        raise CatalogueError("the link to the next page is not a plain link")
    if not address.startswith(CATALOGUE_URL + "?"):
        raise CatalogueError("the link to the next page leaves the catalogue")
    if address in asked:
        raise CatalogueError("the catalogue named the same next page twice")
    asked.add(address)
    return address


def fetch_features(http, params, raw_dir):
    """
    Ask the catalogue page by page and return (features, pages).
    Every page is saved exactly as the catalogue sent it, before anything reads it.
    """
    raw_dir = pathlib.Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    features = []
    asked = set()
    url = CATALOGUE_URL
    for page in range(1, MOST_PAGES + 1):
        response = http.get(url, params=params, headers=WHO, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        (raw_dir / f"page_{page:04d}.json").write_bytes(response.content)

        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise CatalogueError("the answer holds no list of images")
        features.extend(payload["features"])

        url, params = next_page(payload, asked), None
        if url is None or not payload["features"]:
            return features, page
    raise CatalogueError(f"more than {MOST_PAGES} pages of images for one site")


def outer_rings(geometry):
    """The outer edges of a GeoJSON shape, each a list of (longitude, latitude) corners."""
    kind = (geometry or {}).get("type")
    if kind == "Polygon":
        polygons = [geometry["coordinates"]]
    elif kind == "MultiPolygon":
        polygons = geometry["coordinates"]
    else:
        return []
    return [[(point[0], point[1]) for point in polygon[0]] for polygon in polygons if polygon]


def depth_inside_km(site, ring):
    """
    How far inside an outline the site lies: the distance to its nearest edge in
    kilometres. None when the site lies outside.
    """
    corners = [to_local_km(lat, lon, site.latitude, site.longitude) for lon, lat in ring]
    if len(corners) < 3 or not origin_is_inside(corners):
        return None
    pieces = zip(corners, corners[1:] + corners[:1], strict=True)
    return min(origin_to_segment(start, end) for start, end in pieces)


def https_address(asset):
    """The https address of one file of an image, or None. The catalogue lists s3 first."""
    if not isinstance(asset, dict):
        return None
    for address in (((asset.get("alternate") or {}).get("https") or {}).get("href"), asset.get("href")):
        if isinstance(address, str) and address.startswith("https://"):
            return address
    return None


def parse_image(feature):
    """
    One image from the catalogue's answer as a simple dict. None when a part is missing
    that this code needs: the name, the outline, the time, the satellite or the tile.

    sensed_at is the time the catalogue gives. It is the moment the satellite began the
    recording that holds the image, and it is the same for every tile of that recording.
    The site itself was seen later in the recording. ESA's naming rules say that the
    first date in a product name is the start of the recording (the datatake), and the
    catalogue's time matched that date in every answer seen on 23 Dec 2026.
    https://sentinel.esa.int/web/sentinel/user-guides/sentinel-2-msi/naming-convention
    (read 23 Dec 2026)
    """
    properties = feature.get("properties") or {}
    name = feature.get("id")
    rings = outer_rings(feature.get("geometry"))
    sensed = properties.get("datetime")
    platform = properties.get("platform")
    tile = (properties.get("grid:code") or "").removeprefix("MGRS-")
    words = (name, sensed, platform, tile)
    if not rings or not all(isinstance(word, str) and word for word in words):
        return None

    processed = properties.get("processing:datetime")
    assets = feature.get("assets") or {}
    files = {"B11": "B11", "B12": "B12", "metadata": "granule_metadata"}
    return {
        "sensed_at": to_utc_time(sensed),
        "platform": platform,
        "relative_orbit": properties.get("sat:relative_orbit"),
        "tile": tile,
        "cloud_cover_tile_pct": properties.get("eo:cloud_cover"),
        "sun_elevation_deg": properties.get("view:sun_elevation"),
        "product_id": name,
        "datastrip_id": properties.get("eopf:datastrip_id"),
        "datatake_id": properties.get("eopf:datatake_id"),
        "processing_version": properties.get("processing:version"),
        "processed_at": to_utc_time(processed) if processed else None,
        "rings": rings,
        "files": {name: https_address(assets.get(key)) for name, key in files.items()},
    }


L2A_COLLECTION = "sentinel-2-l2a"


def strip_start(datastrip_id):
    """'S2B_OPER_MSI_L1C_DS_2BPS_20261221T135444_S20261221T102342_N05.13' -> 'S20261221T102342'."""
    for part in (datastrip_id or "").split("_"):
        if len(part) == 16 and part.startswith("S2") and part[9] == "T":
            return part
    return None


def l2a_params(site, image):
    """What we ask for the Level-2A image of a square: the same small box, the same moment."""
    params = image_params(site, image["sensed_at"].date())
    moment = image["sensed_at"]
    first = (moment - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    last = (moment + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {**params, "collections": L2A_COLLECTION, "datetime": f"{first}/{last}"}


def find_l2a(http, site, image, raw_dir):
    """
    The Level-2A entries made from the same recording, tile and strip as a Level-1C image.
    On 23 Dec 2026 a Level-2A entry carried the same eopf:datatake_id as its Level-1C image,
    and its eopf:datastrip_id ended with the same strip start (S20261221T102342), so even
    a tile that comes twice in one pass finds its own Level-2A image.
    """
    features, _ = fetch_features(http, l2a_params(site, image), raw_dir)
    wanted = (image["datatake_id"], image["tile"], strip_start(image["datastrip_id"]))
    found = {}
    for feature in features:
        properties = (feature.get("properties") or {}) if isinstance(feature, dict) else {}
        tile = (properties.get("grid:code") or "").removeprefix("MGRS-")
        key = (properties.get("eopf:datatake_id"), tile, strip_start(properties.get("eopf:datastrip_id")))
        if all(wanted) and key == wanted:
            found[feature.get("id")] = feature
    return [found[name] for name in sorted(found)]


def same_tile(image):
    """Images with the same answer here show the same tile in the same pass."""
    return (image["platform"], image["sensed_at"], image["tile"])


def find_images(http, site, today, raw_dir):
    """
    The Sentinel 2 images of a site during its period, oldest first.

    An image is one entry of the catalogue whose outline holds the site: a tile of one
    pass. It says that the satellite took a picture of the place. It does not say that
    the place was free of cloud: the cloud cover in the catalogue is for the whole tile.

    Nothing is left out to make the list tidy. One pass gives several images of a site
    where tiles overlap. It can also give two images of one tile: ESA explains that a
    recording can be split into strips, and that a tile where two strips meet is then
    made once for each strip.
    https://sentinel.esa.int/web/sentinel/technical-guides/sentinel-2-msi/anomalies-and-product-features
    (read 23 Dec 2026). Each image says in tile_products how many images of its tile
    the pass has.

    Returns (images, counts). counts says what was asked, how many pages and entries were
    read, which entries could not be read, how many came twice, lay outside the days
    asked about or missed the site, and how many images, passes and days remain.
    """
    asked = image_params(site, today)
    features, pages = fetch_features(http, dict(asked), raw_dir)
    counts = {
        "asked": asked,
        "pages": pages,
        "entries": len(features),
        "skipped": [],
        "repeated": 0,
        "outside_period": 0,
        "outside_outline": 0,
    }
    last_day = min(site.end, today)
    seen = set()
    images = []
    for feature in features:
        try:
            image = parse_image(feature)
        except UNREADABLE:
            image = None
        if image is None:
            name = feature.get("id") if isinstance(feature, dict) else None
            log.warning("Skipping %s: it could not be read", name)
            counts["skipped"].append(name)
            continue
        if image["product_id"] in seen:
            counts["repeated"] += 1
            continue
        seen.add(image["product_id"])
        if not site.start <= image["sensed_at"].date() <= last_day:
            counts["outside_period"] += 1
            continue
        depths = [depth_inside_km(site, ring) for ring in image.pop("rings")]
        inside = [depth for depth in depths if depth is not None]
        if not inside:
            counts["outside_outline"] += 1
            continue
        image["edge_km"] = round(max(inside), 1)
        images.append(image)

    together = Counter(same_tile(image) for image in images)
    for image in images:
        image["tile_products"] = together[same_tile(image)]

    passes = {(image["platform"], image["sensed_at"]) for image in images}
    counts["images"] = len(images)
    counts["passes"] = len(passes)
    counts["days"] = len({moment.date() for _, moment in passes})
    counts["tiles_with_several_images"] = sum(1 for number in together.values() if number > 1)
    images.sort(key=lambda image: (image["sensed_at"], image["platform"], image["tile"], image["product_id"]))
    return images, counts
