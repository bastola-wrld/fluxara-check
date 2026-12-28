"""Read and check a site list: the one file a customer gives us."""
import csv
import pathlib
import re
from dataclasses import dataclass
from datetime import date

REQUIRED_COLUMNS = ("site_id", "latitude", "longitude", "start", "end")
# A column the list may have: the ground height of the site in m above sea level, used to turn a
# darkening into methane (D-066). Left out or empty, sea level is used and the report says so.
OPTIONAL_COLUMNS = ("elevation_m",)
LOWEST_M, HIGHEST_M = -500.0, 9000.0
NUMBER_PATTERN = re.compile(r"[+-]?\d+(\.\d+)?")
DAY_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


class SiteListError(ValueError):
    """The site list cannot be used. `problems` holds one line for each problem."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


@dataclass(frozen=True)
class Site:
    """One place and the period the customer asks about. Both end days count."""

    site_id: str
    latitude: float
    longitude: float
    start: date
    end: date
    elevation_m: float | None = None

    @property
    def days(self):
        """How many days the period has."""
        return (self.end - self.start).days + 1


def is_plain_name(text):
    """
    True for a short name made of letters, digits, spaces, dots, dashes and underscores
    that starts with a letter or a digit. Site ids are printed in tables that people open
    in spreadsheets, and a plain name can never be read there as a formula.
    """
    return (
        0 < len(text) <= 64
        and text[0].isalnum()
        and all(letter.isalnum() or letter in " ._-" for letter in text)
    )


def to_coordinate(text, limit):
    """'32.5' -> 32.5. None when the text is not a plain number from -limit to +limit."""
    if not NUMBER_PATTERN.fullmatch(text):
        return None
    number = float(text)
    if abs(number) > limit:
        return None
    return number


def to_day(text):
    """'2026-03-01' -> a date. None for anything that is not a real day written this way."""
    if not DAY_PATTERN.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def check_row(values, line, line_of_id):
    """Check one row. Returns (site, problems). The site is None when there are problems."""
    problems = []

    site_id = values["site_id"]
    if not site_id:
        problems.append("site_id is empty")
    elif not is_plain_name(site_id):
        problems.append(
            f"site_id {site_id!r} must start with a letter or digit, use only letters, "
            "digits, spaces and . _ - and have at most 64 characters"
        )
    elif site_id in line_of_id:
        problems.append(f"site_id {site_id!r} is already used on line {line_of_id[site_id]}")
    else:
        line_of_id[site_id] = line

    latitude = to_coordinate(values["latitude"], 90)
    if latitude is None:
        problems.append(f"latitude {values['latitude']!r} must be a number from -90 to 90")
    longitude = to_coordinate(values["longitude"], 180)
    if longitude is None:
        problems.append(f"longitude {values['longitude']!r} must be a number from -180 to 180")

    start = to_day(values["start"])
    if start is None:
        problems.append(f"start {values['start']!r} must be a day written as YYYY-MM-DD")
    end = to_day(values["end"])
    if end is None:
        problems.append(f"end {values['end']!r} must be a day written as YYYY-MM-DD")
    if start and end and start > end:
        problems.append(f"start {start} is after end {end}")

    elevation = values.get("elevation_m") or ""
    elevation_m = None
    if elevation:
        elevation_m = float(elevation) if NUMBER_PATTERN.fullmatch(elevation) else None
        if elevation_m is None or not LOWEST_M <= elevation_m <= HIGHEST_M:
            problems.append(f"elevation_m '{elevation}' must be empty or a number of m from {LOWEST_M:g} to {HIGHEST_M:g}")

    if problems:
        return None, [f"Line {line}: {text}" for text in problems]
    return Site(site_id, latitude, longitude, start, end, elevation_m), []


def read_sites(path):
    """
    Read a site list CSV and return its sites in file order.
    Raises SiteListError with every problem found, so the file can be fixed in one go.
    """
    sites = []
    problems = []
    line_of_id = {}
    with pathlib.Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = [(name or "").strip() for name in reader.fieldnames or []]
        missing = [name for name in REQUIRED_COLUMNS if name not in columns]
        if missing:
            raise SiteListError([f"Line 1 must name these columns: {', '.join(missing)}"])
        reader.fieldnames = columns

        for row in reader:
            values = {name: (row.get(name) or "").strip() for name in REQUIRED_COLUMNS}
            if not any(values.values()):
                continue  # spreadsheets often leave empty rows at the end
            values.update({name: (row.get(name) or "").strip() for name in OPTIONAL_COLUMNS if name in columns})
            site, row_problems = check_row(values, reader.line_num, line_of_id)
            if site is not None:
                sites.append(site)
            problems.extend(row_problems)

    if not sites and not problems:
        problems.append("The site list has no sites")
    if problems:
        raise SiteListError(problems)
    return sites
