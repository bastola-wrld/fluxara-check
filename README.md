# Fluxara Check

What open satellites saw at a site, and what they could not have seen.

You give it a list of sites and a period for each one. For every site it will answer with
one of three verdicts: detected, not detected above a stated limit, or not assessable.
Every number will carry its source and a run record.

## Status

Day one. What works today:

* Reading and checking a site list.
* The first honest answer: on how many of the days you asked about the NASA EMIT plume
  record could hold an observation at all.

What does not exist yet: any image, any detection, any report. Do not show this to a
customer.

## Run it

```bash
uv sync
uv run pytest -q
uv run ruff check .
uv run fluxara-check sites examples/sites.csv
```

The last command prints this:

```text
site_id                latitude  longitude  start       end         days  EMIT record            why
demo-whole             -26.2000  28.0000    2025-01-01  2025-03-31  90    whole (90 of 90 days)  the whole period is inside the record
demo-past-the-end      32.0000   -102.0000  2026-07-01  2026-09-30  92    part (62 of 92 days)   the record ends on 2026-08-31
demo-after-the-record  31.8000   6.0000     2026-10-01  2026-12-31  92    none (0 of 92 days)    the record ends on 2026-08-31
demo-during-the-pause  38.5000   54.2000    2022-10-01  2022-12-31  92    none (0 of 92 days)    EMIT recorded no data from 2022-09-13 to 2023-01-06
demo-too-far-north     57.5000   1.5000     2025-06-01  2025-06-30  30    none (0 of 30 days)    EMIT data stop at 54 degrees north and south

5 sites read from examples/sites.csv
EMIT record: on how many of the days you asked about NASA's EMIT plume list could
hold an observation. It does not say that EMIT looked at the site on those days,
and it never means that there was no leak.
```

## The site list

A CSV file with one line for each site. Save it as CSV UTF-8.

| Column | Meaning | Example |
|---|---|---|
| `site_id` | Your own short name for the site. Each name only once | `plant-07` |
| `latitude` | Degrees north. South is negative | `32.0` |
| `longitude` | Degrees east. West is negative | `-102.0` |
| `start` | First day of the period, written YYYY-MM-DD | `2026-07-01` |
| `end` | Last day of the period, written YYYY-MM-DD | `2026-09-30` |

Other columns are ignored. If the list has mistakes, the command names every one of them
with its line number and stops.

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

1. EMIT plumes near each site, from NASA's search service, with every raw page saved.
2. Sentinel 2 images over each site from the Copernicus Data Space: usable or not, and why.
3. A run record and a one page report for one site.
4. Our own MBMP on one image, then the smallest leak each image could have shown, checked
   against the Stanford controlled releases.
5. A reviewed report, sent by email.
