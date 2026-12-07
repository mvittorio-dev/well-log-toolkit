# Technical notes

What each step computes, how sensitive the results are to the parameters, and how to validate machine-learning models on well data. Each section points to the code. Corrections are welcome as issues or pull requests.

To reproduce the numbers below: `pip install -e ".[dev]"`, then `python examples/demo.py` (synthetic wells with known porosity, saturation and facies) or `python examples/gis_demo.py` (ten real North Sea wells from the FORCE 2020 dataset, CC BY 4.0, in `data/real/`).

---

## 1. Petrophysics

*Code:* `vsh_from_gr()`, `phi_density()`, `phi_neutron_density()`, `sw_archie()`, `interpret()` and `zone_summary()` in [`petro.py`](src/welllog/petro.py).

- **Shale volume from gamma ray.** GR is scaled between a clean and a shale baseline (`gr_clean`, `gr_shale`, or per-well percentiles with `gr_pct`). `vsh_method` is `"linear"` (the GR index itself), `"larionov_tertiary"` or `"larionov_older"`; both Larionov curves give less shale than linear for the same index.
- **Density porosity.** φ = (ρ_matrix − ρ_bulk) / (ρ_matrix − ρ_fluid). Defaults are sandstone 2.65 g/cc and fresh filtrate 1.0 g/cc; limestone is 2.71.
- **Neutron-density.** The mean of the two porosities, or their root mean square where neutron reads lower than density, which is the gas signature. `GAS_FLAG` marks those samples in clean rock. Effective porosity = total porosity × (1 − Vsh), capped at 0.45.
- **Archie water saturation (1942).** Sw = (a·Rw / (Rt·φ^m))^(1/n). Valid for clean rock; in shaly sands, shale conductivity makes Archie overestimate Sw.
- **Net reservoir and net pay.** Net reservoir: Vsh ≤ `vsh_cut` (0.4) and φ ≥ `phi_cut` (0.08). Net pay: also Sw ≤ `sw_cut` (0.6). These defaults are placeholders: set cutoffs from local practice and record them with the results (`params.json`; `interpret()` stores the values used in `out.attrs["params"]`).
- **Zone summary.** Gross, net reservoir, net pay, net-to-gross, pay-averaged properties and hydrocarbon pore thickness (HPHIH = Σ φ·(1 − Sw)·h over pay).

### Sensitivity of net pay

On the synthetic well `make_well(seed=0)`, with the true GR baselines and a = 1, n = 2:

| m | Rw = 0.04 | Rw = 0.05 | Rw = 0.06 |
|---|---|---|---|
| 1.8 | 143 m | 140 m | 135 m |
| 2.0 | 139 m | 127 m | 116 m |
| 2.2 | 120 m | 108 m | 96 m |

The true values are m = 2.0 and Rw = 0.05. Over these plausible ranges, net pay moves by almost ±25%. A higher m raises the computed Sw (φ^m is smaller), so fewer samples pass the Sw cutoff. Switching shale volume from linear to `larionov_tertiary` raises net pay from 127 m to 150 m, because less shale means higher effective porosity and lower Sw. Report net pay with the parameters used and a sensitivity range, not as a single figure.

### Pickett plot

*Code:* `pickett_fit()`.

On a log-log plot of Rt against φ, water-bearing samples fall on a line whose slope gives m and whose intercept gives a·Rw. Three practical points:

- Use only samples known to be water-bearing (below a proven water contact), passed as `water`.
- Log porosity is the noisier variable, so the code regresses log φ on log Rt. Regressing the other way flattens the line and underestimates m.
- Include a wide porosity range; a narrow range gives an unstable slope.

In the demo, the fit gives m = 1.81 and a·Rw = 0.074 against true values of 2.00 and 0.050, from log noise alone. Check m against core where available.

---

## 2. Quality control

*Code:* `qc_report()`, `spikes()`, `bad_hole()` and `clean()` in [`qc.py`](src/welllog/qc.py); `standardize()` in [`io.py`](src/welllog/io.py).

- **Mnemonics:** vendor names (ILD, LLD, RDEP, AT90 → `RT`; RHOZ → `RHOB`; TNPH → `NPHI` …) are mapped to canonical names on reading.
- **Coverage** of each curve over the interval.
- **Physically impossible values,** outside the limits in `RANGES` (for example density 1.0-3.2 g/cc, resistivity 0.01-100,000 ohm·m, caliper 3-30 in). Adjust them for unusual settings.
- **Spikes:** samples more than `k` (default 6) robust standard deviations from a rolling median; resistivity is tested on a log scale because it spans orders of magnitude.
- **Bad hole:** caliper exceeding bit size by more than `washout_in` (1 inch) marks washouts that corrupt density and neutron.

`clean()` sets bad samples to missing and never fills them, so the interpretation does not look more certain than the data allow.

---

## 3. Machine learning on wells

*Code:* `features()`, `stack()`, `blind_well_facies()`, `blind_well_curve()` and `train_facies()` in [`ml.py`](src/welllog/ml.py).

- **Features** are the logs (resistivity as log10) plus a smoothed gradient of each curve over about 1.5 m, which gives the model some vertical context.
- **Validation must be on unseen wells.** Samples are about 15 cm apart and a bed spans many of them, so a random split puts near-copies of each test sample in the training set. Leave-one-well-out matches the real use, predicting a new well with its own borehole conditions and calibration (Hall, 2016).
- **Report macro F1** alongside accuracy. Accuracy is dominated by common classes (shale); macro F1 shows how rare but important classes are predicted.

### Random split against blind wells, on real data

Nine FORCE wells with GR, RHOB, NPHI and RT, FORCE lithology as the target (19,881 samples after removing incomplete rows), random forest with 100 trees:

```python
import pathlib
from welllog import read_las
from welllog.ml import stack, blind_well_facies

ws = [read_las(p) for p in sorted(pathlib.Path("data/real/force2020_balder_grane").glob("*.las"))]
wells = {w.name: w.data[["GR", "RHOB", "NPHI", "RT", "FORCE_2020_LITHOFACIES_LITHOLOGY"]]
         .rename(columns={"FORCE_2020_LITHOFACIES_LITHOLOGY": "FACIES"}) for w in ws}
scores, _ = blind_well_facies(stack(wells, target="FACIES"), n_estimators=100)
```

| Validation | Accuracy | Macro F1 |
|---|---|---|
| Random 5-fold split | about 0.90 | – |
| Leave one well out (mean) | about 0.79 | about 0.38 |
| Leave one well out (range) | 0.59 (25/10-9 Aegis) to 0.95 (25/11-15 Grane) | 0.25 to 0.59 |

The random split overstates accuracy by about 11 points, the score varies widely from well to well, and rare lithologies are predicted poorly. On the synthetic field (`field()`) both splits give about 0.94, because every synthetic well comes from the same generator: synthetic data alone cannot reveal this problem.

### Predicting a missing sonic

`blind_well_curve()` predicts a curve such as DT from the others and scores it on each blind well (the synthetic R² is 0.98). On real wells, check the prediction in washouts, gas zones and unusual lithologies before using a synthetic sonic for a well tie.

---

## 4. Known limitations

- Archie only; a shaly-sand model (Simandoux or Indonesia) is planned.
- No environmental corrections (borehole, invasion, temperature correction of Rw); apply them upstream.
- Wells are placed at the header location; deviation surveys are not used to compute well paths.
- With few wells, interpolated net-pay maps are highly uncertain; show the well control on every map.

---

## References

See the [README](README.md#references): Archie (1942), Asquith & Krygowski (2004), Wyllie et al. (1956), Pickett (1966), Hall (2016), and Bormann et al. (2020) for the FORCE 2020 dataset.
