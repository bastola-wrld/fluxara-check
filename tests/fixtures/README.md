# Test data

* `emit_cmr_granules.json` and `emit_cmr_newest.json` are real answers from NASA's search
  service for the EMIT plume list, recorded by the owner in 2026 and cut down to one plume
  each. NASA shares this data openly, without restriction.

Tests read these files in place of asking NASA, so they run without a network.
