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
* The Sentinel 2 images that the Copernicus catalogue holds of each site.
* The newest images of each site downloaded with your Copernicus login, cut to a square of
  4 km around the site, with the moment the satellite saw it.
* A verdict for each square and each pass: usable, cloud, water or no data.
* Each usable square compared with an earlier usable pass of the same tile and orbit: a dark
  patch near the site or not, and the hot spots near it.
* A one page report for one site, written from earlier emit and fetch runs.

What does not exist yet: any check of the comparison against known releases, any reviewed
report. Do not show a report to a customer.

## Run it

    uv sync
    uv run pytest -q
    uv run ruff check .
    uv run fluxara-check sites examples/sites.csv
    uv run fluxara-check emit examples/sites.csv
    uv run fluxara-check s2 examples/sites.csv
    uv run fluxara-check fetch examples/sites.csv --newest
    uv run fluxara-check wind demo-whole
    uv run fluxara-check report demo-whole

`sites` checks the list and asks nobody. `emit` asks NASA's public search service, and `s2`
asks the catalogue of the Copernicus Data Space. Both need the internet and no login.
`fetch` downloads images and needs your Copernicus login in `.env` (see `.env.example`).
`wind` asks the Copernicus Climate Data Store for the ERA5 wind at each dark patch of one site
and needs your CDS key in `.env` as `CDSAPI_KEY`. `report` uses the newest wind run if there is one,
and then gives a rate in tonnes per hour with its range under each dark patch.
For each site `emit` prints lines like these:

    demo-whole: 2025-09-01 to 2025-09-30, 30 days
      EMIT looked on 1 day: 2025-09-22
      NASA's plume list: 1 plume within 5 km, on 2025-09-22

and `s2` prints lines like these, with all the days on one line:

    demo-whole: 2025-09-01 to 2025-09-30, 30 days
      Sentinel 2 took images on 12 days, in 13 passes: 2025-09-01, 2025-09-03, 2025-09-06,
        2025-09-11, 2025-09-13, 2025-09-16, 2025-09-18, 2025-09-20 and 4 more
      In the catalogue: 28 images in 2 tiles (13SGR, 14SKA)

Every run gets its own folder and never overwrites an older one. A run that starts in the
same second as an earlier one gets `-2`, `-3` and so on after the time. An `emit` run:

    data/runs/20261223T130501Z/
        emit_looks.csv     one line for each time EMIT looked at a site
        emit_plumes.csv    one line for each plume near a site
        run.json           what was asked, by which code, with which result
        raw/site_0001/     NASA's answers for the first site, exactly as sent

An `s2` run holds `s2_images.csv` in place of the two EMIT tables, with one line for each
image of a site, and the catalogue's answers under `raw`.

A `fetch` run holds `s2_squares.csv`, with one line for each image, and the squares under
`squares`, as small GeoTIFF files of bands 11 and 12. The whole bands are thrown away.
`--newest` takes only the newest pass of each site. Without it `fetch` takes the newest
images, at most `--limit` of them (default 5).

Use `--radius-km 2` with `emit` for another distance and `--out somewhere` for another
folder. The `data` folder is never committed.

## How to read the result

What `emit` says:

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
* NASA's plume list ends on 31 August 2026. On 23 December 2026 NASA's search service
  named no newer version of it, so no plume list exists for the days after.
* When EMIT did not look, nothing is known.
* A plume near a site is an observation near that site. It does not say where the gas came
  from.

What `s2` says:

* An image means that the catalogue holds a Sentinel 2 tile (Level-1C) whose outline
  contains the site. It does not mean that the site could be seen.
* One pass often gives several images of a site, because tiles overlap. A pass can also be
  recorded in strips, and a tile where two strips meet then comes once for each strip, each
  with its part of the tile. Nothing is dropped: `tile_products` in `s2_images.csv` says
  how many images of a tile one pass has.
* The time of an image is the moment the satellite began the recording. The site itself
  was seen later in that recording, which can be minutes later and on the next day.
* Cloud cover is listed as the catalogue reports it, for a whole tile of about 110 km by
  110 km. In one pass it was 36 for one tile and 81 for the other tile of the same site,
  so it is not judged yet.
* `edge_km` says how far inside the outline the site lies, to about 0.1 km.
* Days after the day of the run do not count, and the newest images may not be in the
  catalogue yet.
* An image of a site is not a search for methane. Nothing here says that gas was there, or
  that it was not.

What `fetch` says:

* `seen_at` is the moment the satellite saw the tile, from the tile's own metadata. For the
  image of 2026-12-21 over the third demo site it was 8.4 minutes after the time that the
  catalogue gives.
* `b11_zero_pixels` and `b12_zero_pixels` count pixels with no data in the square. Above 0
  the site may lie at the edge of the picture.
* `verdict` comes from the Level-2A scene classes in the middle 1 km around the site: no data
  if one pixel has no data, cloud if 5 percent or more is cloud, cloud shadow or thin cirrus,
  water if half or more is water, usable otherwise. The shares are in the same row.
* A pass gets the worst verdict of its squares that have data, because two tiles of one pass
  can disagree about cloud over the same place.
* The scene classes are ESA's own guess. Look at a square before you trust a verdict near a
  limit.
* `comparison` compares a usable square with the middle value of up to three usable earlier
  passes of the same tile and orbit in the site's period. `reference_days` names them, newest
  first, and `reference_product_id` the newest. Cloud, shadow, water and snow are left out in
  all of them. A dark patch is 30 or more touching pixels within 500 m of the site where band
  12 is more than 2 times the `noise` darker than band 11 predicts and than on the earlier
  passes, while band 11 stayed the same. `patch_strength` is its mean: -0.1 means band 12 lost
  about a tenth of its light.
* The same rule turned round finds bright patches, which methane cannot make. A dark patch
  only counts when it is bigger than the biggest bright patch within 500 m of the site, given
  in `bright_patch_pixels`: that is what the ground alone made that day.
* A dark patch only counts where band 11 under it, as its middle value, moved by no more than
  the noise of band 11. `patch_b11_change` gives that middle value. A patch that fails this
  is given in `moved_patch_pixels` and not counted: ground and shadow move both bands, methane
  only band 12. Cloud, shadow and 100 m around them, on any of the passes, are left out.
* An earlier pass that would leave less than half the square as clear ground is not used as
  a reference, and the next older one is taken. `cloudy_reference_days` names the ones passed
  over.
* A dark patch is an observation. Methane makes one and so can other things. A comparison
  with no dark patch does not mean there was no gas. On the Stanford controlled releases of
  2021 the comparison found a release of 7.18 t/h and none of 5.02 t/h or less (five minute
  means of the metered rate).
* A hot spot is a pixel where band 12 is above band 11 and more than twice as bright as the
  ground, as a flame can be. Hot spots and 100 m around them are left out of the comparison
  and counted.
* The comparison picture is `mbmp_file` in `squares`: negative is darker in band 12.
* Each download is tried again up to three times when the network drops. A catalogue search
  that gets the answer busy (429) or a server error is tried again up to four times, after
  5, 15, 30 and 60 seconds or the longer wait the catalogue asks for, at most 2 minutes.

What `report` does:

* It asks no service. It reads the newest emit run and the newest fetch run in `data/runs`
  that hold the site and can be trusted, and writes `report.md` in a run folder of its own.
* A run is passed over when it was made from code that was not committed, by code older
  than the steps the report needs, when a table is missing or was changed after the run,
  when an image of the site failed, or when it asked about another place or period. Every
  run passed over is named with its reason, on the screen, in the report and in the run
  record. So commit before a run that a report will use.
* A report written by code that was not committed says DRAFT at the top.
* The report says what was seen and what was not. It names no source and gives no amount.
* It opens with a few plain lines, "In short", for a reader who reads nothing else. Under each
  dark patch it says what would back it up: whether the next clear pass of the same tile shows
  one too, and whether EMIT saw a plume, looked and saw none, or did not look that day.
* Each pass with a dark patch, and the newest compared pass, gets a picture: the pass in band
  12 on the left, the comparison on the right (blue darker, orange brighter, grey left out),
  with a red cross at the site and a yellow ring at 500 m. A plume often shows as a blue streak
  that starts at the site. The pictures are drawn from the squares fetch kept, in `pictures/`.
* The same report is written as `report.html`, one page with the pictures inside it, that
  opens in any browser and can be sent as one file.

## The site list

A CSV file with one line for each site. Save it as CSV UTF-8.

| Column | Meaning | Example |
|---|---|---|
| `site_id` | Your own short name for the site. Each name only once. Letters, digits, spaces and `. _ -` | `plant-07` |
| `latitude` | Degrees north. South is negative | `32.0` |
| `longitude` | Degrees east. West is negative | `-102.0` |
| `start` | First day of the period, written YYYY-MM-DD | `2026-07-01` |
| `end` | Last day of the period, written YYYY-MM-DD | `2026-09-30` |
| `elevation_m` | Optional. Ground height of the site in m above sea level, for the methane of a dark patch. Empty or left out means sea level | `812` |

Other columns are ignored. If the list has mistakes, the command names every one of them
with its line number and stops.

## Where things are

| File | What it does |
|---|---|
| `src/fluxara_check/sites.py` | Reads and checks the site list |
| `src/fluxara_check/coverage.py` | Dated facts about the records, and the day counts |
| `src/fluxara_check/emit.py` | Asks NASA for plumes near a site and reads the answers |
| `src/fluxara_check/emit_scenes.py` | Finds the times EMIT looked at a site and joins plumes to them |
| `src/fluxara_check/sentinel2.py` | Asks the Copernicus catalogue for the Sentinel 2 images of a site |
| `src/fluxara_check/cdse.py` | Logs in to the Copernicus Data Space and downloads files |
| `src/fluxara_check/squares.py` | Cuts the square around a site from a band and reads a tile's metadata |
| `src/fluxara_check/judge.py` | Judges a square from its scene classes: usable, cloud, water or no data |
| `src/fluxara_check/mbmp.py` | Compares a square with an earlier pass: dark patch near the site or not, and hot spots |
| `src/fluxara_check/report.py` | Chooses the runs for a site and writes its one page report |
| `src/fluxara_check/pictures.py` | Draws a compared square as a picture for the report |
| `src/fluxara_check/methane.py` | Builds the table that turns a darkening into methane, reads a tile's angles, and looks up amounts |
| `src/fluxara_check/wind.py` | Asks the Climate Data Store for ERA5 and works out the wind at a site at a pass |
| `src/fluxara_check/rate.py` | Works out the rate that would explain a dark patch, with its range |
| `src/fluxara_check/geometry.py` | Search box around a site, distance from a site to an outline |
| `src/fluxara_check/tables.py` | Writes sorted tables and their hashes |
| `src/fluxara_check/runs.py` | Run folders and run records |
| `src/fluxara_check/cli.py` | The commands |
| `tests/` | Tests. They use saved answers from NASA and the Copernicus catalogue and never touch the network |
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

1. The smallest plume each usable image could have shown, checked against the Stanford
   controlled releases, and the limits of the comparison checked against them.
2. A reviewed report, sent by email.

Open points from the EMIT step: a less sure look can only be settled by reading the scene
file itself, and the 30 km search distance rests on one scene and must be checked against
more.

Open points from the Sentinel 2 step: which of several images of one pass to read is
decided with the pixels, and the saved answers of the catalogue are large, about 30 kB for
each image.

Open points from the fetch step: reading only the square straight from the service failed
twice, so each image costs a download of about 37 MB. The square around the third demo site
holds values up to 18718 in band 12, far above sand. It may be a hot spot of the kind
found in step 7, but that is not checked yet.

Open points from the judging step: the limits come from 11 squares of 5 sites, and the
scene classes of two tiles of one pass can disagree. A picture of each square is drawn by a
probe for now, not by the product.

Open points from the comparison step: the earlier pass is only looked for inside the site's
period, so the first passes of a period are not compared. A patch must have 30 pixels, so
a small plume is not reported at all.

Open points from steps 9 and 10: the limits were set on the Stanford releases of 2021 near
Ehrenberg and of 2022 near Casa Grande, both in Arizona, so neither site can test them any
more. Step 11 ran them unchanged at a source near Hassi Messaoud, Algeria (Varon et al. 2021):
no dark patch on 12 passes before 9 October 2019, and one on 13 of 17 passes from 9 October to
30 November 2019. No metered release above about 7 t/h at a site the limits were not set on
is published, so a rate of error is still not known. On the Stanford releases of 2024 and 2025
(Reuland et al. 2025), all of 1.2 t/h or less, none was found; near Evanston, Wyoming no pass gave
a dark patch, and near Casa Grande 3 of 134 compared days did, counted as false.

Open points from the report step: a report covers the passes of one fetch run, so after
`fetch --newest` it covers one pass. The owner still has to read the Copernicus and NASA
terms named in `docs/LICENCE_REGISTER.md` before any report is sold.
