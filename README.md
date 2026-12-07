# well-log-toolkit

Open-source tools to read, check, interpret and learn from well logs. It loads LAS files with vendor curve names mapped to one standard set, runs quality control and standard deterministic petrophysics (shale volume, porosity, Archie water saturation, Pickett plot, net pay), and applies machine learning (facies and missing-curve prediction) scored only on wells the model has never seen. Each LAS file becomes a point on a map, linked to its zones, formation tops, depth samples and composite log picture, in one GeoPackage for ArcGIS Pro and QGIS.

![CI](https://github.com/mvittorio-dev/well-log-toolkit/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

![composite](docs/figures/composite.png)

## Background

Well logs are the main record of what lies below a wellhead, and many public archives release them as LAS files (for example, national data repositories and state geological surveys). Commercial interpretation suites are expensive, which shuts out students, small operators, regulators and researchers. This toolkit is a scriptable alternative in which every equation and parameter is visible. It also avoids a common machine-learning mistake: it never reports accuracy from a random split of samples taken from the same wells.

## What it does

| Step | Module | Details |
|---|---|---|
| Read / write LAS | `io.py` | LAS 2.0 via [lasio](https://github.com/kinverarity1/lasio); vendor mnemonics (ILD, LLD, RDEP, AT90 → `RT`; RHOZ → `RHOB`; TNPH → `NPHI` …) mapped to canonical names; LAT/LON read from the header |
| Quality control | `qc.py` | coverage, physically impossible values, spikes (resistivity on a log scale), bad hole from caliper vs bit size; cleaning sets bad samples to missing and never invents values |
| Petrophysics | `petro.py` | shale volume from GR (linear or Larionov); density, neutron-density (with gas flag) and Wyllie sonic porosity; Archie Sw; Pickett-plot fit of `m` and `a·Rw`; net reservoir / net pay cutoffs; zone summaries with N/G and HPHIH |
| Machine learning | `ml.py` | facies classification and missing-curve (e.g. sonic) prediction with random forests, leave-one-well-out validation |
| Plots | `plots.py` | composite log display, Pickett plot |
| Location | `io.py` | well position from LAT/LON, or projected X/Y (header or X_LOC/Y_LOC curves) with a CRS, converted to WGS 84; KB elevation; well path |
| GIS package | `gis_package.py` | one GeoPackage: `wells` points plus `zones`, `tops` and `log_samples` tables related by `well_id`, with paths to each LAS file and composite log PNG |
| Maps | `maps.py` | wells coloured by net pay with each well's logs beside the map |
| GIS services | `gis_layers.py`, `integrations/` | wells layer as an OGC API feature service, exports, and ArcGIS Pro / QGIS / GeoLibre plug-ins |
| Synthetic wells | `synthetic.py` | forward-modelled logs with known porosity, Sw and facies, so every step can be tested |

## Quick start

```bash
pip install -e ".[dev]"
python examples/demo.py                    # synthetic field: QC, Pickett, net pay, blind-well ML
python examples/gis_demo.py                # 10 real North Sea wells: LAS -> interpretation -> GeoPackage -> map
welllog qc my_well.las
welllog interpret my_well.las --params params.json     # writes my_well.interp.csv
welllog plot my_well.las --out my_well.png
welllog package my_las_folder/ --out out/wells.gpkg --map out/map.png   # needs pip install ".[gis]"
```

`params.json` holds the interpretation choices (any `petro.Params` field), for example
`{"gr_clean": 25, "gr_shale": 135, "rw": 0.04, "m": 2.0, "n": 2.0, "phi_cut": 0.1}`.
Record it with the results.

### Demo results (synthetic, known truth)

- **Pickett fit** on samples below the water contact: m = 1.81 and a·Rw = 0.074, against true values of 2.00 and 0.050. Noise in log-derived porosity alone biases the estimate, which is why `m` should be checked against core where available.
- **Net pay** with those fitted parameters is 120 m, against a true 155 m. The gap shows how sensitive net pay is to `m` and `Rw`. The tests check that, with the true parameters, interpretation recovers porosity within 0.03 and clean-sand Sw within 0.06 on average.
- **Leave-one-well-out:** facies accuracy is 0.94 and the sonic-prediction R² is 0.98. The synthetic facies are far easier to separate than real rocks; on real data expect much lower facies scores (the SEG contest cited below is a realistic benchmark).

![pickett](docs/figures/pickett.png)

## How logs connect to GIS

A LAS file is a table of measurements against depth in one borehole. A GIS works with
features that have a location. The link between the two is the well: its location sits in
the LAS header, and everything computed from the logs is attached to that location through
one key, `well_id` (the UWI).

```mermaid
flowchart LR
    A["LAS files<br/>(one per well; header: UWI, X/Y + CRS or LAT/LON, KB)"] --> B["read_las<br/>location to WGS 84"]
    B --> C["QC + interpretation<br/>Vsh, porosity, Sw, pay flags"]
    T["tops.csv<br/>(well_id, surface, md)"] --> D
    C --> D["build_package"]
    D --> W["wells (points)<br/>pay summary, QC,<br/>las_path, log_png"]
    D --> Z["zones (table)"]
    D --> P["tops (table)"]
    D --> S["log_samples (table)"]
    D --> G["logs/WELL.png<br/>composite log"]
    W -. "well_id 1:N" .-> Z
    W -. "well_id 1:N" .-> P
    W -. "well_id 1:N" .-> S
    W -. "log_png path" .-> G
    W --> M["map: QGIS, ArcGIS Pro,<br/>GeoPandas, wells_map.png"]
```

In words:

1. **Location.** `read_las` takes LAT/LON from the header, or projected X/Y with a CRS
   (header items, or the X_LOC/Y_LOC position curves of the FORCE 2020 files) and converts
   them to WGS 84. Files without a location are left off the map and reported.
2. **One feature per well.** The `wells` layer has one point per LAS file with the pay
   summary, QC flags, native coordinates and CRS, KB elevation, and two paths relative to
   the GeoPackage: `las_path` (the source LAS file) and `log_png` (a composite log picture).
3. **Related tables.** `zones` (net pay per formation), `tops` and `log_samples` hold many rows
   per well and carry `well_id`. In the GIS this is a one-to-many relationship: select a well,
   see its zones and samples. [`integrations/README.md`](integrations/README.md) shows how to
   set it up in QGIS (Project > Relations, actions, map tips) and ArcGIS Pro (relates,
   relationship classes, attachments), and the QGIS plug-in and ArcGIS Pro toolbox do it
   for you.

```bash
python examples/gis_demo.py
# or: welllog package data/real/force2020_balder_grane --out out/wells.gpkg --map out/map.png
```

The demo writes [`docs/sample_outputs/well_package/`](docs/sample_outputs/well_package/):
`wells.gpkg` (four layers), `wells.geojson` (GitHub draws it as a map), `wells.csv` and
`logs/*.png`.

![wells map](docs/figures/wells_map.png)

**What the figure shows.** Ten real exploration and appraisal wells around the Balder, Grane
and Jotun fields in the Norwegian North Sea, spread over about 40 km from north to south. Left:
surface locations in ED50 / UTM zone 31N, coloured by net pay computed from the logs over
the Paleogene interval (top Rogaland Group to top Shetland Group). Right: the same wells,
numbered as on the map, with gamma ray, deep resistivity and the pay flag against measured
depth, and the NPD group tops dashed. Well 8 (25/11-15, the Grane discovery well) has the
thickest pay, 45 m, almost all in the Heimdal Formation, where resistivity rises above
100 ohm.m over a clean sand. Wells 2, 5 and 6 have 15-31 m. Wells marked * carry a QC note:
25/7-2, 25/11-5 and 25/8-5 S have washouts over 20-50% of the interval, and density covers only part of the interval in 25/8-7
and 25/9-1, so a zero there means "not enough good data", not "no hydrocarbons".

**Implications.** The map answers "where is the pay?", the thumbnails answer "why does the
program think so?", and the GeoPackage lets a GIS user go from one to the other without
leaving the map. Net pay here depends on placeholder parameters (Rw 0.05 ohm.m, m = n = 2,
GR baselines from each well's 5th and 95th percentiles): a different Rw moves wells across
the colour scale, so treat the map as a screening view until Rw and the cutoffs are tied to
water samples and core. As a check against human interpretation, 63% of the samples flagged
as net reservoir are labelled sandstone by the FORCE interpreters, and 59% of their sandstone
samples are flagged; the gap is mostly thin or shaly sands and intervals with poor density data.

**Limits of the map.** The dots are surface locations. Two wells are deviated (25/8-5 S and
25/11-19 S reach the interval 0.3-0.4 km from the surface location, attribute `offset_m`); at
this scale that is a dot's width, but for detailed work map the zone intercepts, whose x/y
are in the `tops` table. Ten wells are too few to contour pay between them.

### Real data used

Ten LAS files, trimmed to the Paleogene interval, from the FORCE 2020 well log and lithofacies
dataset (Bormann et al. 2020, CC BY 4.0; original data from the Norwegian Offshore Directorate
under NLOD 2.0), with the NPD formation tops from the same release. The coordinates in those
files have no CRS; comparing them with the Directorate's FactPages shows they are ED50 / UTM
zone 31N (EPSG:23031). Source, licence, the changes made and that check are in
[`data/real/force2020_balder_grane/README.md`](data/real/force2020_balder_grane/README.md).
Background land is Natural Earth (public domain). The SEG 2016 contest wells cited below were
considered but not used: their repository says the data are not openly licensed, and they
have no coordinates.

## GIS services: ArcGIS Pro, QGIS and GeoLibre

`welllog serve --data <folder of LAS files>` publishes the wells layer (net pay, N/G, pay porosity and Sw, and curves available per well) as an OGC API – Features service on port 8082. Without `--data`, it serves the synthetic demo field, flagged `synthetic`.

- **ArcGIS Pro:** Insert > Connections > Server > *New OGC API Server*, or the toolbox `integrations/arcgis_pro/WellLogToolkit.pyt`.
- **QGIS:** a *WFS / OGC API – Features* connection, or the plugin in `integrations/qgis/`.
- **GeoLibre:** the plugin in `integrations/geolibre/well-log-toolkit/`, or open an export: `welllog export layers/ --data las/ --format parquet` (GeoJSON needs no extra packages; GeoPackage, GeoParquet and FlatGeobuf need `pip install ".[gis]"`).

This service publishes the wells layer only; for the related tables and log pictures use the
GeoPackage above. Wells whose LAS file has no usable location are left off the map and listed in the layer's `skipped` field. See [`integrations/README.md`](integrations/README.md).

## Limits

- Archie's equation applies to clean rock. In shaly sands it overestimates Sw, so use a shaly-sand model there (planned) and treat the shaly-sand results as approximate.
- The default matrix and fluid values (sandstone 2.65 g/cc, fresh mud filtrate 1.0 g/cc) and the cutoffs are placeholders. Set them from core, water analyses and local practice.
- No environmental corrections are applied: borehole, invasion and temperature corrections for Rw are expected to be done upstream or supplied as inputs.
- The ML models learn whatever facies scheme you train them on. Scores on held-out wells are the only ones worth quoting.
- Location: wells are placed at one point (the header location). The package does not compute well paths from deviation surveys; it uses position curves when the file has them. LAT/LON converted from projected coordinates use pyproj's default datum transformation (a few metres for ED50 to WGS 84).

## Learning with this repo

If you are studying petrophysics or machine learning on wells, this repo doubles as a course module: what each log measures, how sensitive net pay is to Archie's parameters, log quality control, and why facies models must be tested on unseen wells (with real North Sea data). The questions and exercises are in [LEARNING.md](LEARNING.md), with answer sketches you can open after trying them. Corrections and better answers are welcome.

## References

- Archie, G. E. (1942). The electrical resistivity log as an aid in determining some reservoir characteristics. *Transactions of the AIME*, 146(1), 54–62. https://doi.org/10.2118/942054-G
  The water-saturation equation in `petro.sw_archie` and the basis of the Pickett plot.
- Asquith, G., & Krygowski, D. (2004). *Basic Well Log Analysis* (2nd ed., AAPG Methods in Exploration 16). American Association of Petroleum Geologists.
  The standard textbook source for the shale-volume (including the Larionov curves), porosity, saturation and cutoff methods implemented here.
- Wyllie, M. R. J., Gregory, A. R., & Gardner, L. W. (1956). Elastic wave velocities in heterogeneous and porous media. *Geophysics*, 21(1), 41–70. https://doi.org/10.1190/1.1438217
  The time-average equation behind `petro.phi_sonic_wyllie`.
- Pickett, G. R. (1966). A review of current techniques for determination of water saturation from logs. *Journal of Petroleum Technology*, 18(11), 1425–1433. https://doi.org/10.2118/1446-PA
  The log-log resistivity-porosity plot used by `pickett_fit` to estimate `m` and `a·Rw` from the logs.
- Hall, B. (2016). Facies classification using machine learning. *The Leading Edge*, 35(10), 906–909. https://doi.org/10.1190/tle35100906.1
  The open tutorial and contest that set the blind-well evaluation practice `ml.py` follows, and a realistic benchmark for facies accuracy on real wells.

- Bormann, P., Aursand, P., Dilib, F., Manral, S., & Dischington, P. (2020). *FORCE 2020 Well well log and lithofacies dataset for machine learning competition* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.4351156
  Source of the ten real wells and NPD tops used in the GIS demo (CC BY 4.0).

## Citation and license

See [`CITATION.cff`](CITATION.cff). MIT-licensed.

---
Maintained by Michele Vittorio.
