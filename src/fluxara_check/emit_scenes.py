"""The scenes EMIT took over a site: the times it looked, plume or no plume."""
import logging
import pathlib
from datetime import date, timedelta

from fluxara_check.emit import (
    PAGE_SIZE,
    fetch_items,
    find_link,
    read_attributes,
    read_outlines,
    to_utc_time,
)
from fluxara_check.geometry import distance_to_outline_km, search_box

log = logging.getLogger(__name__)

# NASA's methane enhancement product holds one entry for every scene EMIT captured, with
# or without a plume. Version 002 runs from 2022-08-09 to 2026-08-31. Version 003 runs
# from 2022-08-09 to the present.
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4enh-002 (read 23 Dec 2026)
# https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4enh-003 (read 23 Dec 2026)
SCENE_PRODUCT = "EMITL2BCH4ENH"
SCENE_VERSIONS = ("002", "003")
VERSION_002_END = date(2026, 8, 31)

# Seen in NASA's own answers on 23 Dec 2026 for the scene of 2025-09-22T20:49:33Z:
# version 002 gives cloud cover 77 and version 003 gives 9. The version 003 outline is a
# near square with sides of about 81 km. It lies inside the version 002 outline to within
# 2 m, and the corners of version 002 reach up to 15.2 km outside it. Version 003 was made
# for that scene only on 7 Dec 2026, so it may not hold every older scene yet. That is why
# both versions are asked, the newer outline decides, and cloud cover is kept from both
# without being judged.
#
# Scenes are searched this far around the site, about twice those 15.2 km, so that the
# version 003 entry of a scene is found when its version 002 entry holds the site.
SEARCH_MARGIN_KM = 30.0
SAME_PASS = timedelta(minutes=5)


def scene_params(site, version):
    """What we ask NASA: scenes of one version, in the site's period, that come near the site."""
    west, south, east, north = search_box(site.latitude, site.longitude, SEARCH_MARGIN_KM)
    return {
        "short_name": SCENE_PRODUCT,
        "version": version,
        "page_size": PAGE_SIZE,
        "sort_key": "start_date",
        "temporal": f"{site.start}T00:00:00Z,{site.end}T23:59:59Z",
        "bounding_box": f"{west:.5f},{south:.5f},{east:.5f},{north:.5f}",
    }


def parse_scene(item):
    """One scene from NASA's answer as a simple dict. None when it has no outline or no time."""
    umm = item["umm"]
    outlines = read_outlines(umm)
    times = umm.get("TemporalExtent", {})
    span = times.get("RangeDateTime", {})
    started = span.get("BeginningDateTime") or times.get("SingleDateTime")
    if not outlines or not started:
        return None

    ended = span.get("EndingDateTime")
    attributes = read_attributes(umm)
    return {
        "granule_id": umm["GranuleUR"],
        "started_at": to_utc_time(started),
        "ended_at": to_utc_time(ended) if ended else None,
        "cloud_cover_pct": umm.get("CloudCover"),
        "orbit": attributes.get("ORBIT"),
        "scene": attributes.get("SCENE"),
        "solar_zenith": attributes.get("SOLAR_ZENITH"),
        "quicklook_url": find_link(umm, ".png"),
        "outlines": outlines,
    }


def holds(site, outlines):
    """Does one of these outlines hold the site?"""
    return any(
        distance_to_outline_km(site.latitude, site.longitude, outline) == 0.0
        for outline in outlines
    )


def find_looks(http, site, raw_dir):
    """
    The times EMIT looked at a site during its period, oldest first.

    A look is a scene whose outline holds the site. It says that EMIT took a picture of
    the place. It does not say that the place was free of cloud. A look that only version
    002 knows has no granule_v003. Its outline may be too wide, so the site may lie
    outside the picture.

    Returns (looks, counts). counts says how many pages and scene entries were read, how
    many scenes came near the site but missed it, which entries could not be read, and
    how many looks only version 002 knows.
    """
    by_start = {}
    counts = {"pages": 0, "entries": 0, "outside_outline": 0, "skipped": []}
    for version in SCENE_VERSIONS:
        if version == "002" and site.start > VERSION_002_END:
            continue
        folder = pathlib.Path(raw_dir) / f"v{version}"
        items, pages = fetch_items(http, scene_params(site, version), folder)
        counts["pages"] += pages
        for item in items:
            scene = parse_scene(item)
            if scene is None:
                granule_id = item["umm"].get("GranuleUR")
                log.warning("Skipping %s: no outline or time", granule_id)
                counts["skipped"].append(granule_id)
                continue
            counts["entries"] += 1
            by_start.setdefault(scene["started_at"], {})[version] = scene

    looks = []
    for started_at in sorted(by_start):
        versions = by_start[started_at]
        newest = versions[max(versions)]
        if not holds(site, newest["outlines"]):
            counts["outside_outline"] += 1
            continue
        old = versions.get("002", {})
        new = versions.get("003", {})
        looks.append({
            "started_at": started_at,
            "ended_at": newest["ended_at"],
            "granule_v002": old.get("granule_id"),
            "granule_v003": new.get("granule_id"),
            "cloud_cover_v002": old.get("cloud_cover_pct"),
            "cloud_cover_v003": new.get("cloud_cover_pct"),
            "orbit": newest["orbit"],
            "scene": newest["scene"],
            "solar_zenith": newest["solar_zenith"],
            "plumes_within_radius": 0,
            "quicklook_url": newest["quicklook_url"],
        })
    counts["looks"] = len(looks)
    counts["version_002_only"] = sum(1 for look in looks if look["granule_v003"] is None)
    return looks, counts


def link_plumes(looks, plumes):
    """
    Count for every look the nearby plumes seen in the same pass.
    Returns the plumes that belong to no look: they were seen near the site in a pass
    that has no look at the site itself.
    """
    without_look = []
    for plume in plumes:
        same_pass = [
            look for look in looks
            if abs(look["started_at"] - plume["observed_at"]) <= SAME_PASS
        ]
        if same_pass:
            nearest = min(same_pass, key=lambda look: abs(look["started_at"] - plume["observed_at"]))
            nearest["plumes_within_radius"] += 1
        else:
            without_look.append(plume)
    return without_look
