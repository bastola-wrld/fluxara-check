# Test data

Real answers from NASA's search service, recorded by the owner. NASA shares this data
openly, without restriction.

* `emit_cmr_granules.json` and `emit_cmr_newest.json`: the EMIT plume list, one plume each,
  recorded in 2026.
* `emit_enh_002.json` and `emit_enh_003.json`: the scene EMIT took over the first demo site
  on 22 September 2025, as versions 002 and 003 of the enhancement product describe it.
  Recorded on 23 December 2026. The two versions give different cloud cover (77 and 9) and
  different outlines for the same scene: the version 003 outline lies inside the version
  002 outline to within 2 m, and version 002 reaches up to 15.2 km further out.

Tests read these files in place of asking NASA, so they run without a network.
