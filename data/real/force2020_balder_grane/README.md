# Real well logs: ten wells from the FORCE 2020 release (Norwegian North Sea)

These are real logs, not synthetic. They are a small subset of a published, openly licensed
dataset, cut down so they can ship with the repository (4.9 MB in total).

| | |
|---|---|
| Source | Bormann, P., Aursand, P., Dilib, F., Manral, S., & Dischington, P. (2020). *FORCE 2020 Well well log and lithofacies dataset for machine learning competition* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.4351156 |
| Licence | CC BY 4.0 (as stated on the Zenodo record). The Zenodo record states that the original well log data come from the Norwegian government under the Norwegian Licence for Open Government Data (NLOD) 2.0. |
| Files used | `LAS_files_Force_2020_all_wells_train_test_blind_hidden_final.zip`, `NPD_Lithostratigraphy_groups_all_wells.xlsx`, `NPD_Lithostratigraphy_member_formations_all_wells.xlsx` |
| Project page | https://github.com/bolgebrygg/Force-2020-Machine-Learning-competition |
| How it was cut | `scripts/make_force2020_subset.py` (re-runnable from the Zenodo files) |

Attribution when reusing these files: "Contains data from the FORCE 2020 well log and
lithofacies dataset (Bormann et al. 2020, CC BY 4.0), originally from the Norwegian Offshore
Directorate (NLOD 2.0); subset prepared by well-log-toolkit."

## What is here

| File | Content |
|---|---|
| `*.las` (10 files) | LAS 2.0, one per wellbore: 25/7-2, 25/8-5 S, 25/8-7, 25/9-1, 25/10-9, 25/10-10, 25/11-5, 25/11-15, 25/11-19 S, 25/11-24 |
| `tops.csv` | 239 NPD lithostratigraphic tops (groups and formations) for the same wells: `well_id, surface, level, md, tvdss, x, y, interpreter` |
| `params.json` | interpretation parameters used by `examples/gis_demo.py` (placeholders, see below) |

Curves kept: GR, RHOB, NPHI, RDEP (read as RT), RMED, DTC, PEF, CALI, BS, DRHO, the FORCE
lithology label and its confidence, and the position curves X_LOC, Y_LOC, Z_LOC. Not every
well has every curve (25/7-2 has no neutron log; density covers only part of the interval in
25/8-7 and 25/9-1).

## Changes from the source

* Depth range: only the Paleogene interval, from 60 m above the NPD top of the Rogaland Group
  to 20 m below the top of the Shetland Group. Sample values are unchanged.
* Header items added: `CRS`, `X`, `Y`, `LAT`, `LON`, `EKB`, and a note in the `~Other` section.
* Curves dropped: ROP, mud weight, shallow resistivity, SP and a few others.

## Coordinates: how they were checked

The source has no CRS in the files. The starter notebook calls X_LOC / Y_LOC "UTM"
coordinates. Comparing them with the Norwegian Offshore Directorate's FactPages shows they
are ED50 / UTM zone 31N (EPSG:23031):

| Wellbore | FactPages (ED50, UTM 31) | X_LOC / Y_LOC, shallowest sample |
|---|---|---|
| 25/11-15 | E 470534.45, N 6560840.35; KB 24.0 m | E 470534.22, N 6560841.0; KB from DEPTH_MD + Z_LOC: 23.5 m |
| 15/9-13 (not in this subset) | E 437653.70, N 6470978.02; KB 25.0 m | E 437642.2, N 6470975.5; 25.0 m |

`X`, `Y`, `LAT` and `LON` in the headers are the shallowest sample of the source file (close
to the wellhead). LAT / LON (WGS 84) were converted with pyproj's default ED50 to WGS 84
transformation, which is accurate to a few metres; use a regional transformation if that
matters. `EKB` is DEPTH_MD + Z_LOC at the shallowest sample; it is within 0.5 m of the
FactPages value for the wells checked, but check it before using it for depth conversion.

## Interpretation parameters (placeholders)

`params.json` sets GR baselines from each well's 5th and 95th percentile, Rw = 0.05 ohm.m,
a = 1, m = n = 2, sandstone matrix 2.65 g/cc and cutoffs Vsh <= 0.4, porosity >= 0.10,
Sw <= 0.6. None of these come from core or water analyses for these fields. The resulting
net pay is a demonstration of the workflow, not a reserves-grade number.
