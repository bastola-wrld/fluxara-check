"""NASA's EMIT plume list: which plumes does NASA report near a site?"""
import logging
import pathlib
from datetime import UTC, datetime

from fluxara_check.geometry import distance_to_outline_km, search_box

log = logging.getLogger(__name__)

# NASA's public search service for its data catalogue. The plume list needs no login.
NASA_SEARCH_URL = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
PRODUCT = "EMITL2BCH4PLM"
VERSION = "002"
PAGE_SIZE = 500
HTTP_TIMEOUT = 60  # seconds
CLIENT_ID = "fluxara-check"  # tells NASA which tool is asking


def to_utc_time(text):
    """'2025-09-22T20:49:33Z' -> a datetime in UTC."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def search_params(site, radius_km):
    """What we ask NASA: this product, this period, a box around the site."""
    west, south, east, north = search_box(site.latitude, site.longitude, radius_km)
    return {
        "short_name": PRODUCT,
        "version": VERSION,
        "page_size": PAGE_SIZE,
        "sort_key": "start_date",
        "temporal": f"{site.start}T00:00:00Z,{site.end}T23:59:59Z",
        "bounding_box": f"{west:.5f},{south:.5f},{east:.5f},{north:.5f}",
    }


def fetch_items(http, params, raw_dir):
    """
    Ask NASA page by page and return (items, pages).
    Every page is saved exactly as NASA sent it before anything reads it, so a result can
    always be checked against the original.
    """
    raw_dir = pathlib.Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    items = []
    pages = 0
    headers = {"Client-Id": CLIENT_ID}
    while True:
        response = http.get(NASA_SEARCH_URL, params=params, headers=headers, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        pages += 1
        (raw_dir / f"page_{pages:04d}.json").write_bytes(response.content)

        on_this_page = response.json().get("items", [])
        items.extend(on_this_page)

        # NASA gives a bookmark for the next page. A page that is not full is the last one.
        bookmark = response.headers.get("CMR-Search-After")
        if len(on_this_page) < PAGE_SIZE or not bookmark:
            return items, pages
        headers = {"Client-Id": CLIENT_ID, "CMR-Search-After": bookmark}


def read_outlines(umm):
    """The plume outlines as lists of (longitude, latitude) corners."""
    polygons = (umm.get("SpatialExtent", {})
                   .get("HorizontalSpatialDomain", {})
                   .get("Geometry", {})
                   .get("GPolygons", []))
    outlines = []
    for polygon in polygons:
        points = polygon.get("Boundary", {}).get("Points", [])
        corners = [(point["Longitude"], point["Latitude"]) for point in points]
        if corners:
            outlines.append(corners)
    return outlines


def read_attributes(umm):
    """NASA's extra fields come as a list of {Name, Values}. Make it a simple dict."""
    attributes = {}
    for item in umm.get("AdditionalAttributes", []):
        values = item.get("Values") or [None]
        attributes[item["Name"]] = values[0]
    return attributes


def find_link(umm, ends_with, must_contain=""):
    """First https link whose address ends with `ends_with` and contains `must_contain`."""
    for link in umm.get("RelatedUrls", []):
        url = link.get("URL", "")
        if url.startswith("https://") and url.endswith(ends_with) and must_contain in url:
            return url
    return None


def parse_plume(item):
    """One plume from NASA's answer as a simple dict. None when it has no outline or no time."""
    umm = item["umm"]
    meta = item.get("meta", {})
    outlines = read_outlines(umm)
    times = umm.get("TemporalExtent", {})
    observed = times.get("SingleDateTime") or times.get("RangeDateTime", {}).get("BeginningDateTime")
    if not outlines or not observed:
        return None

    attributes = read_attributes(umm)
    revised = meta.get("revision-date")
    return {
        "granule_id": umm["GranuleUR"],
        "observed_at": to_utc_time(observed),
        "plume_id": attributes.get("PLUME_ID"),
        "cloud_cover_pct": umm.get("CloudCover"),
        "software_version": attributes.get("EMIT_GHG_SOFTWARE_BUILD_VERSION"),
        "metadata_url": find_link(umm, ".json", must_contain="PLMMETA"),
        "quicklook_url": find_link(umm, ".png"),
        "cmr_concept_id": meta.get("concept-id"),
        "revision_date": to_utc_time(revised) if revised else None,
        "outlines": outlines,
    }


def find_plumes(http, site, radius_km, raw_dir):
    """
    The plumes NASA reports within radius_km of a site during its period, oldest first.

    Returns (plumes, counts). Each plume has a "distance_km" from the site to its outline,
    0.0 when the site lies inside the outline. counts says how many pages were read, how
    many plumes lay in the search box, and which could not be read.

    A plume near a site is an observation near that site. It does not say where the gas
    came from.
    """
    items, pages = fetch_items(http, search_params(site, radius_km), raw_dir)
    plumes = []
    skipped = []
    for item in items:
        plume = parse_plume(item)
        if plume is None:
            granule_id = item["umm"].get("GranuleUR")
            log.warning("Skipping %s: no outline or time", granule_id)
            skipped.append(granule_id)
            continue
        distance = min(
            distance_to_outline_km(site.latitude, site.longitude, outline)
            for outline in plume["outlines"]
        )
        if distance <= radius_km:
            plume["distance_km"] = round(distance, 3)
            plumes.append(plume)

    plumes.sort(key=lambda plume: (plume["observed_at"], plume["granule_id"]))
    counts = {"pages": pages, "in_box": len(items), "within_radius": len(plumes), "skipped": skipped}
    return plumes, counts
