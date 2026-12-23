# Test data

Real answers from NASA's search service and from the catalogue of the Copernicus Data
Space, recorded by the owner. NASA shares its data openly, without restriction. The
Copernicus entries are Copernicus Sentinel data 2026.

* `emit_cmr_granules.json` and `emit_cmr_newest.json`: the EMIT plume list, one plume each,
  recorded in 2026.
* `emit_enh_002.json` and `emit_enh_003.json`: the scene EMIT took over the first demo site
  on 22 September 2025, as versions 002 and 003 of the enhancement product describe it.
  Recorded on 23 December 2026. The two versions give different cloud cover (77 and 9) and
  different outlines for the same scene: the version 003 outline lies inside the version
  002 outline to within 2 m, and version 002 reaches up to 15.2 km further out.
* `s2_small_page1.json` and `s2_small_page2.json`: the first two pages of the catalogue's
  answer for the third demo site (31.8 north, 6.0 east), asked without a login on
  23 December 2026 with two images to a page so that the files stay small. They hold the
  passes of 23 and 21 December 2026, each as tiles 32SKA and 31SGR. Page 1 names page 2
  as its next page, and page 2 names a third.

* `s2_l2a_page1.json`: the first page of the catalogue's answer for Level-2A images of the
  third demo site, asked on 23 December 2026 with one image to a page. It holds the
  Level-2A image of tile 32SKA of 2026-12-21, made from the Level-1C image in
  `s2_small_page2.json`, with the same recording and strip start.
* `s2_tile_metadata_short.xml`: made for the tests from the real metadata file of tile
  32SKA of 2026-12-21, which the owner fetched with his login on 23 December 2026. The values
  are the real ones that the probe printed. The layout around them is shortened.

Seen in other answers of the same day, which are too large to keep here: for the pass of
2025-09-13T17:37:21Z over the first demo site the catalogue holds two Sentinel 2A images
each of tiles 13SGR and 14SKA, and for the fifth demo site it sent 18 images of tile 31VCD
whose outline does not hold the site. The tests make such cases from the real entries
above and say so where they do.

Tests read these files in place of asking NASA or the catalogue, so they run without a
network.
