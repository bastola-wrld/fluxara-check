"""The command line: fluxara-check."""
import argparse
import importlib.metadata
import pathlib
import sys
import time
from datetime import UTC, datetime
from xml.etree import ElementTree

import numpy
import rasterio
import requests

from fluxara_check import __version__, mbmp, methane, pictures, rate, report, wind
from fluxara_check.cdse import Copernicus, FetchError, LoginError, Patient, read_env
from fluxara_check.coverage import check_emit_record, check_emit_scenes, check_s2_images
from fluxara_check.emit import (
    NASA_SEARCH_URL,
    PAGE_SIZE,
    PRODUCT,
    VERSION,
    find_plumes,
    search_params,
)
from fluxara_check.emit_scenes import (
    SCENE_PRODUCT,
    SCENE_VERSIONS,
    SEARCH_MARGIN_KM,
    find_looks,
    link_plumes,
)
from fluxara_check.judge import (
    CENTRE_HALF,
    CLOUD_LIMIT,
    WATER_LIMIT,
    judge,
    pass_verdict,
)
from fluxara_check.runs import code_version, start_run, write_run_record
from fluxara_check.sentinel2 import (
    CATALOGUE_URL,
    COLLECTION,
    PAGE_LIMIT,
    SEARCH_RADIUS_KM,
    CatalogueError,
    find_images,
    find_l2a,
    https_address,
)
from fluxara_check.sites import SiteListError, read_sites
from fluxara_check.squares import HALF_PIXELS, cut_square, read_tile_metadata
from fluxara_check.tables import file_sha256, write_table

RECORD_NOTE = (
    "EMIT record: on how many of the days you asked about NASA's EMIT plume list could\n"
    "hold an observation. It does not say that EMIT looked at the site on those days,\n"
    "and it never means that there was no leak."
)
EMIT_NOTE = (
    "Read this with care.\n"
    "EMIT looked: NASA holds a scene whose outline contains the site. Where only version 002\n"
    "of NASA's data knows a scene, its outline may be too wide and the site may lie outside\n"
    "the picture. The newest scenes may not be in NASA's catalogue yet.\n"
    "Cloud may have hidden the site. Cloud cover is in emit_looks.csv as NASA reports it, and\n"
    "two versions of NASA's data can disagree, so it is not judged yet.\n"
    "NASA's plume list holds only plumes that EMIT saw and that NASA's reviewers confirmed.\n"
    "When EMIT looked and the list has no plume, a plume may still have been there: hidden\n"
    "by cloud, too small for EMIT, or not confirmed. When EMIT did not look, nothing is known.\n"
    "A plume near a site is an observation near that site. It does not say where the gas\n"
    "came from."
)
PLUME_COLUMNS = [
    "site_id",
    "granule_id",
    "observed_at",
    "distance_km",
    "plume_id",
    "cloud_cover_pct",
    "software_version",
    "metadata_url",
    "quicklook_url",
    "cmr_concept_id",
    "revision_date",
]
LOOK_COLUMNS = [
    "site_id",
    "started_at",
    "ended_at",
    "granule_v002",
    "granule_v003",
    "cloud_cover_v002",
    "cloud_cover_v003",
    "orbit",
    "scene",
    "solar_zenith",
    "plumes_within_radius",
    "quicklook_url",
]
S2_NOTE = (
    "Read this with care.\n"
    "An image: the catalogue of the Copernicus Data Space holds a Sentinel 2 tile (Level-1C)\n"
    "whose outline contains the site. Tiles overlap, so one pass can give several images of\n"
    "a site. A pass can also be recorded in strips, and a tile where two strips meet comes\n"
    "once for each strip. tile_products in s2_images.csv counts them.\n"
    "The time of an image is the moment the satellite began the recording. The site itself\n"
    "was seen later in that recording, which can be minutes later and on the next day.\n"
    "Cloud may have hidden the site. Cloud cover is in s2_images.csv as the catalogue reports\n"
    "it, for a whole tile of about 110 km by 110 km, so it is not judged yet.\n"
    "An image of a site is not a search for methane. Nothing here says that gas was there,\n"
    "or that it was not.\n"
    "The newest images may not be in the catalogue yet."
)
IMAGE_COLUMNS = [
    "site_id",
    "sensed_at",
    "platform",
    "relative_orbit",
    "tile",
    "cloud_cover_tile_pct",
    "sun_elevation_deg",
    "edge_km",
    "tile_products",
    "product_id",
    "datastrip_id",
    "processing_version",
    "processed_at",
]


FETCH_NOTE = (
    "Read this with care.\n"
    "A square is 4 km by 4 km of bands 11 and 12 around the site, cut from a Sentinel 2 image\n"
    "(Level-1C). The whole bands were downloaded and then thrown away. Only the squares are kept.\n"
    "seen_at is the moment the satellite saw the tile, from the tile's own metadata.\n"
    "Pixels with the value 0 hold no data: the site may lie at the edge of the picture.\n"
    "The verdict comes from the Level-2A scene classes in the middle 1 km around the site:\n"
    "usable, cloud, water or no data. A pass gets the worst verdict of its squares. The scene\n"
    "classes are ESA's own guess and two tiles of one pass can disagree, so look at a square\n"
    "before you trust a verdict near a limit.\n"
    "A usable square is compared with the middle value of up to three usable earlier passes of\n"
    "the same tile and orbit in the site's period (MBMP, Varon et al. 2021). A dark patch is band\n"
    "12 darker than band 11 predicts and darker than on the earlier passes, where band 11 stayed\n"
    "the same, also under the patch as a whole. Cloud, shadow and 100 m around them are left out.\n"
    "Methane does that, and so can other things. A hot spot is a pixel brighter in band 12 than\n"
    "in band 11, as a flame can be. Both are observations near the site. Neither names a source."
)
SQUARE_COLUMNS = [
    "site_id",
    "sensed_at",
    "seen_at",
    "platform",
    "tile",
    "product_id",
    "cloudy_pixels_pct",
    "degraded_data_pct",
    "sun_zenith",
    "view_zenith",
    "angle_problem",
    "site_row",
    "site_col",
    "b11_file",
    "b11_sha256",
    "b11_zero_pixels",
    "b12_file",
    "b12_sha256",
    "b12_zero_pixels",
    "l2a_product_id",
    "scl_file",
    "verdict",
    "clear_pct",
    "cloud_pct",
    "water_pct",
    "other_pct",
    "no_data_pixels",
    "problem",
    "judge_problem",
    "reference_product_id",
    "reference_sensed_at",
    "reference_tries",
    "reference_b11_file",
    "reference_b12_file",
    "reference_scl_file",
    "references",
    "reference_days",
    "cloudy_reference_days",
    "comparison",
    "kept_pct",
    "noise",
    "b11_noise",
    "dark_pixels",
    "bright_patch_pixels",
    "patch_pixels",
    "patch_strength",
    "patch_lowest",
    "patch_distance_m",
    "patch_b11_change",
    "moved_patch_pixels",
    "hot_pixels_target",
    "hot_pixels_reference",
    "hot_nearest_m",
    "mbmp_file",
    "patch_file",
    "compare_problem",
]
JUDGED = ("l2a_product_id", "scl_file", "verdict", "clear_pct", "cloud_pct", "water_pct", "other_pct", "no_data_pixels", "judge_problem")
# At most this many earlier images of the same tile and orbit are judged when looking for a
# reference. Judging costs a small scene class file of about 37 kB each.
MOST_REFERENCE_TRIES = 6
# An earlier pass is passed over as a reference when, with it, less than mbmp.FEWEST_KEPT of the
# square would be clear ground, 100 m from cloud or shadow, in the pass and all its references
# (D-056). On 23 Dec 2026 at Casa Grande the pass of 3 Nov 2022 was 42 percent cloud or shadow,
# and as a reference it left only 36.9 percent clear ground for the clear passes of 8, 13 and
# 18 Nov, which were then not compared.
# A pass is compared with the middle value of up to this many usable earlier passes of the same
# tile and orbit (D-052). On 23 Dec 2026, over the Stanford test site, the newest earlier pass of
# 29 Oct 2021 was 19 Oct, the day of the release of 7.18 t/h: against it alone the old plume
# showed as a bright patch of 28 pixels at the site, against the middle of three as 4.
MEDIAN_OF = 3
CAN_FAIL = (FetchError, requests.RequestException, rasterio.errors.RasterioError, ElementTree.ParseError, ValueError)


def utc_now():
    return datetime.now(UTC)


def print_table(rows, out):
    """Print rows of text in columns. Every column is as wide as its widest cell."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    for row in rows:
        cells = [row[i].ljust(widths[i]) for i in range(len(widths))]
        print("  ".join([*cells, row[-1]]).rstrip(), file=out)


def record_text(check, site):
    return f"{check.answer} ({check.days_in_record} of {site.days} days)"


def count_text(number, word, many=None):
    """1 day, 2 days, 0 days. Give many when the word for several is not the word plus s."""
    return f"{number} {word}" if number == 1 else f"{number} {many or word + 's'}"


def days_text(moments):
    """The days of some moments as short text, oldest first, each day once."""
    days = sorted({str(moment.date()) for moment in moments})
    if len(days) > 8:
        return ", ".join(days[:8]) + f" and {len(days) - 8} more"
    return ", ".join(days)


def as_record(check, site):
    return {
        "answer": check.answer,
        "days_in_record": check.days_in_record,
        "days_asked": site.days,
        "reason": check.reason,
    }


def show_sites(path, out):
    """Print one line for each site: what was asked, and what the EMIT record can cover."""
    sites = read_sites(path)
    rows = [("site_id", "latitude", "longitude", "start", "end", "days", "EMIT record", "why")]
    for site in sites:
        check = check_emit_record(site)
        rows.append((
            site.site_id,
            f"{site.latitude:.4f}",
            f"{site.longitude:.4f}",
            str(site.start),
            str(site.end),
            str(site.days),
            record_text(check, site),
            check.reason,
        ))
    print_table(rows, out)
    print(file=out)
    print(f"{len(sites)} sites read from {path}", file=out)
    print(RECORD_NOTE, file=out)


def describe(site, radius_km, list_check, scene_check, plumes, looks, without_look):
    """The lines printed for one site: when EMIT looked and what NASA's plume list holds."""
    lines = [f"{site.site_id}: {site.start} to {site.end}, {count_text(site.days, 'day')}"]

    if scene_check.days_in_record:
        days = {look["started_at"].date() for look in looks}
        text = f"  EMIT looked on {count_text(len(days), 'day')}"
        if looks:
            text += f": {days_text(look['started_at'] for look in looks)}"
        if scene_check.answer == "part":
            text += f" (it could look on {scene_check.days_in_record} of the {site.days} days: {scene_check.reason})"
    else:
        text = f"  EMIT could not look: {scene_check.reason}"
    lines.append(text)

    sure = {look["started_at"].date() for look in looks if look["granule_v003"]}
    less_sure = [look["started_at"] for look in looks if look["started_at"].date() not in sure]
    if less_sure:
        lines.append(
            f"  Note: on {len({moment.date() for moment in less_sure})} of these days only version 002"
            f" knows the scene, and its outline may be too wide: {days_text(less_sure)}"
        )

    if not list_check.days_in_record:
        text = f"  NASA's plume list: not searched ({list_check.reason})"
    else:
        if plumes:
            on_days = days_text(plume["observed_at"] for plume in plumes)
            text = f"  NASA's plume list: {count_text(len(plumes), 'plume')} within {radius_km:g} km, on {on_days}"
        else:
            text = f"  NASA's plume list: no plume within {radius_km:g} km"
        if list_check.answer == "part":
            text += f" (the list covers {list_check.days_in_record} of the {site.days} days: {list_check.reason})"
    lines.append(text)

    if without_look:
        verb = "was" if len(without_look) == 1 else "were"
        lines.append(
            f"  Note: {count_text(len(without_look), 'plume')} nearby {verb} seen in a pass that has no"
            " look at the site itself"
        )
    return lines


def run_emit(path, radius_km, out_dir, http, out, clock=utc_now):
    """
    For every site, ask NASA when EMIT looked at it and which plumes it reports nearby.
    Saves NASA's raw pages, two tables and a run record in a new run folder, and prints
    a short summary.
    """
    sites = read_sites(path)
    started = clock()
    run_dir = start_run(out_dir, started)

    plume_rows = []
    look_rows = []
    site_records = []
    screen = []
    for number, site in enumerate(sites, start=1):
        list_check = check_emit_record(site)
        scene_check = check_emit_scenes(site, started.date())
        raw_dir = run_dir / "raw" / f"site_{number:04d}"
        record = {
            "number": number,
            "site_id": site.site_id,
            "latitude": site.latitude,
            "longitude": site.longitude,
            "elevation_m": site.elevation_m,
            "start": str(site.start),
            "end": str(site.end),
            "plume_list": as_record(list_check, site),
            "scenes": as_record(scene_check, site),
            "plume_search": None,
            "look_search": None,
            "raw_pages": str(raw_dir.relative_to(run_dir)),
        }
        plumes, looks, without_look = [], [], []
        if list_check.days_in_record:
            plumes, counts = find_plumes(http, site, radius_km, raw_dir / "emit_plumes")
            record["plume_search"] = {**counts, "asked": search_params(site, radius_km)}
        if scene_check.days_in_record:
            looks, counts = find_looks(http, site, raw_dir / "emit_scenes")
            without_look = link_plumes(looks, plumes)
            record["look_search"] = {**counts, "plumes_without_a_look": len(without_look)}

        plume_rows += [{"site_id": site.site_id, **plume} for plume in plumes]
        look_rows += [{"site_id": site.site_id, **look} for look in looks]
        site_records.append(record)
        screen += describe(site, radius_km, list_check, scene_check, plumes, looks, without_look)

    plume_path = run_dir / "emit_plumes.csv"
    look_path = run_dir / "emit_looks.csv"
    plume_hash = write_table(
        plume_rows, PLUME_COLUMNS, plume_path, sort_by=["site_id", "observed_at", "granule_id"]
    )
    look_hash = write_table(look_rows, LOOK_COLUMNS, look_path, sort_by=["site_id", "started_at"])
    record_path = write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "emit",
        "code": code_version(),
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_list": {"path": str(path), "sha256": file_sha256(path), "sites": len(sites)},
        "emit": {
            "search_url": NASA_SEARCH_URL,
            "page_size": PAGE_SIZE,
            "plume_product": PRODUCT,
            "plume_version": VERSION,
            "radius_km": radius_km,
            "scene_product": SCENE_PRODUCT,
            "scene_versions": list(SCENE_VERSIONS),
            "scene_search_km": SEARCH_MARGIN_KM,
        },
        "sites": site_records,
        "tables": {
            "plumes": {"file": plume_path.name, "sha256": plume_hash, "rows": len(plume_rows)},
            "looks": {"file": look_path.name, "sha256": look_hash, "rows": len(look_rows)},
        },
    })

    for line in screen:
        print(line, file=out)
    print(file=out)
    results = [
        ("Plumes:", plume_path),
        ("", f"sha256 {plume_hash}"),
        ("Looks:", look_path),
        ("", f"sha256 {look_hash}"),
        ("Run record:", record_path),
    ]
    for label, value in results:
        print(f"{label:<11} {value}", file=out)
    print(file=out)
    print(EMIT_NOTE, file=out)


def describe_images(site, check, images, unread):
    """The lines printed for one site: the days on which Sentinel 2 took an image of it."""
    lines = [f"{site.site_id}: {site.start} to {site.end}, {count_text(site.days, 'day')}"]
    if not check.days_in_record:
        lines.append(f"  Sentinel 2 has no image: {check.reason}")
        return lines

    moments = [image["sensed_at"] for image in images]
    if images:
        passes = {(image["platform"], image["sensed_at"]) for image in images}
        days = {moment.date() for moment in moments}
        text = (
            f"  Sentinel 2 took images on {count_text(len(days), 'day')},"
            f" in {count_text(len(passes), 'pass', 'passes')}: {days_text(moments)}"
        )
    elif unread:
        text = "  Sentinel 2: no image could be read from the catalogue's answer"
    else:
        text = "  Sentinel 2: the catalogue holds no image of the site"
    if check.answer == "part":
        text += f" (it could take images on {check.days_in_record} of the {site.days} days: {check.reason})"
    lines.append(text)

    if images:
        tiles = sorted({image["tile"] for image in images})
        lines.append(
            f"  In the catalogue: {count_text(len(images), 'image')} in"
            f" {count_text(len(tiles), 'tile')} ({', '.join(tiles)})"
        )
    several = [image for image in images if image["tile_products"] > 1]
    if several:
        passes = {(image["platform"], image["sensed_at"]) for image in several}
        lines.append(
            f"  Note: in {count_text(len(passes), 'pass', 'passes')} the same tile comes more than"
            f" once: {days_text(image['sensed_at'] for image in several)}"
        )
    if unread:
        lines.append(
            f"  Note: {count_text(unread, 'entry', 'entries')} of the catalogue could not be"
            " read, so more images may exist"
        )
    return lines


def run_s2(path, out_dir, http, out, clock=utc_now, sleep=time.sleep):
    """
    For every site, ask the Copernicus catalogue which Sentinel 2 images it holds.
    Saves the catalogue's raw pages, one table and a run record in a new run folder, and
    prints a short summary.
    """
    sites = read_sites(path)
    http = Patient(http, sleep)
    started = clock()
    today = started.date()
    run_dir = start_run(out_dir, started)

    image_rows = []
    site_records = []
    screen = []
    for number, site in enumerate(sites, start=1):
        check = check_s2_images(site, today)
        raw_dir = run_dir / "raw" / f"site_{number:04d}"
        record = {
            "number": number,
            "site_id": site.site_id,
            "latitude": site.latitude,
            "longitude": site.longitude,
            "start": str(site.start),
            "end": str(site.end),
            "images": as_record(check, site),
            "image_search": None,
            "raw_pages": str(raw_dir.relative_to(run_dir)),
        }
        images, unread = [], 0
        if check.days_in_record:
            images, counts = find_images(http, site, today, raw_dir / "s2_images")
            unread = len(counts["skipped"])
            record["image_search"] = counts

        image_rows += [{"site_id": site.site_id, **image} for image in images]
        site_records.append(record)
        screen += describe_images(site, check, images, unread)

    image_path = run_dir / "s2_images.csv"
    image_hash = write_table(
        image_rows, IMAGE_COLUMNS, image_path,
        sort_by=["site_id", "sensed_at", "platform", "tile", "product_id"],
    )
    record_path = write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "s2",
        "code": code_version(),
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_list": {"path": str(path), "sha256": file_sha256(path), "sites": len(sites)},
        "s2": {
            "catalogue_url": CATALOGUE_URL,
            "collection": COLLECTION,
            "page_limit": PAGE_LIMIT,
            "search_radius_km": SEARCH_RADIUS_KM,
        },
        "sites": site_records,
        "tables": {
            "images": {"file": image_path.name, "sha256": image_hash, "rows": len(image_rows)},
        },
    })

    for line in screen:
        print(line, file=out)
    print(file=out)
    results = [
        ("Images:", image_path),
        ("", f"sha256 {image_hash}"),
        ("Run record:", record_path),
    ]
    for label, value in results:
        print(f"{label:<11} {value}", file=out)
    print(file=out)
    print(S2_NOTE, file=out)


def choose(images, newest, limit):
    """The images to fetch, newest first: every image of the newest pass, or the newest ones."""
    ordered = sorted(images, key=lambda image: (image["sensed_at"], image["product_id"]), reverse=True)
    if newest and ordered:
        last = (ordered[0]["platform"], ordered[0]["sensed_at"])
        ordered = [image for image in ordered if (image["platform"], image["sensed_at"]) == last]
    return ordered[:limit]


def judge_one(http, copernicus, site, image, square_dir, raw_dir, row):
    """Find the Level-2A image of a square, cut the same square of its scene classes and judge it."""
    try:
        found = find_l2a(http, site, image, raw_dir / image["product_id"])
        if not found or len(found) > 1:
            row["judge_problem"] = f"{len(found)} Level-2A images match this square"
            return
        address = https_address((found[0].get("assets") or {}).get("SCL_20m"))
        if not address:
            row["judge_problem"] = "the Level-2A image gives no https address for its scene classes"
            return
        name = f"{image['product_id']}_SCL.tif"
        cut_square(copernicus.get(address), site.latitude, site.longitude, square_dir / name)
        with rasterio.open(square_dir / name) as square:
            row.update(judge(square.read(1)))
        row["l2a_product_id"] = found[0].get("id")
        row["scl_file"] = f"{square_dir.name}/{name}"
    except (CatalogueError, *CAN_FAIL) as error:
        row["judge_problem"] = f"{type(error).__name__}: {error}"[:300]


def pass_lines(rows):
    """One line for each pass, newest first: its verdict and the shares behind it."""
    lines = []
    passes = sorted({(row["sensed_at"], row["platform"]) for row in rows}, reverse=True)
    for moment, platform in passes:
        squares = [row for row in rows if (row["sensed_at"], row["platform"]) == (moment, platform)]
        verdict = pass_verdict([row["verdict"] or "not judged" for row in squares])
        judged = [row for row in squares if row["verdict"] in ("usable", "water", "cloud")]
        text = f"    {moment:%Y-%m-%d %H:%M} {platform}: {verdict}"
        if judged:
            share = "water_pct" if verdict == "water" else "cloud_pct" if verdict == "cloud" else "clear_pct"
            low, high = min(row[share] for row in judged), max(row[share] for row in judged)
            word = share.removesuffix("_pct")
            spread = f"{low:g}" if low == high else f"{low:g} to {high:g}"
            text += f" ({word} {spread} percent in the middle 1 km, {count_text(len(squares), 'square')})"
        lines.append(text)
    return lines


def fetch_one(copernicus, site, image, square_dir):
    """Fetch one image's metadata and two bands and cut the squares. Returns one table row."""
    row = {name: None for name in SQUARE_COLUMNS}
    row.update({key: image[key] for key in ("sensed_at", "platform", "tile", "product_id")})
    row["site_id"] = site.site_id
    files = image["files"]
    if not all(files.values()):
        row["problem"] = "the catalogue gives no https address for every file"
        return row
    try:
        metadata = copernicus.get(files["metadata"])
        facts = read_tile_metadata(metadata)
        row.update({key: facts[key] for key in ("seen_at", "cloudy_pixels_pct", "degraded_data_pct")})
        for band in ("B11", "B12"):
            name = f"{image['product_id']}_{band}.tif"
            square = cut_square(copernicus.get(files[band]), site.latitude, site.longitude, square_dir / name)
            key = band.lower()
            row[f"{key}_file"] = f"{square_dir.name}/{name}"
            row[f"{key}_sha256"] = square["sha256"]
            row[f"{key}_zero_pixels"] = square["zero_pixels"]
            row["site_row"], row["site_col"] = square["row"], square["col"]
        try:
            sun, view = methane.read_angles(metadata, square["x"], square["y"])
            row["sun_zenith"], row["view_zenith"] = round(sun, 3), round(view, 3)
        except methane.TableError as error:
            row["angle_problem"] = str(error)[:300]
    except CAN_FAIL as error:
        row["problem"] = f"{type(error).__name__}: {error}"[:300]
    return row


def earlier_images(images, image):
    """The earlier images of the same tile and orbit, newest first, at most MOST_REFERENCE_TRIES."""
    same = [
        other for other in images
        if other["tile"] == image["tile"] and other["relative_orbit"] == image["relative_orbit"]
        and other["sensed_at"] < image["sensed_at"]
    ]
    return sorted(same, key=lambda other: (other["sensed_at"], other["product_id"]), reverse=True)[:MOST_REFERENCE_TRIES]


def reference_row(http, copernicus, site, image, known, square_dir, raw_dir):
    """Judge an earlier image and, only when it is usable, fetch its bands. Each image once."""
    if image["product_id"] in known:
        return known[image["product_id"]]
    judged = {name: None for name in SQUARE_COLUMNS}
    judge_one(http, copernicus, site, image, square_dir, raw_dir, judged)
    row = judged
    if judged["verdict"] == "usable":
        row = fetch_one(copernicus, site, image, square_dir)
        row.update({key: judged[key] for key in JUDGED})
    known[image["product_id"]] = row
    return row


def read_square(square_dir, row, prefix=""):
    """Bands 11 and 12 and the scene classes of a square, from the files a row names."""
    parts = {}
    for key in ("b11", "b12", "scl"):
        with rasterio.open(square_dir.parent / row[f"{prefix}{key}_file"]) as square:
            parts[key] = square.read(1)
            profile = square.profile
    return parts, profile


def compare_one(http, copernicus, site, image, row, images, known, square_dir, raw_dir):
    """
    Compare a usable square with the middle value of up to MEDIAN_OF usable earlier squares of
    the same tile and orbit, the newest first. The reference columns name the newest of them.
    An earlier square that would leave too little clear ground is passed over and named.
    """
    row["comparison"] = "not compared"
    if row["verdict"] not in ("usable",):
        row["compare_problem"] = f"the square is {row['verdict']}"
        return
    candidates = earlier_images(images, image)
    if not candidates:
        row["compare_problem"] = "no earlier image of the same tile and orbit in the period"
        return
    try:
        clear = mbmp.clear_ground(read_square(square_dir, row)[0]["scl"])
    except rasterio.errors.RasterioError as error:
        row["compare_problem"] = f"{type(error).__name__}: {error}"[:300]
        return
    choosy = clear.mean() >= mbmp.FEWEST_KEPT  # a pass too cloudy itself is compared as it is, and says so
    chosen, cloudy = [], []
    for tries, other in enumerate(candidates, start=1):
        found = reference_row(http, copernicus, site, other, known, square_dir, raw_dir)
        if found["verdict"] not in ("usable",) or found["problem"]:
            continue
        both = clear & mbmp.clear_ground(read_square(square_dir, found)[0]["scl"])
        if choosy and both.mean() < mbmp.FEWEST_KEPT:
            cloudy.append(f"{found['sensed_at']:%Y-%m-%d}")
            continue
        clear = both
        chosen.append(found)
        if len(chosen) == MEDIAN_OF:
            break
    row["reference_tries"] = tries
    row["cloudy_reference_days"] = ";".join(cloudy) or None
    if not chosen:
        row["compare_problem"] = f"none of the {count_text(tries, 'earlier image')} of the same tile and orbit is usable"
        return
    reference = chosen[0]
    row["reference_product_id"] = reference["product_id"]
    row["reference_sensed_at"] = reference["sensed_at"]
    for key in ("b11", "b12", "scl"):
        row[f"reference_{key}_file"] = reference[f"{key}_file"]
    row["references"] = len(chosen)
    row["reference_days"] = ";".join(f"{found['sensed_at']:%Y-%m-%d}" for found in chosen)
    try:
        target, profile = read_square(square_dir, row)
        earlier = [read_square(square_dir, found)[0] for found in chosen]
        facts = mbmp.compare(target, earlier, HALF_PIXELS, HALF_PIXELS)
    except (rasterio.errors.RasterioError, ValueError) as error:
        row["compare_problem"] = f"{type(error).__name__}: {error}"[:300]
        return
    picture = facts.pop("picture")
    mask = facts.pop("patch_mask")
    row.update(facts)
    if row["noise"] is not None:
        name = f"{image['product_id']}_MBMP.tif"
        profile = {key: profile[key] for key in ("driver", "width", "height", "count", "crs", "transform")}
        profile.update(dtype="float32", nodata=float("nan"), compress="deflate")
        with rasterio.open(square_dir / name, "w", **profile) as square:
            square.write(picture.astype("float32"), 1)
        row["mbmp_file"] = f"{square_dir.name}/{name}"
    if mask is not None:
        # the pixels of the dark patch near the site, 1 inside and 0 outside, for its methane (D-066)
        name = f"{image['product_id']}_PATCH.tif"
        profile.update(dtype="uint8", nodata=None)
        with rasterio.open(square_dir / name, "w", **profile) as square:
            square.write(mask.astype("uint8"), 1)
        row["patch_file"] = f"{square_dir.name}/{name}"


def against_text(days):
    """The earlier days a pass was compared with: one day, or the middle value of several."""
    days = days.split(";")
    if len(days) == 1:
        return days[0]
    return f"the middle of {', '.join(days[:-1])} and {days[-1]}"


def compare_lines(rows):
    """One line for each square that was looked at for a comparison, newest first."""
    lines = []
    for row in sorted(rows, key=lambda row: (row["sensed_at"], row["tile"]), reverse=True):
        if row["comparison"] is None or row["verdict"] not in ("usable",):
            continue
        text = f"    {row['sensed_at']:%Y-%m-%d} {row['tile']}"
        if row["reference_days"]:
            text += f" against {against_text(row['reference_days'])}"
        text += f": {row['comparison']}"
        if row["comparison"] == "dark patch near the site":
            text += (
                f" ({row['patch_pixels']} pixels, {row['patch_distance_m']} m from the site,"
                f" strength {row['patch_strength']:g}, noise {row['noise']:g})"
            )
        elif row["comparison"] == "no dark patch near the site":
            text += f" (noise {row['noise']:g})"
        else:
            text += f" ({row['compare_problem']})"
        lines.append(text)
        if row["moved_patch_pixels"]:
            lines.append(f"      a dark patch of {row['moved_patch_pixels']} pixels where band 11 changed too, not counted")
        if row["cloudy_reference_days"]:
            lines.append(f"      passed over as too cloudy: {row['cloudy_reference_days'].replace(';', ', ')}")
        earlier = "the earlier passes" if (row["references"] or 1) > 1 else "the earlier pass"
        hot = [(row["hot_pixels_target"] or 0, "this pass"), (row["hot_pixels_reference"] or 0, earlier)]
        hot = [f"{count_text(number, 'hot spot pixel')} on {which}" for number, which in hot if number]
        if hot:
            lines.append(f"      {' and '.join(hot)}, nearest {row['hot_nearest_m']} m from the site, left out")
    return lines


def run_fetch(path, newest, limit, out_dir, http, out, clock=utc_now, sleep=time.sleep, env_path=".env"):
    """
    For every site, find the newest Sentinel 2 images, download bands 11 and 12 with the
    login in .env, cut the square around the site and keep only the squares.
    """
    sites = read_sites(path)
    copernicus = Copernicus(http, read_env(env_path), clock, sleep)
    http = Patient(http, sleep)  # the catalogue: no login, asked again when busy
    started = clock()
    today = started.date()
    run_dir = start_run(out_dir, started)

    rows = []
    site_records = []
    screen = []
    for number, site in enumerate(sites, start=1):
        check = check_s2_images(site, today)
        record = {"number": number, "site_id": site.site_id, "images": as_record(check, site)}
        screen.append(f"{site.site_id}: {site.start} to {site.end}, {count_text(site.days, 'day')}")
        if not check.days_in_record:
            screen.append(f"  Sentinel 2 has no image: {check.reason}")
            site_records.append(record)
            continue
        images, counts = find_images(http, site, today, run_dir / "raw" / f"site_{number:04d}" / "s2_images")
        chosen = choose(images, newest, limit)
        square_dir = run_dir / "squares" / f"site_{number:04d}"
        site_rows = [fetch_one(copernicus, site, image, square_dir) for image in chosen]
        for image, row in zip(chosen, site_rows, strict=True):
            if row["problem"]:
                row["verdict"] = "not judged"
            else:
                judge_one(http, copernicus, site, image, square_dir, run_dir / "raw" / f"site_{number:04d}" / "l2a", row)
                row["verdict"] = row["verdict"] or "not judged"
        known = {image["product_id"]: row for image, row in zip(chosen, site_rows, strict=True)}
        for image, row in zip(chosen, site_rows, strict=True):
            compare_one(http, copernicus, site, image, row, images, known, square_dir, run_dir / "raw" / f"site_{number:04d}" / "l2a")
        rows += site_rows
        failed = [row for row in site_rows if row["problem"]]
        record.update({"image_search": counts, "chosen": len(chosen), "failed": len(failed)})
        site_records.append(record)

        if not chosen:
            screen.append("  Sentinel 2: the catalogue holds no image of the site")
            continue
        done = [row for row in site_rows if not row["problem"]]
        screen.append(
            f"  Squares cut from {len(done)} of {count_text(len(images), 'image')} in the catalogue:"
            f" {days_text(row['sensed_at'] for row in done) or 'none'}"
        )
        gaps = [(row["seen_at"] - row["sensed_at"]).total_seconds() / 60 for row in done if row["seen_at"]]
        if gaps:
            screen.append(f"  Seen {min(gaps):.1f} to {max(gaps):.1f} minutes after the recording started")
        if failed:
            screen.append(f"  Note: {count_text(len(failed), 'image')} could not be fetched: {failed[0]['problem']}")
        usable = sum(1 for line in pass_lines(site_rows) if ": usable" in line)
        passes = len({(row["sensed_at"], row["platform"]) for row in site_rows})
        screen.append(f"  Usable passes: {usable} of {passes}")
        screen += pass_lines(site_rows)
        unjudged = [row for row in site_rows if row["judge_problem"]]
        if unjudged:
            screen.append(f"  Note: {count_text(len(unjudged), 'square')} not judged: {unjudged[0]['judge_problem']}")
        compared = compare_lines(site_rows)
        if compared:
            screen.append("  Compared with an earlier pass of the same tile and orbit:")
            screen += compared

    table = run_dir / "s2_squares.csv"
    table_hash = write_table(rows, SQUARE_COLUMNS, table, sort_by=["site_id", "sensed_at", "tile", "product_id"])
    record_path = write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "fetch",
        "code": code_version(),
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_list": {"path": str(path), "sha256": file_sha256(path), "sites": len(sites)},
        "fetch": {
            "catalogue_url": CATALOGUE_URL,
            "collection": COLLECTION,
            "newest_pass_only": newest,
            "most_images_per_site": limit,
            "square_pixels": 2 * HALF_PIXELS,
            "judged_from": "Level-2A scene classes (SCL) in the middle of the square",
            "judged_pixels": 2 * CENTRE_HALF,
            "cloud_limit": CLOUD_LIMIT,
            "water_limit": WATER_LIMIT,
            "compared_with": "the middle value of up to median_of usable earlier images of the same tile and orbit in the period",
            "comparison_method": "MBMP after Varon et al. 2021, doi:10.5194/amt-14-2771-2021",
            "median_of": MEDIAN_OF,
            "most_reference_tries": MOST_REFERENCE_TRIES,
            "kept_classes": list(mbmp.KEEP),
            "hot_ratio": mbmp.HOT_RATIO,
            "hot_factor": mbmp.HOT_FACTOR,
            "hot_grow_pixels": mbmp.HOT_GROW,
            "dark_sigmas": mbmp.DARK_SIGMAS,
            "b11_sigmas": mbmp.B11_SIGMAS,
            "b11_patch_noises": mbmp.B11_PATCH_NOISES,
            "cloud_classes": list(mbmp.CLOUDY),
            "cloud_gap_pixels": mbmp.CLOUD_GAP,
            "cloudy_references_passed_over": True,
            "angles_and_patch_kept": True,
            "smallest_patch_pixels": mbmp.SMALLEST_PATCH,
            "near_m": mbmp.NEAR_M,
            "fewest_kept": mbmp.FEWEST_KEPT,
            "logins": copernicus.logins,
            "retries": copernicus.retries,
            "catalogue_retries": http.retries,
        },
        "sites": site_records,
        "tables": {"squares": {"file": table.name, "sha256": table_hash, "rows": len(rows)}},
    })

    for line in screen:
        print(line, file=out)
    print(file=out)
    results = [
        ("Squares:", run_dir / "squares"),
        ("Table:", table),
        ("", f"sha256 {table_hash}"),
        ("Run record:", record_path),
    ]
    for label, value in results:
        print(f"{label:<11} {value}", file=out)
    print(file=out)
    print(FETCH_NOTE, file=out)


def positive(text):
    """A whole number from 1 to 100."""
    if not text.isdigit() or not 1 <= int(text) <= 100:
        raise argparse.ArgumentTypeError("must be a whole number from 1 to 100")
    return int(text)


def radius(text):
    """The search radius in kilometres, from 0.1 to 50."""
    try:
        number = float(text)
    except ValueError:
        number = None
    if number is None or not 0.1 <= number <= 50:
        raise argparse.ArgumentTypeError("must be a number from 0.1 to 50")
    return number


def make_pictures(fetch, site_id):
    """
    The pictures of the squares the report shows, drawn from the squares the fetch run kept.
    Returns, by product id, the picture's file name or why there is none, and the pictures.
    """
    fetch_dir, record = fetch
    found, drawn = {}, {}
    for row in report.picture_rows(report.site_squares(fetch_dir, record, site_id)):
        name = report.picture_name(row)
        try:
            b12 = pictures.read_band(fetch_dir / "squares" / row["b12_file"])
            comparison = pictures.read_band(fetch_dir / "squares" / row["mbmp_file"])
            drawn[name] = pictures.square_picture(b12, comparison, float(row["noise"]))
            found[row["product_id"]] = (name, None)
        except (rasterio.errors.RasterioError, ValueError) as error:
            found[row["product_id"]] = (None, f"{type(error).__name__}: {error}"[:200])
    return found, drawn


def patch_amount(fetch_dir, row, height_m, table):
    """
    The methane that would explain a dark patch: the table's amount in each patch pixel, for the
    pass's satellite, its sun and view angles at the site and the ground height, added up in kg
    (D-066). Returns the facts, or raises ValueError with why there are none.
    """
    if not row["patch_file"]:
        raise ValueError("the fetch run kept no mask of the patch")
    if not (row["sun_zenith"] and row["view_zenith"]):
        raise ValueError(f"the fetch run kept no sun and view angles ({row['angle_problem'] or 'no reason given'})")
    sun, view = float(row["sun_zenith"]), float(row["view_zenith"])
    amf = methane.air_mass(sun, view)
    comparison = pictures.read_band(fetch_dir / "squares" / row["mbmp_file"])
    mask = pictures.read_band(fetch_dir / "squares" / row["patch_file"]) > 0
    if not mask.any():
        raise ValueError("the mask of the patch is empty")
    grid = methane.methane_amount(comparison, row["platform"], height_m, amf, table)
    amounts = grid[mask]
    outside = int(numpy.isnan(amounts).sum())
    if outside == amounts.size:
        raise ValueError(
            f"no pixel of the patch is inside the table (air mass factor {amf:.2f}, ground {height_m:g} m,"
            " or darker than 10 mol/m2)"
        )
    scene_kg, scene_samples = rate.scene_spread(grid, mask)
    return {
        "kg": float(numpy.nansum(methane.pixel_kg(amounts))),
        "pixels": int(amounts.size),
        "outside_pixels": outside,
        "peak_mol_m2": float(numpy.nanmax(amounts)),
        "sun_zenith": sun,
        "view_zenith": view,
        "air_mass": amf,
        "platform": row["platform"],
        "scene_kg": scene_kg,
        "scene_samples": scene_samples,
    }


def make_amounts(fetch, site_id, height_m, table, table_problem):
    """
    For each pass with a dark patch, the methane that would explain it, or why there is none.
    Returns, by product id, (facts, None) or (None, the reason).
    """
    fetch_dir, record = fetch
    found = {}
    rows = [row for row in report.compared_rows(report.site_squares(fetch_dir, record, site_id)) if row["comparison"] == report.COMPARED[0]]
    for row in rows:
        if table is None:
            found[row["product_id"]] = (None, table_problem)
        elif not (record.get("fetch") or {}).get("angles_and_patch_kept"):
            found[row["product_id"]] = (None, "the fetch run was made by code older than step 14, which kept no angles or patch mask")
        else:
            try:
                found[row["product_id"]] = (patch_amount(fetch_dir, row, height_m, table), None)
            except (methane.TableError, rasterio.errors.RasterioError, ValueError) as error:
                found[row["product_id"]] = (None, str(error)[:300])
    return found


def make_rates(amounts, winds, wind_run_made):
    """
    For each dark patch, the rate that would explain it (D-073, D-074), or why there is none
    (D-075). Returns, by product id, (facts, None) or (None, the reason).
    """
    found = {}
    for product_id, (amount, _) in amounts.items():
        wind_facts, _why = winds.get(product_id, (None, None))
        if amount is None:
            found[product_id] = (None, "there is no amount of methane")
        elif not wind_run_made:
            found[product_id] = (None, "no wind run was made from this fetch run (fluxara-check wind)")
        elif wind_facts is None:
            found[product_id] = (None, "there is no wind for this pass")
        elif wind_facts["calm"]:
            found[product_id] = (None, f"the wind is below {wind.CALM_MS:g} m/s, too calm and too uncertain")
        else:
            try:
                found[product_id] = (rate.work_out(amount["kg"], amount["pixels"] - amount["outside_pixels"],
                                                   wind_facts["speed_ms"], amount.get("scene_kg")), None)
            except ValueError as error:
                found[product_id] = (None, str(error))
    return found


def run_report(site_id, out_dir, out, clock=utc_now):
    """
    Write report.md for one site in a new run folder, from the newest usable emit and fetch
    runs, with its pictures, and the same report as report.html, one page with the pictures in it.
    """
    started = clock()
    emit, fetch, skipped = report.choose_runs(pathlib.Path(out_dir) / "runs", site_id)
    code = code_version()
    found, drawn = make_pictures(fetch, site_id)
    table_dir = pathlib.Path(out_dir) / "methane"
    try:
        table, table_problem = methane.load_table(table_dir), None
    except methane.TableError as error:
        table, table_problem = None, str(error)
    height_m = report.site_record(emit[1], site_id).get("elevation_m")
    amounts = make_amounts(fetch, site_id, height_m if height_m is not None else 0.0, table, table_problem)
    winds_run, wind_skipped = report.choose_wind(pathlib.Path(out_dir) / "runs", site_id, fetch)
    skipped = skipped + wind_skipped
    winds = report.read_winds(winds_run) if winds_run else {}
    rates = make_rates(amounts, winds, winds_run is not None)
    text = report.build_report(site_id, emit, fetch, started, code, skipped, found, amounts, winds, winds_run, rates)
    run_dir = start_run(out_dir, started)
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    if drawn:
        (run_dir / "pictures").mkdir()
    for name, picture in drawn.items():
        pictures.write_png(run_dir / name, picture)
    page = run_dir / "report.html"
    page.write_text(report.to_html(text, {name: (run_dir / name).read_bytes() for name in drawn}), encoding="utf-8")
    inputs = [
        {"run": run_dir_in.name, "command": record["command"], "commit": record["code"]["commit"], "tables": record["tables"]}
        for run_dir_in, record in (emit, fetch) + ((winds_run,) if winds_run else ())
    ]
    write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "report",
        "code": code,
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_id": site_id,
        "inputs": inputs,
        "passed_over": [{"run": name, "command": command, "reason": why} for name, command, why in skipped],
        "report": {"file": "report.md", "sha256": file_sha256(path)},
        "page": {"file": "report.html", "sha256": file_sha256(page)},
        "pictures": [{"file": name, "sha256": file_sha256(run_dir / name)} for name in sorted(drawn)],
        "methane_table": (
            {"file": str(table_dir / "methane_table.npz"), "sha256": file_sha256(table_dir / "methane_table.npz")}
            if table is not None else None
        ),
        "rate": {
            "method": "Q = 3600 kg Ueff / L, L the square root of the patch area (Varon et al. 2018, Eq. 8 and 11)",
            "effective_wind": f"Ueff = {rate.ALPHA} U10 + {rate.BETA_MS} m/s (Varon et al. 2021, Eq. 8)",
            "wind_error_ms": rate.WIND_ERROR_MS,
            "formula_error": rate.MODEL_ERROR,
            "table_error": rate.TABLE_ERROR,
            "calm_below_ms": wind.CALM_MS,
        },
    })
    print(f"Report:     {path}", file=out)
    print(f"Page:       {page} ({count_text(len(drawn), 'picture')})", file=out)
    worked = sum(1 for facts, _ in amounts.values() if facts)
    if amounts:
        print(f"Methane:    worked out for {worked} of {count_text(len(amounts), 'dark patch', 'dark patches')}", file=out)
    if winds:
        given = sum(1 for facts, _ in winds.values() if facts)
        print(f"Wind:       given for {given} of {count_text(len(winds), 'dark patch', 'dark patches')}", file=out)
    if rates:
        made = sum(1 for facts, _ in rates.values() if facts)
        print(f"Rate:       worked out for {made} of {count_text(len(rates), 'dark patch', 'dark patches')}", file=out)
    made_from = f"emit run {emit[0].name} and fetch run {fetch[0].name}"
    if winds_run:
        made_from = f"emit run {emit[0].name}, fetch run {fetch[0].name} and wind run {winds_run[0].name}"
    print(f"Made from:  {made_from}", file=out)
    for name, command, why in skipped:
        print(f"Passed over {command} run {name}: {why}", file=out)
    print(f"Run record: {run_dir / 'run.json'}", file=out)


WIND_COLUMNS = [
    "site_id", "product_id", "sensed_at", "seen_at", "wind_moment", "platform", "tile", "latitude", "longitude",
    "u10_ms", "v10_ms", "speed_ms", "from_deg", "from_words", "calm", "surface_pressure_pa",
    "source", "expver", "hours", "grid_points", "era5_files", "era5_sha256", "asked_at", "problem",
]
WIND_NOTE = (
    "The wind is ERA5's 10 m wind (ECMWF, through the Copernicus Climate Data Store) at the four\n"
    "grid points around the site, weighted by distance, between the two hours around the pass.\n"
    "It is a weather model, not a measurement at the site. Below 2 m/s it is marked calm."
)


def package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def wind_row(client, site_id, latitude, longitude, row, folder, key, say=None):
    """The ERA5 wind at the site at one pass, as a row of wind.csv. A failure is kept as the problem."""
    found = dict.fromkeys(WIND_COLUMNS, "")
    found.update({
        "site_id": site_id, "product_id": row["product_id"], "sensed_at": row["sensed_at"], "platform": row["platform"],
        "tile": row["tile"], "latitude": latitude, "longitude": longitude, "seen_at": row.get("seen_at", ""),
    })
    try:
        # The tile's own sensing time, the moment the satellite saw the site, not the start of
        # the recording (D-076). On 19 Oct 2021 at Ehrenberg they were 18:24 and 18:14 UTC.
        moment = datetime.fromisoformat(row.get("seen_at") or row["sensed_at"])
        found["wind_moment"] = moment.isoformat()
        fields, files = wind.fetch_era5(client, latitude, longitude, moment, folder, say)
        at = wind.wind_at(fields, latitude, longitude, moment)
    except Exception as error:  # noqa: BLE001 - the CDS client raises many kinds; each is kept, never the key
        text = f"{type(error).__name__}: {error}"
        found["problem"] = (text.replace(key, "[key]") if key else text)[:300]
        return found
    found.update({
        "u10_ms": f"{at.u:.3f}", "v10_ms": f"{at.v:.3f}", "speed_ms": f"{at.speed:.3f}", "from_deg": f"{at.from_deg:.1f}",
        "from_words": wind.compass(at.from_deg), "calm": "yes" if at.calm else "no",
        "surface_pressure_pa": f"{at.surface_pressure_pa:.0f}", "source": at.version, "expver": ";".join(at.versions),
        "hours": ";".join(hour.isoformat() for hour in at.hours),
        "grid_points": ";".join(f"{lat:g} {lon:g} {weight:g}" for lat, lon, weight in at.points),
        "era5_files": ";".join(item["file"].relative_to(folder.parents[2]).as_posix() for item in files),
        "era5_sha256": ";".join(file_sha256(item["file"]) for item in files),
        "asked_at": ";".join(item["asked_at"] for item in files),
    })
    return found


def run_wind(site_id, out_dir, out, clock=utc_now, cds=None, env_path=".env"):
    """
    For each pass with a dark patch in the newest usable fetch run of a site, ask the CDS for
    the ERA5 wind at the site at the pass, and keep it in wind.csv in a new run folder.
    Returns 0, or 2 when the key is missing.
    """
    started = clock()
    emit, fetch, skipped = report.choose_runs(pathlib.Path(out_dir) / "runs", site_id)
    site = report.site_record(emit[1], site_id)
    fetch_dir, fetch_record = fetch
    rows = [row for row in report.compared_rows(report.site_squares(fetch_dir, fetch_record, site_id)) if row["comparison"] == report.COMPARED[0]]
    key = read_env(env_path).get("CDSAPI_KEY", "").strip()
    if rows and not key:
        print("No CDSAPI_KEY in .env. Add the key of your CDS account there in an editor, never in a chat.", file=sys.stderr)
        return 2
    client = (cds or wind.cds_client)(key) if rows else None
    run_dir = start_run(out_dir, started)
    print(f"{site_id}: {count_text(len(rows), 'dark patch', 'dark patches')} in fetch run {fetch_dir.name}", file=out, flush=True)

    def say(text):
        print(text, file=out, flush=True)

    found = []
    for number, row in enumerate(sorted(rows, key=lambda row: (row["sensed_at"], row["product_id"])), start=1):
        folder = run_dir / "raw" / "era5" / f"pass_{number:03d}"
        say(f"  {row['sensed_at'][:16]} {row['tile']}:")
        found.append(wind_row(client, site_id, site["latitude"], site["longitude"], row, folder, key, say))
    table = run_dir / "wind.csv"
    table_hash = write_table(found, WIND_COLUMNS, table, sort_by=["site_id", "sensed_at", "product_id"])
    record_path = write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "wind",
        "code": code_version(),
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_id": site_id,
        "sites": [{"site_id": site_id, "latitude": site["latitude"], "longitude": site["longitude"]}],
        "inputs": {
            "emit": {"run": emit[0].name},
            "fetch": {"run": fetch_dir.name, "squares_sha256": fetch_record["tables"]["squares"]["sha256"]},
        },
        "wind": {
            "service": wind.CDS_URL,
            "dataset": wind.DATASET,
            "dataset_doi": wind.ERA5_DOI,
            "paper": wind.ERA5_PAPER,
            "variables": wind.VARIABLES,
            "box_deg": wind.BOX_DEG,
            "in_space": "the four grid points around the site, weighted by distance in latitude and longitude",
            "in_time": "the two whole hours around the pass, weighted by time",
            "blended": "the east and north parts of the wind, then speed and direction",
            "calm_below_ms": wind.CALM_MS,
            "versions": wind.VERSIONS,
            "packages": {"cdsapi": package_version("cdsapi"), "netCDF4": package_version("netCDF4")},
        },
        "skipped_runs": [{"run": name, "command": command, "reason": why} for name, command, why in skipped],
        "tables": {"wind": {"file": table.name, "sha256": table_hash, "rows": len(found)}},
    })
    print("Winds:", file=out)
    for item in found:
        if item["problem"]:
            print(f"  {item['sensed_at'][:16]} {item['tile']}: no wind: {item['problem']}", file=out)
        else:
            calm = ", calm" if item["calm"] == "yes" else ""
            print(
                f"  {item['sensed_at'][:16]} {item['tile']}: {float(item['speed_ms']):.2f} m/s from {float(item['from_deg']):.0f}"
                f" degrees ({item['from_words']}{calm}), {item['source']}",
                file=out,
            )
    print(f"Wind table: {table}", file=out)
    print(f"            sha256 {table_hash}", file=out)
    print(f"Run record: {record_path}", file=out)
    print(file=out)
    print(WIND_NOTE, file=out)
    return 0


def run_methane_table(paths, out_dir, out, clock=utc_now, hapi=None):
    """
    Build the methane table on this computer from HITRAN and ESA's band responses, check it
    against Varon et al. 2021 and save it. Returns 0 when the check passed, 1 when it did not,
    and 2 when HAPI is missing.
    """
    if hapi is None:
        try:
            import hapi
        except ImportError:
            print("HAPI is missing. Run this command with: uv run --with hitran-api fluxara-check methane-table ...", file=sys.stderr)
            return 2
    started = clock()
    rows = methane.build(hapi, paths, out_dir, say=lambda line: print(line, file=out, flush=True), clock=clock)
    lines, passed = methane.check_lines(rows)
    for line in lines:
        print(line, file=out)
    minutes = (clock() - started).total_seconds() / 60
    print(f"Table saved in {pathlib.Path(out_dir) / 'methane_table.npz'} with its record methane_table.json ({minutes:.1f} min)", file=out)
    return 0 if passed else 1


def main(argv=None, http=None, clock=utc_now, sleep=time.sleep, env_path=".env", cds=None):
    """
    Run the command line. Returns 0 when all went well, 2 when the input is wrong and 1
    when NASA or the Copernicus catalogue could not be reached.
    """
    parser = argparse.ArgumentParser(
        prog="fluxara-check",
        description="What open satellites saw at a site, and what they could not have seen.",
    )
    parser.add_argument("--version", action="version", version=f"fluxara-check {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    sites = commands.add_parser(
        "sites", help="check a site list and show what the EMIT record can cover"
    )
    sites.add_argument("path", help="the site list, a CSV file")

    emit = commands.add_parser(
        "emit", help="ask NASA when EMIT looked at each site and which plumes it reports nearby"
    )
    emit.add_argument("path", help="the site list, a CSV file")
    emit.add_argument(
        "--radius-km", type=radius, default=5.0,
        help="how near a plume outline must be to count, in kilometres (default 5)",
    )
    emit.add_argument("--out", default="data", help="folder for the results (default data)")

    s2 = commands.add_parser(
        "s2", help="ask the Copernicus catalogue which Sentinel 2 images it holds of each site"
    )
    s2.add_argument("path", help="the site list, a CSV file")
    s2.add_argument("--out", default="data", help="folder for the results (default data)")

    fetch = commands.add_parser(
        "fetch", help="download the newest Sentinel 2 images of each site and keep the square around it"
    )
    fetch.add_argument("path", help="the site list, a CSV file")
    fetch.add_argument("--newest", action="store_true", help="only the images of the newest pass")
    fetch.add_argument(
        "--limit", type=positive, default=5, help="at most this many images per site, newest first (default 5)"
    )
    fetch.add_argument("--out", default="data", help="folder for the results (default data)")

    one_page = commands.add_parser("report", help="write a one page report for one site from earlier emit and fetch runs")
    one_page.add_argument("site_id", help="the site, as written in the site list")
    one_page.add_argument("--out", default="data", help="folder that holds the runs (default data)")

    winds = commands.add_parser("wind", help="ask the Climate Data Store for the ERA5 wind at each dark patch of one site")
    winds.add_argument("site_id", help="the site, as written in the site list")
    winds.add_argument("--out", default="data", help="folder that holds the runs (default data)")

    table = commands.add_parser(
        "methane-table", help="build the table that turns a darkening into methane, from HITRAN (needs hitran-api)"
    )
    table.add_argument(
        "--product-metadata", nargs="+", required=True,
        help="one product metadata file (MTD_MSIL1C.xml) for each satellite, for ESA's band responses",
    )
    table.add_argument("--out", default="data/methane", help="folder for the table and the HITRAN lines (default data/methane)")
    args = parser.parse_args(argv)

    try:
        if args.command == "sites":
            show_sites(args.path, sys.stdout)
        elif args.command == "report":
            run_report(args.site_id, args.out, sys.stdout, clock)
        elif args.command == "methane-table":
            return run_methane_table(args.product_metadata, args.out, sys.stdout, clock)
        elif args.command == "wind":
            return run_wind(args.site_id, args.out, sys.stdout, clock, cds, env_path)
        else:
            session = http if http is not None else requests.Session()
            if args.command == "emit":
                run_emit(args.path, args.radius_km, args.out, session, sys.stdout, clock)
            elif args.command == "s2":
                run_s2(args.path, args.out, session, sys.stdout, clock, sleep)
            else:
                run_fetch(args.path, args.newest, args.limit, args.out, session, sys.stdout, clock, sleep, env_path)
    except FileNotFoundError as error:
        print(f"No such file: {error.filename}", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print(f"{args.path} is not saved as UTF-8. In Excel, save it as CSV UTF-8.", file=sys.stderr)
        return 2
    except SiteListError as error:
        print(f"{args.path} has {len(error.problems)} problem(s):", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 2
    except methane.TableError as error:
        print(f"Cannot build the methane table: {error}", file=sys.stderr)
        return 2
    except report.ReportError as error:
        doing = "find the wind" if args.command == "wind" else "write a report"
        print(f"Cannot {doing} for {args.site_id}:", file=sys.stderr)
        for problem in error.problems:
            print(problem, file=sys.stderr)
        return 2
    except LoginError as error:
        print(f"Cannot log in: {error}.", file=sys.stderr)
        print("Put your Copernicus email and password in .env as CDSE_USERNAME and CDSE_PASSWORD.", file=sys.stderr)
        return 1
    except (requests.RequestException, CatalogueError) as error:
        service = "NASA's search service" if args.command == "emit" else "The Copernicus catalogue"
        print(f"{service} did not answer as expected: {error}", file=sys.stderr)
        print("Try again later. Pages already received are kept in the run folder.", file=sys.stderr)
        return 1
    return 0
