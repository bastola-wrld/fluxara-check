"""The command line: fluxara-check."""
import argparse
import sys

from fluxara_check import __version__
from fluxara_check.coverage import check_emit_record
from fluxara_check.sites import SiteListError, read_sites

HEADINGS = ("site_id", "latitude", "longitude", "start", "end", "days", "EMIT record", "why")
NOTE = (
    "EMIT record: on how many of the days you asked about NASA's EMIT plume list could\n"
    "hold an observation. It does not say that EMIT looked at the site on those days,\n"
    "and it never means that there was no leak."
)


def show_sites(path, out):
    """Print one line for each site: what was asked, and what the EMIT record can cover."""
    sites = read_sites(path)
    rows = [HEADINGS]
    for site in sites:
        check = check_emit_record(site)
        rows.append((
            site.site_id,
            f"{site.latitude:.4f}",
            f"{site.longitude:.4f}",
            str(site.start),
            str(site.end),
            str(site.days),
            f"{check.answer} ({check.days_in_record} of {site.days} days)",
            check.reason,
        ))

    # Every column is padded to its widest cell, except the last one.
    widths = [max(len(row[i]) for row in rows) for i in range(len(HEADINGS) - 1)]
    for row in rows:
        cells = [row[i].ljust(widths[i]) for i in range(len(widths))]
        print("  ".join([*cells, row[-1]]), file=out)
    print(file=out)
    print(f"{len(sites)} sites read from {path}", file=out)
    print(NOTE, file=out)


def main(argv=None):
    """Run the command line. Returns 0 when all went well and 2 when the input is wrong."""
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
    args = parser.parse_args(argv)

    try:
        show_sites(args.path, sys.stdout)
    except FileNotFoundError:
        print(f"No such file: {args.path}", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print(f"{args.path} is not saved as UTF-8. In Excel, save it as CSV UTF-8.", file=sys.stderr)
        return 2
    except SiteListError as error:
        print(f"{args.path} has {len(error.problems)} problem(s):", file=sys.stderr)
        for problem in error.problems:
            print(f"  {problem}", file=sys.stderr)
        return 2
    return 0
