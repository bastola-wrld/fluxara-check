"""
One page about one site, made only from earlier runs on this computer.

The report reads one emit run and one fetch run that hold the site. It takes the newest of
each that can be trusted: made from committed code, by code that has every step the report
relies on, with tables whose hashes still match the run record, for the same site and period,
and with no image that failed. Every run it passes over is named with the reason.
"""
import base64
import csv
import html
import json
import math
import pathlib
import re
from datetime import date, datetime, timedelta

from fluxara_check import rate as rates_method
from fluxara_check import wind as weather
from fluxara_check.judge import pass_verdict
from fluxara_check.tables import file_sha256

EMIT_DOI = "doi:10.5067/EMIT/EMITL2BCH4PLM.002"
VARON_DOI = "doi:10.5194/amt-14-2771-2021"
# How far the middle of the catalogue search box may lie from the site, in degrees. The box
# is written with 5 decimals (D-018), so its middle is the site to within 0.00001.
SAME_PLACE_DEG = 0.0001


class ReportError(ValueError):
    """No report can be made. `problems` holds one line for each reason."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def count_text(number, word, many=None):
    return f"{number} {word}" if number == 1 else f"{number} {many or word + 's'}"


def read_rows(path):
    with pathlib.Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_runs(runs_dir):
    """Every run folder with a run record, newest first, as (folder, record)."""
    found = []
    for run_dir in sorted(pathlib.Path(runs_dir).glob("*"), reverse=True):
        path = run_dir / "run.json"
        if run_dir.is_dir() and path.is_file():
            try:
                found.append((run_dir, json.loads(path.read_text(encoding="utf-8"))))
            except (ValueError, UnicodeDecodeError):
                continue
    return found


def site_record(record, site_id):
    for site in record.get("sites", []):
        if site.get("site_id") == site_id:
            return site
    return None


def code_problem(record):
    code = record.get("code") or {}
    if not code.get("commit"):
        return "made outside git, so the code that made it is not known"
    if code.get("changed_since_commit") is not False:
        return f"made from code changed since commit {code['commit'][:7]}"
    return None


def table_problem(run_dir, tables):
    """A table file that is missing or no longer has the hash in the run record."""
    for table in tables.values():
        path = run_dir / table["file"]
        if not path.is_file():
            return f"{table['file']} is missing"
        if file_sha256(path) not in (table["sha256"],):
            return f"{table['file']} was changed after the run"
    return None


def emit_problem(run_dir, record, site_id):
    if site_record(record, site_id) is None:
        return "does not hold the site"
    tables = record.get("tables") or {}
    if "looks" not in tables or "plumes" not in tables:
        return "made by code older than step 3, which has no list of the days EMIT looked"
    return code_problem(record) or table_problem(run_dir, tables)


def fetch_problem(run_dir, record, site_id, site):
    """site is the emit run's record of the site, with its point and period."""
    found = site_record(record, site_id)
    if found is None:
        return "does not hold the site"
    settings = record.get("fetch") or {}
    tables = record.get("tables") or {}
    if settings.get("smallest_patch_pixels", 0) < 30 or "squares" not in tables:
        return "made by code older than the finished step 7"
    if "median_of" not in settings:
        return "made by code older than step 9, whose limits missed a known release of 7.18 t/h"
    if "b11_patch_noises" not in settings:
        return "made by code older than step 10, whose limits counted false patches at a second test site"
    if "cloudy_references_passed_over" not in settings:
        return "made by code older than D-056, which let one cloudy earlier pass stop clear passes being compared"
    problem = code_problem(record) or table_problem(run_dir, tables)
    if problem:
        return problem
    if found.get("failed"):
        return f"{count_text(found['failed'], 'image')} of the site could not be fetched"
    asked = found["image_search"]["asked"]
    west, south, east, north = (float(part) for part in asked["bbox"].split(","))
    if abs((south + north) / 2 - site["latitude"]) > SAME_PLACE_DEG or abs((west + east) / 2 - site["longitude"]) > SAME_PLACE_DEG:
        return "asked about another place than the emit run"
    if asked["datetime"].split("/")[0] not in (f"{site['start']}T00:00:00Z",):
        return "asked about another period than the emit run"
    last = date.fromisoformat(asked["datetime"].split("/")[1][:10]) - timedelta(days=1)
    started = datetime.fromisoformat(record["started_at"]).date()
    if last not in (min(date.fromisoformat(site["end"]), started),):
        return "asked about another period than the emit run"
    return None


def choose_runs(runs_dir, site_id):
    """
    The newest usable emit run and fetch run for a site, and every run of either kind that
    holds the site and was passed over, with the reason. Raises ReportError when there is none.
    """
    runs = read_runs(runs_dir)
    skipped, emit, fetch = [], None, None
    for run_dir, record in runs:
        if record.get("command") not in ("emit",):
            continue
        problem = emit_problem(run_dir, record, site_id)
        if problem == "does not hold the site":
            continue
        if problem:
            skipped.append((run_dir.name, "emit", problem))
            continue
        emit = (run_dir, record)
        break
    if emit is None:
        raise ReportError([f"No usable emit run holds {site_id}. Run: fluxara-check emit <site list>"] + skip_lines(skipped))
    site = site_record(emit[1], site_id)
    for run_dir, record in runs:
        if record.get("command") not in ("fetch",):
            continue
        problem = fetch_problem(run_dir, record, site_id, site)
        if problem == "does not hold the site":
            continue
        if problem:
            skipped.append((run_dir.name, "fetch", problem))
            continue
        fetch = (run_dir, record)
        break
    if fetch is None:
        raise ReportError(
            [f"No usable fetch run holds {site_id} for the same place and period. Run: fluxara-check fetch <site list> --newest"]
            + skip_lines(skipped)
        )
    return emit, fetch, skipped


def wind_problem(run_dir, record, site_id, fetch):
    """Why a wind run cannot be used with this fetch run, or None."""
    if record.get("site_id") not in (site_id,):
        return "does not hold the site"
    fetch_dir, fetch_record = fetch
    used = (record.get("inputs") or {}).get("fetch") or {}
    if used.get("run") not in (fetch_dir.name,):
        return "does not hold the site"
    if used.get("squares_sha256") not in (fetch_record["tables"]["squares"]["sha256"],):
        return f"made from another version of fetch run {fetch_dir.name}"
    return code_problem(record) or table_problem(run_dir, record.get("tables") or {"wind": {"file": "wind.csv", "sha256": ""}})


def choose_wind(runs_dir, site_id, fetch):
    """
    The newest usable wind run made from the fetch run the report uses, or None, and every
    such wind run passed over, with the reason. A report without a wind run is still made.
    """
    skipped = []
    for run_dir, record in read_runs(runs_dir):
        if record.get("command") not in ("wind",):
            continue
        problem = wind_problem(run_dir, record, site_id, fetch)
        if problem == "does not hold the site":
            continue
        if problem:
            skipped.append((run_dir.name, "wind", problem))
            continue
        return (run_dir, record), skipped
    return None, skipped


def read_winds(wind_run):
    """By product id, (facts, None) for a pass with a wind, or (None, why there is none)."""
    run_dir, record = wind_run
    found = {}
    for row in read_rows(run_dir / record["tables"]["wind"]["file"]):
        if row["problem"]:
            found[row["product_id"]] = (None, row["problem"])
        else:
            found[row["product_id"]] = ({
                "speed_ms": float(row["speed_ms"]), "from_deg": float(row["from_deg"]),
                "source": row["source"], "calm": row["calm"] == "yes", "hours": row["hours"],
            }, None)
    return found


def rate_line(facts, problem):
    if facts is None:
        return f"  * No rate: {problem}."
    return rates_method.rate_text(facts)


def wind_line(facts, problem):
    if facts is None:
        return f"  * No wind: {problem}."
    return weather.wind_text(facts)


def against_text(days):
    """The earlier days a pass was compared with: one day, or the middle value of several."""
    days = days.split(";")
    if len(days) == 1:
        return days[0]
    return f"the middle of {', '.join(days[:-1])} and {days[-1]}"


def skip_lines(skipped):
    return [f"  Passed over {command} run {name}: {why}" for name, command, why in skipped]


def when(text):
    return datetime.fromisoformat(text)


def short_time(text):
    return f"{when(text):%Y-%m-%d %H:%M} UTC"


COMPARED = ("dark patch near the site", "no dark patch near the site")


def compared_rows(squares):
    """The usable squares that were compared with earlier passes."""
    return [row for row in squares if row["verdict"] == "usable" and row["comparison"] in COMPARED]


def site_squares(run_dir, record, site_id):
    """The rows of s2_squares.csv of a fetch run for one site."""
    return [row for row in read_rows(run_dir / record["tables"]["squares"]["file"]) if row["site_id"] == site_id]


def picture_rows(squares):
    """
    The squares the report shows as pictures (D-060): one for each pass with a dark patch, and
    one for the newest compared pass, so the reader always sees the latest look. Of two tiles
    of one pass, the first by name is shown.
    """
    rows = sorted((row for row in compared_rows(squares) if row["mbmp_file"]), key=lambda row: (row["sensed_at"], row["tile"]))
    chosen = {}
    for row in rows:
        if row["comparison"] == COMPARED[0]:
            chosen.setdefault(row["sensed_at"], row)
    if rows:
        newest = max(row["sensed_at"] for row in rows)
        chosen.setdefault(newest, next(row for row in rows if row["sensed_at"] == newest))
    return sorted(chosen.values(), key=lambda row: row["sensed_at"], reverse=True)


def picture_name(row):
    """The file name of a square's picture: the time of the pass and the tile."""
    return f"pictures/{row['sensed_at'][:16].replace(':', '-')}_{row['tile']}.png"


def check_text(row, squares, plumes, looks):
    """What would back up one dark patch, in plain words: the next clear pass of the tile, and EMIT on that day."""
    later = [other for other in compared_rows(squares) if other["tile"] == row["tile"] and other["sensed_at"] > row["sensed_at"]]
    if later:
        following = min(later, key=lambda other: other["sensed_at"])
        again = "shows a dark patch too" if following["comparison"] == COMPARED[0] else "shows none"
        text = f"The next clear pass, {following['sensed_at'][:10]}, {again}."
    else:
        text = "There is no later clear pass in this report."
    day = row["sensed_at"][:10]
    if any(plume["observed_at"][:10] == day for plume in plumes):
        text += " EMIT saw a plume near the site that day."
    elif any(look["started_at"][:10] == day for look in looks):
        text += " EMIT looked that day and saw no plume near the site."
    else:
        text += " EMIT did not look that day."
    return f"  * To check: this is a sign to look closer, not proof of gas. {text}"


def summary_part(squares, plumes, looks):
    """The report in a few plain lines, for a reader who reads nothing else."""
    compared = compared_rows(squares)
    days = sorted({row["sensed_at"][:10] for row in compared}, reverse=True)
    dark = sorted({row["sensed_at"][:10] for row in compared if row["comparison"] == COMPARED[0]}, reverse=True)
    lines = ["## In short", ""]
    if not days:
        lines.append("* No clear pass of Sentinel 2 could be compared, so this report says nothing about gas from it.")
    else:
        lines.append(f"* Sentinel 2 was compared with earlier passes on {count_text(len(days), 'clear day')}.")
        if dark:
            lines.append(
                f"* A dark patch showed near the site on {count_text(len(dark), 'day')}: {', '.join(dark)}. Each is a sign"
                " to look closer, not proof of gas. Under each one it says what would back it up."
            )
        else:
            lines.append(
                "* No dark patch showed near the site. That does not mean there was no gas: in tests,"
                " plumes smaller than about 7 t/h were missed."
            )
    plume_days = sorted({plume["observed_at"][:10] for plume in plumes}, reverse=True)
    if plume_days:
        lines.append(f"* EMIT saw a plume near the site on {count_text(len(plume_days), 'day')}: {', '.join(plume_days)}.")
    elif looks:
        look_days = {look["started_at"][:10] for look in looks}
        lines.append(f"* EMIT looked at the site on {count_text(len(look_days), 'day')} and saw no plume near it.")
    else:
        lines.append("* EMIT did not look at the site in this period.")
    return lines


def emit_part(run_dir, record, site_id):
    site = site_record(record, site_id)
    plumes = [row for row in read_rows(run_dir / record["tables"]["plumes"]["file"]) if row["site_id"] == site_id]
    looks = [row for row in read_rows(run_dir / record["tables"]["looks"]["file"]) if row["site_id"] == site_id]
    radius = record["emit"]["radius_km"]
    lines = ["## NASA EMIT", ""]
    lines.append(f"* Plume list (version {record['emit']['plume_version']}): {site['plume_list']['reason']}.")
    lines.append(f"* Plumes within {radius:g} km of the site: {len(plumes) or 'none'}")
    for row in sorted(plumes, key=lambda row: row["observed_at"]):
        lines.append(
            f"  * {short_time(row['observed_at'])}, {row['distance_km']} km from the site, plume {row['plume_id']},"
            f" cloud {row['cloud_cover_pct']} percent in NASA's scene. NASA's picture: {row['quicklook_url']}"
        )
    days = sorted({row["started_at"][:10] for row in looks})
    lines.append(f"* Days EMIT looked at the site: {len(days) or 'none'}{' (' + ', '.join(days) + ')' if days else ''}")
    lines.append("")
    lines.append(
        "NASA reviews each candidate by hand before it lists a plume complex. The plume list is a"
    )
    lines.append("reference made by NASA, not a measurement by this report and not ground truth.")
    return lines, plumes, looks


def kg_text(kg):
    """A mass in kg to two figures, so that it does not look more exact than it is."""
    if kg <= 0:
        return "0"
    digits = 1 - math.floor(math.log10(kg))
    return f"{round(kg, digits):,.{max(digits, 0)}f}"


def amount_text(facts, problem, height_given):
    """The line under a dark patch about the methane that would explain it, or why there is none."""
    if facts is None:
        return f"  * No amount of methane: {problem}."
    ground = "" if height_given else " (the site list gives no ground height, so sea level is used)"
    text = (
        f"  * Methane that would explain this darkening, if it is methane: about {kg_text(facts['kg'])} kg in the"
        f" {count_text(facts['pixels'], 'pixel')} of the patch, at most {facts['peak_mol_m2']:.2f} mol/m2 in one pixel."
        f" Worked out for {facts['platform']} with the sun {facts['sun_zenith']:.1f} and the view"
        f" {facts['view_zenith']:.1f} degrees from overhead{ground}. It is the gas in the air at the moment of the"
        " pass, not a rate, and it may read up to about 10 percent low."
    )
    if facts["outside_pixels"]:
        text += f" {count_text(facts['outside_pixels'], 'pixel')} darker than the table reaches are left out."
    return text


def fetch_part(run_dir, record, site_id, plumes=(), looks=(), pictures=None, amounts=None, height_given=False, winds=None,
               rates=None):
    site = site_record(record, site_id)
    squares = site_squares(run_dir, record, site_id)
    pictures = pictures or {}
    amounts = amounts or {}
    winds = winds or {}
    rates = rates or {}
    search = site["image_search"]
    lines = ["## Sentinel 2", ""]
    lines.append(
        f"* Images in the Copernicus catalogue for the period: {search['images']}, in"
        f" {count_text(search['passes'], 'pass', 'passes')} on {count_text(search['days'], 'day')}."
    )
    passes = {}
    for row in squares:
        passes.setdefault((row["sensed_at"], row["platform"]), []).append(row["verdict"])
    which = " (the newest pass only)" if record["fetch"]["newest_pass_only"] else ""
    lines.append(f"* Passes checked{which}: {len(passes) or 'none'}")
    for (sensed_at, platform), verdicts in sorted(passes.items(), reverse=True):
        lines.append(f"  * {short_time(sensed_at)} {platform}: {pass_verdict(verdicts)} ({count_text(len(verdicts), 'square')})")
    lines.append("")
    lines.append("A pass is judged by ESA's scene classes in the middle 1 km around the site. A pass gets")
    lines.append("the worst verdict of its squares.")
    lines += ["", "## Comparison with earlier passes", ""]
    usable = [row for row in squares if row["verdict"] == "usable"]
    if not usable:
        lines.append("No square was usable, so nothing was compared.")
    for row in sorted(usable, key=lambda row: (row["sensed_at"], row["tile"]), reverse=True):
        text = f"* {row['sensed_at'][:10]} {row['tile']}"
        if row["reference_days"]:
            text += f" against {against_text(row['reference_days'])}"
        text += f": {row['comparison']}"
        if row["comparison"] == "dark patch near the site":
            text += (
                f": {row['patch_pixels']} pixels, {row['patch_distance_m']} m from the site, band 12 on average"
                f" {abs(float(row['patch_strength'])) * 100:.1f} percent darker (noise {row['noise']}, biggest bright patch"
                f" {count_text(int(row['bright_patch_pixels']), 'pixel')})"
            )
        elif row["comparison"] == "no dark patch near the site":
            text += f" (noise {row['noise']}, biggest bright patch {count_text(int(row['bright_patch_pixels']), 'pixel')})"
        else:
            text += f" ({row['compare_problem']})"
        lines.append(text)
        if row["comparison"] == COMPARED[0]:
            if row["product_id"] in amounts:
                lines.append(amount_text(*amounts[row["product_id"]], height_given))
            if row["product_id"] in winds:
                lines.append(wind_line(*winds[row["product_id"]]))
            if row["product_id"] in rates:
                lines.append(rate_line(*rates[row["product_id"]]))
            lines.append(check_text(row, squares, plumes, looks))
        if row["moved_patch_pixels"] and int(row["moved_patch_pixels"]):
            lines.append(
                f"  * A dark patch of {count_text(int(row['moved_patch_pixels']), 'pixel')} near the site where band 11"
                " changed too, as ground and shadow make it and methane does not. Not counted."
            )
        if row["cloudy_reference_days"]:
            lines.append(
                f"  * Earlier passes not used because cloud or shadow would have left too little clear ground:"
                f" {row['cloudy_reference_days'].replace(';', ', ')}."
            )
        earlier = row["reference_days"].replace(";", ", ") if row["reference_days"] else ""
        for number, day in ((row["hot_pixels_target"], row["sensed_at"][:10]), (row["hot_pixels_reference"], earlier)):
            if number and int(number):
                lines.append(
                    f"  * Hot spot on {day}: {count_text(int(number), 'pixel')} brighter in band 12 than in band 11,"
                    f" nearest {row['hot_nearest_m']} m from the site. A flame can do this. Left out of the comparison."
                )
        name, problem = pictures.get(row["product_id"], (None, None))
        if name:
            lines.append(f"  * ![{row['sensed_at'][:10]} {row['tile']}: the pass in band 12, and the comparison]({name})")
        elif problem:
            lines.append(f"  * No picture: {problem}")
    lines.append("")
    lines.append("A dark patch is band 12 darker than band 11 predicts and darker than on the earlier passes of")
    lines.append("the same orbit, where band 11 stayed the same. Methane does this, and so can other things.")
    lines.append("With several earlier passes, the middle value of their changes is used, pixel by pixel.")
    lines.append("Cloud, shadow and 100 m around them are left out. A patch seen again on the next pass, or")
    lines.append("with an EMIT plume the same day, is more likely gas, but a change in the ground can last days too.")
    if any(name for name, _ in pictures.values()):
        lines.append("")
        lines.append("In each picture the left half is the pass in band 12, as the ground looks. The right half is")
        lines.append("the comparison: blue is darker than the earlier passes, the deeper the stronger, up to 4 times")
        lines.append("the noise; orange is brighter; light grey is left out. The red cross is the site and the")
        lines.append("yellow ring is 500 m around it. A plume often shows as a blue streak that starts at the site.")
    return lines, squares


def build_report(site_id, emit, fetch, made_at, code, skipped, pictures=None, amounts=None, winds=None, wind_run=None,
                 rates=None):
    emit_dir, emit_record = emit
    fetch_dir, fetch_record = fetch
    site = site_record(emit_record, site_id)
    first_day, last_day = date.fromisoformat(site["start"]), date.fromisoformat(site["end"])
    lines = [f"# Site check: {site_id}", ""]
    lines.append(f"Made {made_at:%Y-%m-%d %H:%M} UTC by fluxara-check {code['version']}, commit {(code['commit'] or 'unknown')[:7]}.")
    lines.append("Not reviewed. Observations from public satellite data. Read the last two parts before you use it.")
    if code.get("changed_since_commit") is not False:
        lines.append("DRAFT: the code that wrote this report was not committed, so it cannot be traced.")
    lines += ["", "## The site", ""]
    lines.append(f"* Point: {site['latitude']}, {site['longitude']}")
    lines.append(f"* Period: {first_day} to {last_day} ({count_text((last_day - first_day).days + 1, 'day')})")
    lines.append("")
    emit_lines, plumes, looks = emit_part(emit_dir, emit_record, site_id)
    amounts = amounts or {}
    height_given = site.get("elevation_m") is not None
    winds = winds or {}
    rates = rates or {}
    fetch_lines, squares = fetch_part(
        fetch_dir, fetch_record, site_id, plumes, looks, pictures, amounts, height_given, winds, rates
    )
    wind_given = any(facts for facts, _ in winds.values())
    rate_given = any(facts for facts, _ in rates.values())
    lines += emit_lines + [""] + fetch_lines
    place = lines.index("## The site")
    lines[place:place] = summary_part(squares, plumes, looks) + [""]
    settings = fetch_record["fetch"]
    lines += ["", "## What this report does not show", ""]
    if rate_given:
        lines += [
            "* No measured rate. A rate is worked out from one picture, the methane under the patch and a",
            "  weather model's wind, after Varon et al. 2021. It holds only if the patch is one steady plume",
            "  from one place near the site. In the blind test of 2021 near Ehrenberg, Arizona, three in",
            "  four estimates by all the satellites tested together were within half to one and a half times",
            "  the metered rate (Sherwin et al. 2023).",
        ]
    elif wind_given:
        lines += [
            "* No rate. An amount of methane is given only under a dark patch, as the gas that would make",
            "  that darkening at the moment of the pass. The wind at the pass is given from a weather model,",
            "  but no rate in tonnes per hour is worked out from it yet.",
        ]
    else:
        lines += [
            "* No rate. An amount of methane is given only under a dark patch, as the gas that would make",
            "  that darkening at the moment of the pass. Tonnes per hour need the wind, which is not used yet.",
        ]
    lines += [
        "* No source. The report names no company and no piece of equipment.",
        (
            f"* No small plume: a dark patch needs {settings['smallest_patch_pixels']} or more pixels of 20 m,"
            f" within {settings['near_m'] / 1000:g} km of the site."
        ),
        "* No other day. A plume can come and go within hours, so a check on one day says nothing",
        "  about another day.",
        "* Small releases. On the controlled releases of Stanford University in October and",
        "  November 2021 near Ehrenberg, Arizona (Sherwin et al. 2023, doi:10.1038/s41598-023-30761-2),",
        "  this comparison found the release of 7.18 t/h and none of the releases of 5.02, 3.49, 1.68",
        "  and 1.39 t/h (five minute means). A plume smaller than 7 t/h can be missed.",
        "* How often it is wrong at other sites. The limits were set at that site and at the Stanford",
        "  site of 2022 near Casa Grande, Arizona (Sherwin et al. 2024, doi:10.5194/amt-17-765-2024),",
        "  where no pass without a release that could be seen gave a dark patch. Unchanged, they were",
        "  then run at a source near Hassi Messaoud, Algeria, that Varon et al. 2021 saw on 101 of 121",
        "  passes from 9 October 2019 to 9 August 2020. There none of 12 passes from 27 August to 6",
        "  October 2019 gave a dark patch, and 13 of 17 passes from 9 October to 30 November 2019 did.",
        "  The paper gives no plume for each day, so the passes are not matched day by day.",
        "* They were also run on the Stanford releases of 2024 and 2025 (Reuland et al. 2025,",
        "  doi:10.25740/qh001qt3946), each of 1.2 t/h or less. Near Evanston, Wyoming, none of 13",
        "  compared passes gave a dark patch, 8 of them during a release. Near Casa Grande, 3 of 134",
        "  compared days from November 2024 to December 2025 did: 30 September, 2 and 3 October 2025.",
        "  2 October had no release, and 9 releases of 1 t/h or more were not found, so the three are",
        "  counted as false. Four sites are not yet a rate of error.",
    ]
    days = [row["sensed_at"] for row in squares] + [day for row in squares for day in (row["reference_days"] or "").split(";")]
    years = sorted({day[:4] for day in days if day})
    lines += ["", "## Sources", ""]
    emit_tables = emit_record["tables"]
    lines.append(
        f"* EMIT run {emit_dir.name}, commit {emit_record['code']['commit'][:7]}: emit_plumes.csv sha256"
        f" {emit_tables['plumes']['sha256'][:16]}, emit_looks.csv sha256 {emit_tables['looks']['sha256'][:16]}"
    )
    lines.append(
        f"* Sentinel 2 run {fetch_dir.name}, commit {fetch_record['code']['commit'][:7]}: s2_squares.csv sha256"
        f" {fetch_record['tables']['squares']['sha256'][:16]}"
    )
    lines.append(f"* NASA EMIT L2B Estimated Methane Plume Complexes 60 m V002, {EMIT_DOI}, from NASA's LP DAAC.")
    lines.append(f"* Comparison after Varon et al. 2021, Atmos. Meas. Tech. 14, 2771-2785, {VARON_DOI}.")
    if any(facts for facts, _ in amounts.values()):
        lines.append(
            f"* Amounts of methane from a table built after Varon et al. 2021 ({VARON_DOI}) with HITRAN lines"
            " read through HAPI (Kochanov et al. 2016, doi:10.1016/j.jqsrt.2016.03.005)."
        )
    if rate_given:
        lines.append(
            "* Rates by the integrated mass enhancement of Varon et al. 2018 (doi:10.5194/amt-11-5673-2018) with"
            f" the effective wind of Varon et al. 2021 ({VARON_DOI}); errors after Varon et al. 2018 and Gorrono"
            " et al. 2023 (doi:10.5194/amt-16-89-2023); blind test numbers from Sherwin et al. 2023"
            " (doi:10.1038/s41598-023-30761-2)."
        )
    if wind_given:
        wind_dir, wind_record = wind_run
        hours = sorted({hour[:4] for facts, _ in winds.values() if facts for hour in facts["hours"].split(";")})
        lines.append(
            f"* Wind run {wind_dir.name}, commit {wind_record['code']['commit'][:7]}: wind.csv sha256"
            f" {wind_record['tables']['wind']['sha256'][:16]}"
        )
        lines.append(
            f"* Wind from ERA5 hourly data on single levels of the Copernicus Climate Change Service, {weather.ERA5_DOI}"
            f" ({weather.ERA5_PAPER})."
        )
        lines.append(f"* Contains modified Copernicus Climate Change Service information {', '.join(hours)}.")
    if years:
        lines.append(f"* Contains modified Copernicus Sentinel data {', '.join(years)}.")
    if wind_given:
        lines.append("* Neither the European Union, ECMWF nor NASA has reviewed or endorsed this report.")
    else:
        lines.append("* Neither the European Union nor NASA has reviewed or endorsed this report.")
    if skipped:
        lines += ["", "Runs passed over:", ""]
        lines += [f"* {command} run {name}: {why}" for name, command, why in skipped]
    return "\n".join(lines) + "\n"


PAGE_STYLE = (
    "body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:860px;margin:2em auto;padding:0 1em;"
    "line-height:1.5;color:#1d1d1f}h1{font-size:1.6em}h2{font-size:1.2em;margin-top:1.8em;border-bottom:1px solid #ddd}"
    "li.sub{margin-left:1.5em;list-style:circle}img{width:812px;max-width:100%;image-rendering:pixelated;margin:.4em 0}"
)
PICTURE_LINE = re.compile(r"(?:  )?\* !\[(?P<alt>[^\]]*)\]\((?P<name>[^)]+)\)")


def to_html(text, images):
    """
    The report as one HTML page that opens in any browser, with each picture inside it, so the
    page can be sent as one file. images maps a picture's file name to its PNG bytes.
    """
    lines = text.splitlines()
    title = html.escape(lines[0].lstrip("# ")) if lines else "Site check"
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">', f"<title>{title}</title>",
           f"<style>{PAGE_STYLE}</style></head><body>"]
    paragraph, in_list = [], False

    def close():
        nonlocal paragraph, in_list
        if paragraph:
            out.append(f"<p>{html.escape(' '.join(paragraph))}</p>")
            paragraph = []
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in lines:
        picture = PICTURE_LINE.fullmatch(line)
        if line.startswith(("## ", "# ")):
            close()
            level = 1 if line.startswith("# ") else 2
            out.append(f"<h{level}>{html.escape(line.split(' ', 1)[1])}</h{level}>")
        elif picture or line.startswith(("* ", "  * ")):
            if paragraph:
                out.append(f"<p>{html.escape(' '.join(paragraph))}</p>")
                paragraph = []
            if not in_list:
                out.append("<ul>")
                in_list = True
            kind = ' class="sub"' if line.startswith("  ") else ""
            if picture:
                data = images.get(picture["name"])
                alt = html.escape(picture["alt"], quote=True)
                if data is None:
                    body = f"{alt} (picture missing)"
                else:
                    body = f'<img alt="{alt}" src="data:image/png;base64,{base64.b64encode(data).decode("ascii")}">'
                out.append(f"<li{kind}>{body}</li>")
            else:
                out.append(f"<li{kind}>{html.escape(line.split('* ', 1)[1])}</li>")
        elif not line.strip():
            close()
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            paragraph.append(line.strip())
    close()
    out.append("</body></html>")
    return "\n".join(out) + "\n"
