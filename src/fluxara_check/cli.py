"""The command line: fluxara-check."""
import argparse
import sys
from datetime import UTC, datetime

import requests

from fluxara_check import __version__
from fluxara_check.coverage import check_emit_record
from fluxara_check.emit import (
    NASA_SEARCH_URL,
    PAGE_SIZE,
    PRODUCT,
    VERSION,
    find_plumes,
    search_params,
)
from fluxara_check.runs import code_version, start_run, write_run_record
from fluxara_check.sites import SiteListError, read_sites
from fluxara_check.tables import file_sha256, write_table

RECORD_NOTE = (
    "EMIT record: on how many of the days you asked about NASA's EMIT plume list could\n"
    "hold an observation. It does not say that EMIT looked at the site on those days,\n"
    "and it never means that there was no leak."
)
PLUME_NOTE = (
    "Read this with care. NASA's list holds only plumes that EMIT saw and that NASA's\n"
    "reviewers confirmed. A site with no plume in the list was either not looked at,\n"
    "hidden by cloud, or had no plume large enough for EMIT. This step cannot tell these\n"
    "apart yet. A plume near a site is an observation near that site. It does not say\n"
    "where the gas came from."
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


def days_text(plumes):
    """The days on which plumes were seen, as short text."""
    days = sorted({str(plume["observed_at"].date()) for plume in plumes})
    if len(days) > 5:
        return ", ".join(days[:5]) + f" and {len(days) - 5} more days"
    return ", ".join(days)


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


def run_emit(path, radius_km, out_dir, http, out, clock=utc_now):
    """
    For every site, ask NASA which plumes it reports nearby. Saves NASA's raw pages, one
    table of plumes and a run record in a new run folder, and prints a short summary.
    """
    sites = read_sites(path)
    started = clock()
    run_dir = start_run(out_dir, started)

    table_rows = []
    site_records = []
    screen = [("site_id", "EMIT record", f"plumes within {radius_km:g} km", "seen on (UTC)")]
    for number, site in enumerate(sites, start=1):
        check = check_emit_record(site)
        record = {
            "number": number,
            "site_id": site.site_id,
            "latitude": site.latitude,
            "longitude": site.longitude,
            "start": str(site.start),
            "end": str(site.end),
            "emit_record": {
                "answer": check.answer,
                "days_in_record": check.days_in_record,
                "days_asked": site.days,
                "reason": check.reason,
            },
            "search": None,
        }
        if check.days_in_record:
            raw_dir = run_dir / "raw" / "emit_cmr" / f"site_{number:04d}"
            plumes, counts = find_plumes(http, site, radius_km, raw_dir)
            record["search"] = {
                **counts,
                "asked": search_params(site, radius_km),
                "raw_pages": str(raw_dir.relative_to(run_dir)),
            }
            for plume in plumes:
                row = {name: plume[name] for name in PLUME_COLUMNS[1:]}
                table_rows.append({"site_id": site.site_id, **row})
            screen.append((site.site_id, record_text(check, site), str(len(plumes)), days_text(plumes)))
        else:
            screen.append((site.site_id, record_text(check, site), "not searched", check.reason))
        site_records.append(record)

    table_path = run_dir / "emit_plumes.csv"
    digest = write_table(
        table_rows, PLUME_COLUMNS, table_path, sort_by=["site_id", "observed_at", "granule_id"]
    )
    record_path = write_run_record(run_dir, {
        "tool": "fluxara-check",
        "command": "emit",
        "code": code_version(),
        "started_at": started.isoformat(),
        "finished_at": clock().isoformat(),
        "site_list": {"path": str(path), "sha256": file_sha256(path), "sites": len(sites)},
        "emit": {
            "product": PRODUCT,
            "version": VERSION,
            "search_url": NASA_SEARCH_URL,
            "page_size": PAGE_SIZE,
            "radius_km": radius_km,
        },
        "sites": site_records,
        "table": {
            "file": table_path.name,
            "sha256": digest,
            "rows": len(table_rows),
            "columns": PLUME_COLUMNS,
        },
    })

    print_table(screen, out)
    print(file=out)
    print(f"Table:      {table_path}", file=out)
    print(f"sha256:     {digest}", file=out)
    print(f"Run record: {record_path}", file=out)
    print(file=out)
    print(PLUME_NOTE, file=out)


def radius(text):
    """The search radius in kilometres, from 0.1 to 50."""
    try:
        number = float(text)
    except ValueError:
        number = None
    if number is None or not 0.1 <= number <= 50:
        raise argparse.ArgumentTypeError("must be a number from 0.1 to 50")
    return number


def main(argv=None, http=None, clock=utc_now):
    """
    Run the command line. Returns 0 when all went well, 2 when the input is wrong and 1
    when NASA could not be reached.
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
        "emit", help="ask NASA which EMIT plumes it reports near each site"
    )
    emit.add_argument("path", help="the site list, a CSV file")
    emit.add_argument(
        "--radius-km", type=radius, default=5.0,
        help="how near a plume outline must be to count, in kilometres (default 5)",
    )
    emit.add_argument("--out", default="data", help="folder for the results (default data)")
    args = parser.parse_args(argv)

    try:
        if args.command == "sites":
            show_sites(args.path, sys.stdout)
        else:
            session = http if http is not None else requests.Session()
            run_emit(args.path, args.radius_km, args.out, session, sys.stdout, clock)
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
    except requests.RequestException as error:
        print(f"NASA's search service did not answer as expected: {error}", file=sys.stderr)
        print("Try again later. Pages already received are kept in the run folder.", file=sys.stderr)
        return 1
    return 0
