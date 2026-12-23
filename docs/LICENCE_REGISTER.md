# Licence register

Every outside thing this product uses or refuses, and what its licence allows.

A row counts as CHECKED only after the owner has read the licence text himself and written
the date in the last column. Until then the row says where the claim comes from. Nothing
with the state NOT CHECKED may go into a paid report.

Filled on 23 December 2026 from the research report of that day. This is information, not
legal advice.

## Inputs we plan to use

| Input | Used for | What the source says | May a paid report use it? | State |
|---|---|---|---|---|
| NASA EMIT plume product, version 002 (EMITL2BCH4PLM) | Reference observations | "Openly shared, without restriction", under NASA's data use and citation guidance. The record runs from 2022-08-09 to 2026-08-31 and is complete. [NASA page](https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-002) | Yes, by that statement. Cite the data set | Read on NASA's page on 23 Dec 2026. Owner to read the guidance |
| NASA EMIT enhancement product, version 003 (EMITL2BCH4ENH) | Periods after August 2026 | Not read yet. [NASA page](https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4enh-003) | Not known | NOT CHECKED |
| Sentinel 2 images (Copernicus) | Images of each site | Free, full and open. Shared results must carry the line "Contains modified Copernicus Sentinel data [year]". [Legal notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice) | Yes, with the credit line | Reported by the research. Owner to read the notice |
| Copernicus Data Space (the download service) | Fetching Sentinel 2 | Service terms and quotas not read yet. [FAQ](https://documentation.dataspace.copernicus.eu/FAQ.html) | Not known | NOT CHECKED |
| Element 84 Earth Search on AWS | A second source of Sentinel 2 | Terms not read yet | Not known | NOT CHECKED |
| Microsoft Planetary Computer | A mirror only, never the only source | The research found that its Sentinel 2 updates stopped for about two weeks in April 2026 | Not known | NOT CHECKED |
| Wind data (NASA GEOS-FP or ECMWF ERA5) | Emission rates | Terms not read yet | Not known. This blocks every emission rate in a paid report | NOT CHECKED |
| A cloud mask model and its weights | Deciding if an image is usable | No model chosen yet | Not known | NOT CHECKED |
| Stanford controlled release data (2021, 2022, 2025) | Checking our detection limits | DOI and licence not confirmed yet | Not known | NOT CHECKED |
| Our own code | Everything else | Written for this product | Yes | The owner's |

## Things we must not use in the product

| Thing | What the source says | State |
|---|---|---|
| Google Earth Engine, free tiers | Free tiers are for noncommercial work. Using them for commercial activity breaks the terms. Commercial plans cost money. [Access](https://developers.google.com/earth-engine/guides/access), [prices](https://cloud.google.com/earth-engine/pricing) | NOT ALLOWED |
| MARS-S2L and CH4Net weights | CC BY-NC-SA 4.0, which is noncommercial. [Package page](https://pypi.org/project/marss2l/0.2.14/) | NOT ALLOWED |
| The marss2l package code | LGPL 3.0 or later. Not used here. Read the licence before any use | NOT USED |
| Eucalyptus by Orbio Earth: code, weights and methods | PolyForm Noncommercial 1.0.0. Its licence file also says that some methods have patents pending. [Repository](https://github.com/Orbio-Earth/Project-Eucalyptus) | NOT ALLOWED |

## Credit lines to print

* Every picture made from a Sentinel 2 image: "Contains modified Copernicus Sentinel data [year]".
* Every use of EMIT plumes: the NASA citation for the data set, with its DOI 10.5067/EMIT/EMITL2BCH4PLM.002.
