# Fluxara Check

What open satellites saw at a site, and what they could not have seen.

You give it a list of sites and a period for each one. For every site it will answer with
one of three verdicts: detected, not detected above a stated limit, or not assessable.
Every number will carry its source and a run record.

## Status

Early. What works today:

* Reading and checking a site list.
* The days on which NASA's EMIT plume list could hold an observation at all.
* The days on which EMIT looked at each site, plume or no plume.
* The plumes NASA reports near each site, joined to the look they came from.

What does not exist yet: any image, any detection of our own, any report. Do not show this
to a customer.

## Run it

    uv sync
    uv run pytest -q
    uv run ruff check .
    uv run fluxara-check sites examples/sites.csv
    uv run fluxara-check emit examples/sites.csv

`sites` checks the list and asks nobody. `emit` asks NASA's public search service, which
needs the internet and no login. For each site it prints lines like these:

    demo-whole: 2025-09-01 to 2025-09-30, 30 days
      EMIT looked on 1 day: 2025-09-22
      NASA's plume list: 1 plume within 5 km, on 2025-09-22

Every run gets its own folder and never overwrites an older one:

    data/runs/20261223T130501Z/
        emit_looks.csv     one line for each time EMIT looked at a site
        emit_plumes.csv    one line for each plume near a site
        run.json           what was asked, by which code, with which result
        raw/site_0001/     NASA's answers for the first site, exactly as sent

Use `--radius-km 2` for another distance and `--out somewhere` for another folder. The
`data` folder is never committed.

## How to read the result

* EMIT looked means that NASA holds a scene whose outline contains the site. Cloud may
  still have hidden the site.
* NASA describes each scene in two versions of its data, 002 and 003. Where both know a
  scene, the outline of version 003 decides. Where only version 002 knows a scene, the look
  is kept and marked: the screen names the day, and `granule_v003` is empty in
  `emit_looks.csv`. The outline of version 002 may be too wide, as it was for the one scene
  compared, so on such a day the site may lie outside the picture.
* Days after the day of the run do not count, and the newest scenes may not be in NASA's
  catalogue yet.
* Cloud cover is listed as NASA reports it. Two versions of NASA's data can disagree about
  the same scene, so it is not judged yet.
* NASA's plume list holds only plumes that EMIT saw and that NASA's reviewers confirmed.
  When EMIT looked and the list has no plume, a plume may still have been there.
* When EMIT did not look, nothing is known.
* A plume near a site is an observation near that site. It does not say where the gas came
  from.

## The site list

A CSV file with one line for each site. Save it as CSV UTF-8.

| Column | Meaning | Example |
|---|---|---|
| `site_id` | Your own short name for the site. Each name only once. Letters, digits, spaces and `. _ -` | `plant-07` |
| `latitude` | Degrees north. South is negative | `32.0` |
| `longitude` | Degrees east. West is negative | `-102.0` |
| `start` | First day of the period, written YYYY-MM-DD | `2026-07-01` |
| `end` | Last day of the period, written YYYY-MM-DD | `2026-09-30` |

Other columns are ignored. If the list has mistakes, the command names every one of them
with its line number and stops.

## Where things are

| File | What it does |
|---|---|
| `src/fluxara_check/sites.py` | Reads and checks the site list |
| `src/fluxara_check/coverage.py` | Dated facts about the EMIT records, and the day counts |
| `src/fluxara_check/emit.py` | Asks NASA for plumes near a site and reads the answers |
| `src/fluxara_check/emit_scenes.py` | Finds the times EMIT looked at a site and joins plumes to them |
| `src/fluxara_check/geometry.py` | Search box around a site, distance from a site to an outline |
| `src/fluxara_check/tables.py` | Writes sorted tables and their hashes |
| `src/fluxara_check/runs.py` | Run folders and run records |
| `src/fluxara_check/cli.py` | The commands |
| `tests/` | Tests. They use saved NASA answers and never touch the network |
| `docs/LICENCE_REGISTER.md` | What each input's licence allows |
| `docs/DECISIONS.md` | Every choice, one line each |

## Rules of this repository

1. This is the product. It is separate from `fluxara-bench`. Code moves one way only:
   nothing from this repository is copied into `fluxara-bench`.
2. Only inputs that a paid report may use. See `docs/LICENCE_REGISTER.md`. No free tier of
   Google Earth Engine. No MARS-S2L, CH4Net or Eucalyptus weights.
3. Observations, never accusations. No operator is named as the source of a leak.
4. EMIT is a reference, not ground truth.
5. No "first", no "proves", and no accuracy figure without a table behind it.
6. Secrets, customers' site lists and downloaded data never enter git.
7. Every fact in the code names its source. Every choice gets one line in
   `docs/DECISIONS.md`.

## How it is built

Python 3.12, uv, pytest and ruff. Files in, files out. No database server and no cloud.
Parts of the code are written with Claude, then read, run and changed by the owner.

## Next steps

1. Sentinel 2 images over each site from the Copernicus Data Space: usable or not, and why.
2. A one page report for one site, with its run record.
3. Our own MBMP on one image, then the smallest leak each image could have shown, checked
   against the Stanford controlled releases.
4. A reviewed report, sent by email.

Open points from the EMIT step: a less sure look can only be settled by reading the scene
file itself, and the 30 km search distance rests on one scene and must be checked against
more.
