# well-log-toolkit

Open-source tools to read, check, interpret and learn from well logs. It loads LAS files with vendor curve names mapped to one standard set, runs quality control and standard deterministic petrophysics (shale volume, porosity, Archie water saturation, Pickett plot, net pay), and applies machine learning (facies and missing-curve prediction) scored only on wells the model has never seen. Results can also be shown on a map in ArcGIS Pro, QGIS and GeoLibre.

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
| GIS | `gis_layers.py`, `integrations/` | wells with pay summary as an OGC API feature service, exports, and ArcGIS Pro / QGIS / GeoLibre plug-ins |
| Synthetic wells | `synthetic.py` | forward-modelled logs with known porosity, Sw and facies, so every step can be tested |

## Quick start

```bash
pip install -e ".[dev]"
python examples/demo.py                    # synthetic field: QC, Pickett, net pay, blind-well ML
welllog qc my_well.las
welllog interpret my_well.las --params params.json     # writes my_well.interp.csv
welllog plot my_well.las --out my_well.png
```

`params.json` holds the interpretation choices (any `petro.Params` field), for example
`{"gr_clean": 25, "gr_shale": 135, "rw": 0.04, "m": 2.0, "n": 2.0, "phi_cut": 0.1}`.
Record it with the results.

### Demo results (synthetic, known truth)

- **Pickett fit** on samples below the water contact: m = 1.81 and a·Rw = 0.074, against true values of 2.00 and 0.050. Noise in log-derived porosity alone biases the estimate, which is why `m` should be checked against core where available.
- **Net pay** with those fitted parameters is 120 m, against a true 155 m. The gap shows how sensitive net pay is to `m` and `Rw`. The tests check that, with the true parameters, interpretation recovers porosity within 0.03 and clean-sand Sw within 0.06 on average.
- **Leave-one-well-out:** facies accuracy is 0.94 and the sonic-prediction R² is 0.98. The synthetic facies are far easier to separate than real rocks; on real data expect much lower facies scores (the SEG contest cited below is a realistic benchmark).

![pickett](docs/figures/pickett.png)

## GIS: ArcGIS Pro, QGIS and GeoLibre

`welllog serve --data <folder of LAS files>` publishes the wells layer (net pay, N/G, pay porosity and Sw, and curves available per well) as an OGC API – Features service on port 8082. Without `--data`, it serves the synthetic demo field, flagged `synthetic`.

- **ArcGIS Pro:** Insert > Connections > Server > *New OGC API Server*, or the toolbox `integrations/arcgis_pro/WellLogToolkit.pyt`.
- **QGIS:** a *WFS / OGC API – Features* connection, or the plugin in `integrations/qgis/`.
- **GeoLibre:** the plugin in `integrations/geolibre/well-log-toolkit/`, or open an export: `welllog export layers/ --data las/ --format parquet` (GeoJSON needs no extra packages; GeoPackage, GeoParquet and FlatGeobuf need `pip install ".[gis]"`).

Wells whose LAS header has no LAT/LON are left off the map and listed in the layer's `skipped` field. See [`integrations/README.md`](integrations/README.md).

## Limits

- Archie's equation applies to clean rock. In shaly sands it overestimates Sw, so use a shaly-sand model there (planned) and treat the shaly-sand results as approximate.
- The default matrix and fluid values (sandstone 2.65 g/cc, fresh mud filtrate 1.0 g/cc) and the cutoffs are placeholders. Set them from core, water analyses and local practice.
- No environmental corrections are applied: borehole, invasion and temperature corrections for Rw are expected to be done upstream or supplied as inputs.
- The ML models learn whatever facies scheme you train them on. Scores on held-out wells are the only ones worth quoting.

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

## Citation and license

See [`CITATION.cff`](CITATION.cff). MIT-licensed.

---
Maintained by Michele Vittorio.
