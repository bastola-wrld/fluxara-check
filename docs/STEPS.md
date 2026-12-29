# Steps

One section for each step of the build: the branch, what it adds, the files it changes, the
decisions it makes, how it was tested and what the first real run showed. Steps 1 to 3 were
committed straight to main. From step 4 on every step has its own branch and pull request.

## Step 1: the site list

* Commit: `f2a1a64` on main, "Start fluxara-check: site list and first EMIT record check"
* Command: `fluxara-check sites`
* Adds: reading and checking a site list, with every mistake named by its line, and the days
  on which NASA's EMIT plume list could hold an observation at all.
* Files: `sites.py`, `coverage.py`, `cli.py`, `examples/sites.csv`, the README, the licence
  register and the decisions list.
* Decisions: D-001 to D-007, D-010.

## Step 2: EMIT plumes near each site

* Commits: `efc0c1e` on main, "Site list, EMIT record check and EMIT plume search", and
  `ba7e798`, "List the secrets that later steps need" (`.env.example`)
* Command: `fluxara-check emit`
* Adds: the plumes in NASA's EMIT plume list within 5 km of each site, NASA's raw answers kept
  in a run folder, a sorted table with its hash and a run record.
* Files: `emit.py`, `geometry.py`, `tables.py`, `runs.py`, `cli.py`.
* Decisions: D-008, D-009.
* Real run, 23 December 2026: one plume near the first demo site on 2025-09-22.

## Step 3: the days EMIT looked at each site

* Commit: `cdfa6a5` on main, "The days on which EMIT looked at each site"
* Adds: every scene EMIT took over a site, from versions 002 and 003 of NASA's enhancement
  product, with each plume joined to the look it came from. Looks that only version 002 knows
  are kept and marked.
* Files: `emit_scenes.py`, `coverage.py`, `cli.py`.
* Decisions: D-011 to D-016.
* Tests: 173.
* Real run: EMIT looked at the first demo site on 2025-09-22 and at the second on 2026-08-25
  and 2026-08-29.

## Step 4: Sentinel 2 images over each site

* Branch: `step-4-sentinel-2`, commit `d563f4c`, "The Sentinel 2 images the catalogue holds
  of each site"
* Command: `fluxara-check s2`
* Adds: every Sentinel 2 image (Level-1C) the Copernicus catalogue holds of each site, asked
  without a login. Every outline is checked against the site. Overlapping tiles and tiles
  that come twice in one pass are all kept and counted.
* Files: `sentinel2.py`, `coverage.py`, `cli.py`, two real catalogue pages as test data.
* Decisions: D-017 to D-023.
* Tests: 233.
* Real run: 28, 60, 92, 38 and 18 images for the five demo sites. For the fifth site half of
  the images the catalogue sent do not hold the site.

## Step 5: login and the square around each site

* Branch: `step-5-fetch`, commit `337b745`, "Download the newest images and keep the square
  around each site"
* Command: `fluxara-check fetch`, with `--newest` and `--limit`
* Adds: login with the Copernicus account in `.env`, download of bands 11 and 12 and the
  tile's metadata, a square of 4 km around the site kept as a GeoTIFF, the moment the
  satellite saw the tile, and retries when the network drops. The token never leaves the
  Copernicus domain and is never written to a file.
* Files: `cdse.py`, `squares.py`, `sentinel2.py`, `cli.py`, `.env.example`, and rasterio in
  `pyproject.toml` and `uv.lock`.
* Decisions: D-024 to D-028.
* Tests: 265.
* Real run: 11 images, none failed. The site was seen 5.8 to 31.5 minutes after the start of
  the recording that the catalogue gives.

## Step 6: usable or not

* Branch: `step-6-judge`, commit `57dc197`, "Judge each square and pass: usable, cloud,
  water or no data"
* Adds: for each square its own Level-2A image, matched by recording, tile and strip start,
  and a verdict from the scene classes in the middle 1 km: usable, cloud, water or no data.
  A pass takes the worst verdict of its squares that have data.
* Files: `judge.py`, `sentinel2.py`, `cli.py`, a real Level-2A catalogue page as test data.
* Decisions: D-029 to D-033.
* Tests: 299.
* Probe, 23 December 2026: the first two demo sites clear, the third and fourth under cloud,
  the fifth open sea. The tile's cloud cover said 20 to 81 percent where the middle 1 km of
  the square had none, and two tiles of one pass in Algeria said 42 and 93 percent cloud over
  the same place.

## Step 7: a dark patch near the site, or not

* Branch: `step-7-mbmp`
* Command: `fluxara-check fetch`, which now compares every usable square
* Adds: each usable square compared with the newest usable earlier pass of the same tile
  and orbit (MBMP, Varon et al. 2021). Cloud, shadow, water and snow are left out over the
  whole square, hot spots such as flames are found, left out and listed, and a pixel only
  counts as dark where band 11 stayed the same. The result is a dark patch near the site,
  no dark patch near the site, or not compared with the reason.
* Files: `mbmp.py`, `cli.py`, tests for both.
* Decisions: D-034 to D-043.
* Tests: 334.
* Probe, 23 December 2026, first demo site, September 2025: 9 of 12 passes usable, the two
  tiles of each pass gave the same numbers, no dark patch at the site on 21 or 23 September
  around EMIT's plume of 22 September, and a hot spot 391 m from the site on 21 September
  with band 12 at 1.44 times band 11. Fields and irrigation circles made most of the
  strongly negative pixels.
* Check on the real squares: the first limits found two dark patches, one of them the warm
  edge of the flame 60 m from it. Bright patches, which the ground alone makes, reached 27
  pixels near the site. So 100 m around a hot spot is left out, and a dark patch needs 30
  pixels and must be bigger than the biggest bright patch of its square.
* Real run, 23 December 2026, first demo site: the newest pass of 28 September 2025 was
  compared with 23 September on both tiles, no dark patch near the site, noise 0.0166. A
  first run lost two sites to failed name lookups on the home network and was run again.

## Step 8: the one page report

* Branch: `step-8-report`
* Command: `fluxara-check report SITE_ID`
* Adds: a report for one site, written from the newest emit run and fetch run that can be
  trusted, with the runs passed over named and why. It gives the site, NASA's plume list,
  the days EMIT looked, the Sentinel 2 passes and verdicts, each comparison and the hot
  spots, then what it does not show and its sources and credit lines. It asks no service.
* Files: `report.py`, `cli.py`, tests for both.
* Decisions: D-044 to D-049.
* Tests: 358.
* Probe, 23 December 2026: the owner's Mac held 10 runs for the first demo site from 7
  versions of the code. Two fetch runs gave different answers for the same square, so the
  report only takes runs made from committed code by code that has every step it needs.

## Step 9: checked against known releases (in progress)

* Branch: `step-9-limit`
* Test data: the Stanford controlled releases of October and November 2021 near
  Ehrenberg, Arizona, with the metered rate of each Sentinel 2 overpass (Sherwin et al.
  2023, doi:10.1038/s41598-023-30761-2).
* First real check, 23 December 2026: the comparison of step 7 found none of the three
  releases it could compare (1.38, 3.52 and 5.09 t/h), against a clean pass from before the
  releases. The pictures show a narrow streak a few pixels south west of the stack on the
  release days, at 2 to 4 times the noise, which the limits of 30 pixels at 3 times the noise
  cannot count.
* Found on the way: 10 of the 18 squares were not judged because the catalogue answered 429
  Too Many Requests. Catalogue searches are now tried again (D-050).
* Second real check, after the fix: all 18 squares judged, 13 usable. 5 release days, each
  compared with two clean days, and 8 pairs of clean days. With the band 11 check of the
  product kept, the release of 7.36 t/h of 19 October made dark patches of 42 and 35 pixels
  within 500 m at 2 times the noise, but only 22 and 18 at 3 times. No clean pair had more than
  9 pixels within 500 m. Within 1 km the old rule counted fields of 181 and 116 pixels on pairs
  with no release, and bright fields of up to 3288 pixels elsewhere in the square would have
  hidden the release against one of the two clean days.
* So a dark patch now counts at 2 times the noise, with 30 pixels, within 500 m, held against
  the biggest bright patch within 500 m (D-051).
* The newest earlier pass of 29 October was 19 October, the day of the biggest release, and its
  plume showed as a bright patch of 28 pixels. A pass is now compared with the middle value of
  up to three earlier passes (D-052), and that patch fell to 4 pixels.
* What it found: the release of 7.36 t/h; none of 5.09, 3.52, 1.67 and 1.38 t/h. The report
  says so, and passes over fetch runs made with the old limits.
* Third real check, from committed code d4782e0: the report of the test site says dark patch
  near the site on 19 October, 47 pixels 20 m from the stack, against the middle of 14 October,
  9 October and 29 September, and no dark patch on the 10 other compared passes.
* Found on the way: emit took under a second for a period before EMIT's record, and the report
  started in the same second crashed on the taken folder name. Such a run now gets -2 after the
  time (D-053). The report also said "1 pixels"; it now says "1 pixel".
* Still to do: check the limits on releases they were not set on.

## Step 10: checked at a second site

* Branch: `step-10-holdout`
* Test site: the Stanford controlled releases of 10 October to 30 November 2022 near Casa
  Grande, Arizona, stack at 32.8218205, -111.7857730 (Sherwin et al. 2024,
  doi:10.5194/amt-17-765-2024). Every release there was about 1.5 t/h or less, so none is
  expected to show, and any dark patch near the site is a false one.
* First real check, 23 December 2026, with the limits of step 9: 29 passes, 24 usable, 22
  compared. 3 had a dark patch near the site: 4 October (117 pixels, mostly beyond 500 m, the
  edge of a band that crosses the whole square), 9 October (49 pixels, 300 m east) and 3
  November (99 pixels along the edge of a cloud shadow). The first two lay before any release.
* Under all three, band 11 moved by 1.16 to 1.44 times its noise. Under the release of 7.36 t/h
  of 19 October 2021 at Ehrenberg it moved by 0.35 times. A patch now counts only where band
  11 under it moved by no more than its noise (D-054), and pixels within 100 m of cloud or
  shadow are left out (D-055). In a probe of both sites together this left the release of
  7.36 t/h and no false patch.
* What it costs: Casa Grande was meant as a site the limits were not set on. Now it set them
  too, so the limits still need a third site.
* Found on the way: the text at the end of fetch still said a square is compared with the
  newest earlier pass, not the middle of up to three. Fixed.
* Second real check, from committed code d030475: at Ehrenberg the release of 7.36 t/h of 19
  October 2021 is still a dark patch near the site (48 pixels), and no other pass is. At Casa
  Grande no pass is: 4 and 9 October are named as dark patches where band 11 changed too, not
  counted. But 3 November, 42 percent cloud or shadow, was also an earlier pass of the clear
  passes of 8, 13 and 18 November, and with 100 m around its cloud they kept only 36.9 percent
  clear ground and were not compared.
* So an earlier pass that would leave less than half the square clear is passed over, and the
  next older one taken (D-056).
* Found on the way: report took a fetch run made before D-056 when it was the newest usable
  one, and stopped on its missing column cloudy_reference_days. Such runs are now passed over
  and named, as older runs were before.

## Step 11: checked at a third site

* Branch: `step-11-third-site`
* No third controlled release that Sentinel 2 can see is published with open data. The 2025
  test of Stanford had releases of up to 1.18 t/h, again near Casa Grande. So the third site
  is a source near Hassi Messaoud, Algeria, at 31.6585, 5.9053, that Varon et al. 2021
  (doi:10.5194/amt-14-2771-2021) saw on 101 of 121 passes from 9 October 2019 to 9 August
  2020, at 2.6 to 59.1 t/h. It has no meter, and the paper gives no plume for each day.
* The limits were not changed for it (D-057).
* Real check, 23 December 2026, from committed code fed7284: none of 12 passes from 27 August to
  6 October 2019 gave a dark patch. From 9 October to 30 November 2019, 13 of 17 passes did,
  all within 500 m. The paper shows a plume on 20 November; the comparison found a patch of
  508 pixels 20 m from the site that day. The patch of 3 November lay 440 to 481 m away and
  was the weakest, so it may be ground.
* The site lies where two tiles overlap, 31SGR and 32SKA. Each pass is compared once on each
  tile, and the two agreed on every pass. The report counts the pass once.
* Found on the way: the paper on the Stanford releases of 2022 was cited as Chen et al. 2024.
  Its first author is Sherwin. Fixed in the code and the docs; the pull request of step 10
  still says Chen.
* Part two, 26 December 2026, from committed code 3d552d9: the Stanford releases of 2024 and
  2025 (Reuland et al. 2025, doi:10.25740/qh001qt3946, CC BY 4.0). A probe read the summary
  file of each of the 106 releases timed to a Sentinel 2 pass: 9 near Evanston, Wyoming, at
  41.276075, -110.93061, from 9 August to 13 October 2024, and 97 near Casa Grande at
  32.821749, -111.785795, from 14 November 2024 to 29 December 2025, all of 72 to 1184 kg/h.
* Evanston, a place the limits were not set on: 13 compared passes, 8 of them during a release,
  no dark patch. Two patches where band 11 changed too, on 4 and 29 August, were not counted.
* Casa Grande: 134 compared days, 71 of them during a release. A dark patch on 30 September
  (release of 206 kg/h), 2 October (no release) and 3 October 2025 (release of 454 kg/h), 45 to
  141 m from the site. None of the 9 releases of 1 t/h or more was found, so the three are one
  change of the ground over four days, counted as false (D-058).
* The release table names the passes with a Sentinel 2 release only. Stanford also released
  for other satellites, so a pass without one is not known to be clean.
* fetch takes at most 100 images, so the 14 months near Casa Grande ran as three periods that
  overlap by about three weeks, as casagrande-2025a, b and c.

## Step 12: a report a person can read

* Branch: `step-12-plain-report`
* A report on a real site has no release log to check against, so a dark patch there has to
  read as a sign to look closer, not as a finding (D-059).
* The report now opens with "In short": how many clear days were compared, the days with a
  dark patch, and what EMIT saw. With no dark patch it says that small plumes can be missed.
* Under each dark patch a line says what would back it up: the next clear pass of the same
  tile, and EMIT on the same day. It does not change whether a patch is counted.
* The words are kept plain on purpose, for a reader who is not a scientist.

## Step 13: pictures in the report

* Branch: `step-13-pictures`
* A probe drew seven kept squares as pictures on 26 December 2026: band 12 on the left, the
  comparison on the right, the site and the 500 m ring marked.
* What they showed: at Ehrenberg on 19 October 2021 and Hassi Messaoud on 20 November 2019 a
  blue streak starts at the site, as a plume does. The false patches at Casa Grande on 30
  September and 2 October 2025 are a blob on the edge of a field, in the same place both days.
  Hassi Messaoud on 3 November 2019, counted only 440 to 481 m away, shows a thin streak from
  the site out past the ring, and 16 October 2019, not counted, shows a thin one too. A person
  looking at the picture sees what the limits alone cannot.
* So the report now shows a picture for each pass with a dark patch and for the newest
  compared pass (D-060). Of two tiles of one pass, the first by name is shown.
* The pictures are drawn with rasterio, which the project already has, from the squares fetch
  kept. Nothing is downloaded and no library is added.
* The report is also written as report.html, with each picture inside it as a PNG, so it is
  one file to open or send.
* The limits were not changed for what the pictures show.

## Step 14: from a darkening to methane

* Branch: `step-14-methane-amount`
* Why: an emission rate needs the kilograms of methane in a plume, and the comparison only
  gives a fraction (band 12 darker by a few percent). Varon et al. 2021 turn the fraction into
  methane with a radiative transfer model, and step 14 does the same.
* A probe on 27 December 2026 read the product metadata of one image from each of Sentinel 2A,
  2B and 2C, and found ESA's spectral response of bands 11 and 12 there, at 1 nm. Band 12 is
  centred at 2202.4, 2185.7 and 2191.3 nm, which is why the satellites differ in how much
  methane darkens them. The responses reach further than the band windows first asked for,
  so the windows were widened (5900 to 6550 and 4250 to 4900 cm-1).
* The same probe read the sun and view angles in the tile metadata, on a 5 km grid, with one
  view grid per detector, empty outside the strip that detector sees. On the December 2025
  passes over tile 12SVB the sun was 58 degrees from overhead.
* It also fetched the lines of methane, water and carbon dioxide from HITRAN through HAPI
  (12,620 and 32,834 methane lines in the two windows, 3 to 7 seconds each), and one cross
  section over band 12 took 3.4 seconds.
* Part 1 (this commit): methane.py builds the table (D-061, D-062), checks it against Varon et
  al. 2021 (D-063) and keeps it out of git (D-064). The table is built on the owner's Mac with
  `uv run --with hitran-api fluxara-check methane-table`.
* The first build (14 minutes) failed the check: with the extra methane in the lowest 500 m it
  gave -0.0378 for Sentinel 2A and -0.0292 for 2B against Varon et al.'s -0.029 and -0.022.
  Their values are for a doubled column, so the check now spreads the extra methane like the
  background and compares their band 12 alone values too (D-065). The cross sections are kept,
  so a new build takes about a minute.
* The second build (12 minutes) passed. With their band windows and a doubled column, band 12
  alone and the band 12 against band 11 change came out -0.0366 and -0.0312 on Sentinel 2A
  (theirs -0.035 and -0.029) and -0.0293 and -0.0241 on 2B (theirs -0.027 and -0.022): ours
  is 4 to 10 percent stronger, so amounts from the table may read up to about 10 percent low.
  With the extra methane in the lowest 500 m, as the table has it, the change is -0.0384 on
  2A, -0.0294 on 2B and -0.0326 on 2C with ESA's responses.
* The angle reader was run on the three tile metadata files of December 2025: at the tile
  centre it gave the files' own mean sun and view angles (58.153 and 9.990 degrees on 2A).
* Part 2: fetch keeps the sun and view angles at the site and the pixels of each dark patch,
  the site list may give the ground height (elevation_m), and the report gives under each dark
  patch the methane that would explain it, in kg (D-066), or why there is none.
* Real data check on 28 December 2026, Ehrenberg on 19 October 2021 (the release metered at
  7.36 t/h), Sentinel 2B with the sun 46.0 and the view 10.8 degrees from overhead: about 190 kg
  in the 48 pixels of the patch, at most 1.21 mol/m2 in one pixel, at sea level as the site list
  gives no height. The range written down before the run was 50 to 300 kg. By hand, the patch's
  mean darkening of 2.9 percent and the table's slope give about 0.6 mol/m2 a pixel, as the
  report does. With the metered rate this mass would mean an effective wind of about 1.5 m/s;
  whether that holds is for step 17, with the wind measured on site.

## Step 15: the wind at a pass

* Branch: `step-15-wind`
* Why: a rate in tonnes per hour is the methane of a plume times the wind that carries it
  away. Step 14 gives the methane; step 15 gives the wind, and step 16 joins them.
* A probe on 28 December 2026 asked both services with the owner's key. The Climate Data
  Store sent ERA5 for Ehrenberg on 19 October 2021 in 23 seconds: a 0.25 degree grid, hourly,
  with the wind, the surface pressure and the version of each hour. At the nearest grid point
  the wind at 18:00 was 2.86 m/s and at 19:00 2.71 m/s, from about 340 degrees. ECMWF's open
  data server sent the newest forecast (12 UTC, eight hours old) but no longer held the runs of
  four and five days before, so it is left to step 18 (D-071).
* By hand from the probe: the wind at the pass, 18:14 UTC, about 2.82 m/s, with Varon et
  al.'s effective wind of 0.33 times it plus 0.45, and the 190 kg patch of 138.6 m across, gives
  about 6.8 t/h against the 7.36 t/h metered. One release does not make a method; step 17
  tests it.
* New `wind.py` and the command `fluxara-check wind <site>`: for each dark patch of the fetch
  run a report would use, the ERA5 wind at the site at the pass, blended over the four grid
  points and the two hours around it (D-067), marked calm below 2 m/s (D-068), with its version,
  request, file and hash (D-069), in wind.csv of a new run folder.
* The report gives the wind under each dark patch, names the wind run in its sources and
  credits the Copernicus Climate Change Service (D-070). It works out no rate yet.
* Tests use made up ERA5 files whose wind changes in a straight line with place and time, so
  the blended wind is known exactly. Deliberate breaks of the time weights, the place weights,
  the direction and the calm limit each fail a test.
* Real data check on 29 December 2026, Ehrenberg on 19 October 2021 (metered 7.36 t/h): wind run
  20261228T203039Z gave 2.82 m/s from 344 degrees, north-northwest, from final ERA5 (expver 0001
  for both hours), with a surface pressure of 99020 Pa. Written down before the run: 2.0 to 3.5
  m/s from 320 to 360 degrees. The report gives it under the dark patch and credits the Copernicus
  Climate Change Service. The Climate Data Store kept this new request in its queue overnight, so
  a new request can wait hours. By hand, with the 190 kg of step 14 and Varon et al.'s effective
  wind, this gives about 6.8 t/h, 7.5 percent below the metered rate; step 16 builds the rate and
  step 17 tests it.

## Step 16: the rate

* Branch: `step-16-rate`
* Why: a buyer asks how much, in tonnes per hour. Step 14 gave the methane under a patch and
  step 15 the wind; step 16 joins them with Varon et al.'s method and says how sure it is.
* Checked first on 29 December 2026, from the papers: Ueff = 0.33 U10 + 0.45 m/s is Varon et
  al. 2021, Eq. 8; Q = IME x Ueff / L is their Eq. 7 and Varon et al. 2018, Eq. 8, with L the
  square root of the mask's area (2018, Eq. 11). Their mask is not ours and their wind was
  GEOS-FP, not ERA5 (D-073).
* Also checked in Sherwin et al.'s own data: our metered rates were about one minute means; the
  paper uses five minute means, so 19 October 2021 is 7.18 t/h, not 7.36 (D-072). The anemometer
  on site gave 1.97 m/s for that pass (five minute mean), where ERA5 gave 2.82. With the on site
  wind the 190 kg of step 14 would give about 5.4 t/h, 24 percent low, and the wind would be
  under our calm limit. Step 15's close match came partly from ERA5's stronger wind. The Harvard
  team, using Varon et al.'s method, was 43 percent low with model wind and 21 percent low with
  the on site wind for the same pass.
* New `rate.py`: the rate, and a one standard deviation range from the wind, the Ueff formula,
  the methane table and the scene (D-074). No rate without an amount, a wind, or above 2 m/s
  (D-075).
* The wind is now taken at the tile's own sensing time (D-076), and `wind` prints a line before
  each request and after each file (D-077).
* The report gives the rate under each dark patch, with its range and parts, and says it is an
  estimate from one picture and a weather model's wind.
* Tests work the rate out by hand, check the scene spread on noise of known size and every
  reason for no rate. Deliberate breaks of the effective wind, the size of the patch, the wind
  part, the patch kept out of the scene and the scene spread each fail a test.
* Real data check on 29 December 2026, Ehrenberg on 19 October 2021 (metered 7.18 t/h, five
  minute mean): wind run 20261229T084347Z took the wind at the tile's sensing time, 18:24:58 UTC,
  and gave 2.80 m/s from 344 degrees, final ERA5; the request came back in 2 s. Report run
  20261229T084350Z gave about 6.7 t/h, likely between 2.3 and 11.1 t/h (the wind 60, the formula
  20, the table 10, the scene 12 percent). Written down before the run: 2.6 to 3.0 m/s, 6.3 to
  7.2 t/h, the low end 1 to 3 and the high end 10 to 13 t/h, with 7.18 inside. All held. The
  rate is 7 percent below the metered one, but with the on site wind it would be about 24
  percent below, so step 17 must test the wind before this agreement means much.

## How a step is done

1. A probe on the owner's Mac asks the real service, and its answers are kept.
2. The code is written against those answers and tested offline, including deliberate breaks
   of the code that the tests must catch.
3. The owner pastes the blocks on a new branch, runs the hash check and the tests, runs the
   command for real and commits.
4. A pull request with the text of the step is opened and merged when the checks are green
   and the step has been checked on real data. Step 7 was merged once too early, as pull
   request 4, and its limits were fixed in pull request 5.
5. The step gets its section in this file.
