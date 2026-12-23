# Decisions

One line for each choice. A decision is changed by adding a new line, never by editing an
old one.

D-001 to D-016 were proposed by Claude on 23 December 2026. Committing this file means the
owner accepts them. Strike any he does not accept before the first commit.

| No | Date | Decision | Why |
|---|---|---|---|
| D-001 | 2026-12-23 | The product lives in this new private repository, separate from fluxara-bench. Nothing from here is copied into fluxara-bench | A clean history, and two bodies of work that never mix |
| D-002 | 2026-12-23 | First product: a Site Check with a statement of what could have been seen, delivered by hand as a report. Fallback: evaluation work for teams that build detectors | Recommended by the research report of 23 December 2026 |
| D-003 | 2026-12-23 | Only inputs that a paid report may use. No free tier of Google Earth Engine. No MARS-S2L, CH4Net or Eucalyptus weights | Their licences or terms forbid commercial use. See LICENCE_REGISTER.md |
| D-004 | 2026-12-23 | Files in, files out. No database server and no cloud hosting yet | It runs on one laptop until there is a reason to move |
| D-005 | 2026-12-23 | Python 3.12, uv, pytest and ruff, with the same pinned GitHub checks as fluxara-bench | Tools the owner already uses |
| D-006 | 2026-12-23 | Every fact about a data source sits in the code as a named value, with its source and the day it was read | A wrong or outdated fact can then be found and fixed in one place |
| D-007 | 2026-12-23 | Requests to outside services wait at most 60 seconds and are not retried yet. A failed run stops, says so, and keeps the pages it already received | Simple and honest for now. Add retries when real response times are known |
| D-008 | 2026-12-23 | A plume counts as near a site when its outline lies within 5 km. The distance is measured from the site to the outline and is 0 inside it. The radius can be changed for a run | A plume near a site is an observation near it. It is never said to come from the site |
| D-009 | 2026-12-23 | Every run writes into its own folder, data/runs/UTC time, with NASA's raw answers, one sorted table with its SHA-256 and a run record. A run folder is never reused | Any number in a report can be traced to the answer it came from |
| D-010 | 2026-12-23 | A site_id may use only letters, digits, spaces and . _ - and must start with a letter or digit | It is printed in tables that people open in spreadsheets, where other first characters can be read as a formula |
| D-011 | 2026-12-23 | The times EMIT looked at a site come from NASA's enhancement product, versions 002 and 003 together, joined by start time. A look is a scene whose outline holds the site, and the newer version's outline decides | For the one scene compared, the version 003 outline is a near square with sides of about 81 km that lies inside the version 002 outline to within 2 m, and about 16 percent of the version 002 outline lies outside it. Version 003 may not hold every older scene yet |
| D-012 | 2026-12-23 | Cloud cover is kept from both versions as NASA reports it and is not used to decide anything | For the scene of 2025-09-22T20:49:33Z version 002 says 77 and version 003 says 9 |
| D-013 | 2026-12-23 | A plume belongs to a look when both started within five minutes of each other | One pass over a site lasts seconds, and the next pass is at least one orbit later |
| D-014 | 2026-12-23 | Scenes are searched 30 km around the site | The version 003 entry of a scene must be found whenever its version 002 entry holds the site, or the older outline would decide. In the one scene compared, the version 002 outline reaches 15.2 km outside the version 003 outline. 30 km is about twice that and must be checked against more scenes |
| D-015 | 2026-12-23 | A look that only version 002 knows is kept and marked: the screen names its day, and granule_v003 is empty in emit_looks.csv | Its outline may be too wide, as it was for the one scene compared, so the site may lie outside the picture. Only the scene file itself can settle it |
| D-016 | 2026-12-23 | Days after the day of a run do not count as days on which EMIT could look | They had not happened when the run was made. How long NASA takes to publish a new scene is not measured yet |
