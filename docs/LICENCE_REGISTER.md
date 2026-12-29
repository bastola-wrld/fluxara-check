# Licence register

Every outside thing this product uses or refuses, and what its licence allows.

A row counts as CHECKED only after the owner has read the licence text himself and written
the date in the last column. Until then the row says where the claim comes from. Nothing
with the state NOT CHECKED may go into a paid report.

Filled on 23 December 2026 from the research report of that day, and from the pages that a
row or a note names as read. This is information, not legal advice.

## Inputs we plan to use

| Input | Used for | What the source says | May a paid report use it? | State |
|---|---|---|---|---|
| NASA EMIT plume product, version 002 (EMITL2BCH4PLM) | Reference observations | "Openly shared, without restriction", under NASA's data use and citation guidance. The record runs from 2022-08-09 to 2026-08-31 and is complete. [NASA page](https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-002) | Yes, by that statement. Cite the data set | Read on NASA's page on 23 Dec 2026. Owner to read the guidance |
| NASA EMIT enhancement product, version 003 (EMITL2BCH4ENH) | Periods after August 2026 | Not read yet. [NASA page](https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4enh-003) | Not known | NOT CHECKED |
| Sentinel 2 images (Copernicus) | Images of each site | Free, full and open. Shared results must carry the line "Contains modified Copernicus Sentinel data [year]". See note 1. [Legal notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice) | Yes, with the credit line | Reported by the research. Owner to read the notice |
| Copernicus Data Space (the catalogue and the download service) | Listing and fetching Sentinel 2 | Quotas read, see note 2. Service terms not read yet. [Quotas](https://documentation.dataspace.copernicus.eu/Quotas.html), [FAQ](https://documentation.dataspace.copernicus.eu/FAQ.html) | Not known | Terms NOT CHECKED |
| Element 84 Earth Search on AWS | A second source of Sentinel 2 | Terms not read yet | Not known | NOT CHECKED |
| Microsoft Planetary Computer | A mirror only, never the only source | The research found that its Sentinel 2 updates stopped for about two weeks in April 2026 | Not known | NOT CHECKED |
| ERA5 hourly data on single levels, Copernicus Climate Change Service, through the Climate Data Store, doi:10.24381/cds.adbb2d47 | The wind at a pass (step 15, D-067). The files stay in each wind run under data/ and are not handed out | The research of 28 December 2026 says ERA5 is under CC BY 4.0 since 2 July 2025, with the credit "Contains modified Copernicus Climate Change Service information [year]". The owner accepted the licence on the dataset page, or the API would have refused. Licence text not read yet. [Dataset page](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels) | Yes, if the licence page says CC BY 4.0, with the credit | NOT CHECKED |
| ECMWF open data, the IFS forecasts | Saving the wind of a pass on the day, from step 18 (D-071). Not used yet | The download of 28 December 2026 printed: "By downloading data from the ECMWF open data dataset, you agree to the terms: Attribution 4.0 International (CC BY 4.0). Please attribute ECMWF" | Yes, with credit to ECMWF, once the terms are read | NOT CHECKED |
| NASA GEOS-FP wind | Not used (D-071) | Terms not clear | Not known | NOT USED |
| Sherwin et al. 2023 data and code, github.com/esherwin/SatelliteTesting, commit 4d7c182 | The metered rates and on site winds of the Stanford releases of 2021, read from Data/matchedDF_Satellites_230130.csv (D-072). Numbers only; no file is copied into the repo | license.md in the repository is the MIT licence, copyright 2022 esherwin, read on 29 December 2026 | Yes, numbers with credit; a copy of the file would carry the MIT notice | MIT read in the repository on 29 Dec 2026 |
| cdsapi 0.7.7 (ECMWF) with ecmwf-datastores-client 0.6.0, and netCDF4 1.7.6 | Asking the Climate Data Store and reading its files (step 15) | The package metadata says Apache 2.0 for cdsapi and ecmwf-datastores-client, and MIT for netCDF4 and cftime | Yes, as libraries, not handed out | NOT CHECKED |
| A cloud mask model and its weights | Deciding if an image is usable | No model chosen yet | Not known | NOT CHECKED |
| Stanford controlled release data of 2021 and 2022 | Checking our detection limits | DOI and licence not confirmed yet | Not known | NOT CHECKED |
| Sherwin et al. 2024, Atmos. Meas. Tech. 17, 765, doi:10.5194/amt-17-765-2024 | The stack position and dates of the Stanford releases of 2022 near Casa Grande, for the test of step 10 | The article is under Creative Commons Attribution 4.0. Its data statement points to Zenodo, doi:10.5281/zenodo.10149991, and names no licence for the data. Only the article was used | Facts from the article, with credit | Article licence read on the journal page on 23 Dec 2026. Zenodo licence NOT CHECKED |
| Varon et al. 2021, Atmos. Meas. Tech. 14, 2771, doi:10.5194/amt-14-2771-2021 | The comparison method, and the position, period and plume counts of the source near Hassi Messaoud, for the test of step 11 | The article is under Creative Commons Attribution 4.0 | Facts from the article, with credit | Article licence read on the journal page on 23 Dec 2026 |
| Reuland et al. 2025, Stanford Digital Repository, doi:10.25740/qh001qt3946 | The date, overpass time, place and metered rate of the 106 Stanford releases of 2024 and 2025 timed to a Sentinel 2 pass, for the test of step 11 | The repository page says the work is under Creative Commons Attribution 4.0. Only the summary file of each Sentinel 2 release was read | Facts from the data, with credit | Licence read on the repository page on 23 Dec 2026, from a stored copy of 23 Nov 2026 |
| HITRAN line data, fetched from hitran.org through HAPI | Building the methane table of step 14 (D-061). The lines stay in data/methane and are not handed out | Terms not read yet. Cite Gordon et al., the HITRAN database paper of the edition served | Not known. The table built from it is used in kilograms and rates | NOT CHECKED |
| HAPI, the HITRAN Application Programming Interface 1.3.0.0 (package hitran-api) | Fetching HITRAN lines and working out cross sections, only when the table is built | Its start message says MIT license, Copyright 2021 HITRAN team, and asks to cite Kochanov et al. 2016, J. Quant. Spectrosc. Radiat. Transfer 177, 15-30, doi:10.1016/j.jqsrt.2016.03.005. It is not a dependency of the product | Not shipped in the product | NOT CHECKED |
| ESA spectral response of Sentinel 2 bands 11 and 12, from each product's metadata (MTD_MSIL1C.xml) | The methane table of step 14 | Part of the Sentinel 2 data, so under the Copernicus Sentinel data notice above | As for Sentinel 2 images | NOT CHECKED |
| Our own code | Everything else | Written for this product | Yes | The owner's |

Notes, from pages read on 23 December 2026:

1. The catalogue's own entry for Sentinel 2 Level-1C calls the licence "other", links the
   legal notice named above, names the European Commission as licensor and gives the credit
   "Copernicus Sentinel data [Year]".
   [Catalogue entry](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l1c)
2. The catalogue of the Copernicus Data Space answered every search without a login. The
   image files name a login. The quotas page gives a general user 12 TB of transfer a
   month, 4 connections at a time and 20 MB/s for each. After the 12 TB it is one
   connection at 1 MB/s. Its line of 2000 requests a minute carries a footnote that it
   applies to S3 only, so the page gives no such limit for the catalogue.

## Things we must not use in the product

| Thing | What the source says | State |
|---|---|---|
| Google Earth Engine, free tiers | Free tiers are for noncommercial work. Using them for commercial activity breaks the terms. Commercial plans cost money. [Access](https://developers.google.com/earth-engine/guides/access), [prices](https://cloud.google.com/earth-engine/pricing) | NOT ALLOWED |
| MARS-S2L and CH4Net weights | CC BY-NC-SA 4.0, which is noncommercial. [Package page](https://pypi.org/project/marss2l/0.2.14/) | NOT ALLOWED |
| The marss2l package code | LGPL 3.0 or later. Not used here. Read the licence before any use | NOT USED |
| Eucalyptus by Orbio Earth: code, weights and methods | PolyForm Noncommercial 1.0.0. Its licence file also says that some methods have patents pending. [Repository](https://github.com/Orbio-Earth/Project-Eucalyptus) | NOT ALLOWED |

## Credit lines to print

* Every picture made from a Sentinel 2 image: "Contains modified Copernicus Sentinel data [year]".
* Every report that lists Sentinel 2 images from the catalogue: "Copernicus Sentinel data [year]".
* Every use of EMIT plumes: the NASA citation for the data set, with its DOI 10.5067/EMIT/EMITL2BCH4PLM.002.
* The report of step 8 prints "Contains modified Copernicus Sentinel data [years]", because its
  comparison changes the images, the EMIT DOI, and a line that neither the European Union nor
  NASA has reviewed or endorsed it.
