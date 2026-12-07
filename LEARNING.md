# Learning with well-log-toolkit

These are the questions and exercises I use when teaching with this repo. They are meant for students, but anyone learning petrophysics, or machine learning on well data, is welcome to use them. Each question points to the code where the idea lives. The answer sketches are short and deliberately incomplete: try first, then open them. If you find a better answer or a mistake, please open an issue or a pull request.

**Before you start:** `pip install -e ".[dev]"`, then run `python examples/demo.py` (synthetic wells with known porosity, saturation and facies) and `python examples/gis_demo.py` (ten real North Sea wells from the FORCE 2020 dataset, CC BY 4.0, in `data/real/`).

**Levels:** ● foundations · ●● working with the code · ●●● open-ended

---

## 1. From logs to rock and fluid

### 1.1 ● What does each log measure, and how do you get shale volume, porosity and water saturation from them?

*Look at:* [`src/welllog/petro.py`](src/welllog/petro.py): `vsh_from_gr`, `phi_density`, `phi_neutron_density`, `sw_archie` and `interpret`.

<details><summary>Answer sketch</summary>

- **Gamma ray (GR)** measures natural radioactivity, which is high in shales. Scaling GR between a clean and a shale baseline gives a shale index. Linear is the simplest; Larionov's curves give less shale for the same index in older or younger rocks.
- **Bulk density (RHOB)** gives porosity from φ = (ρ_matrix − ρ_bulk) / (ρ_matrix − ρ_fluid). It depends on the matrix (sandstone 2.65, limestone 2.71 g/cc) and the fluid.
- **Neutron (NPHI)** responds to hydrogen. Gas has little hydrogen, so in gas zones neutron porosity reads *lower* than density porosity: the crossover is the classic gas flag.
- **Resistivity (RT).** Rock grains do not conduct and salt water does, so hydrocarbons raise resistivity. **Archie (1942):** Sw = (a·Rw / (Rt·φ^m))^(1/n). It holds for clean rock; shale conducts too, so Archie overestimates Sw in shaly sands.
- **Net reservoir and net pay** are cutoffs on shale volume, porosity and Sw. They are conventions, set locally, and must be reported with the results.
</details>

### 1.2 ●● How sensitive is net pay to m and Rw?

```python
from dataclasses import replace
from welllog.synthetic import make_well, TRUE
from welllog.petro import Params, interpret

w, truth = make_well(seed=0)
p0 = Params(**{k: TRUE[k] for k in ("gr_clean", "gr_shale", "rw", "a", "m", "n")})
for m in (1.8, 2.0, 2.2):
    for rw in (0.04, 0.05, 0.06):
        print(m, rw, round(interpret(w.data, replace(p0, m=m, rw=rw)).PAY.sum() * 0.1524, 1))
```

With the true values (m = 2.0, Rw = 0.05), net pay is about 127 m. Across this small grid it ranges from about 96 m (m = 2.2, Rw = 0.06) to about 143 m (m = 1.8, Rw = 0.04). Which parameter matters more here, and why does a *higher* m reduce pay? Now switch `vsh_method` to `"larionov_tertiary"`: net pay rises to about 150 m. Explain why. What would you report to a manager?

### 1.3 ●● The Pickett plot

*Look at:* `pickett_fit()`.

On a log-log plot of Rt against φ, water-bearing samples fall on a line whose slope gives m and whose intercept gives a·Rw. In the demo, the fit gives m = 1.81 and a·Rw = 0.074, against true values of 2.00 and 0.050.

1. Why do the docstring and the code regress log φ on log Rt rather than the other way around?
2. Why must you select only water-bearing samples?
3. Why is a wide porosity range needed?

---

## 2. Quality control

### 2.1 ● Which log problems would you check before any interpretation?

*Look at:* [`qc.py`](src/welllog/qc.py).

<details><summary>Answer sketch</summary>

- **Coverage:** curves missing over the zone of interest.
- **Physically impossible values:** density below 1 or above 3.2 g/cc, negative resistivity.
- **Spikes:** detected on a *log* scale for resistivity, since it spans orders of magnitude.
- **Bad hole:** the caliper well above bit size means a washout, which corrupts density and neutron readings.
- **Mnemonics and units:** ILD, LLD, RDEP and AT90 are all "deep resistivity" from different vendors.

`clean()` sets bad samples to missing and never invents values: filling them silently would make the interpretation look more certain than it is.
</details>

---

## 3. Machine learning on wells

### 3.1 ● Why must facies models be tested on wells they have never seen?

*Look at:* `blind_well_facies()` and `blind_well_curve()` in [`ml.py`](src/welllog/ml.py).

<details><summary>Answer sketch</summary>

- **Neighbouring samples are near-copies.** Log samples are about 15 cm apart, and a bed spans many samples. With a random split, the test sample's neighbours above and below are in training, so the model is graded on data it has nearly seen.
- **The real use** is predicting facies in a *new* well, with its own borehole conditions, calibration and geology. Leave-one-well-out matches that (Hall, 2016).
- **Macro F1 matters.** Accuracy is dominated by common classes (shale). Macro F1 weights each facies equally and shows how badly rare but important classes (carbonates, sandstone/shale mixes) are predicted.
</details>

### 3.2 ●● Random split against blind wells, on real data

Using the nine FORCE wells with GR, RHOB, NPHI and RT and the FORCE lithology as the target:

```python
import pathlib
from welllog import read_las
from welllog.ml import stack, blind_well_facies

ws = [read_las(p) for p in sorted(pathlib.Path("data/real/force2020_balder_grane").glob("*.las"))]
wells = {w.name: w.data[["GR", "RHOB", "NPHI", "RT", "FORCE_2020_LITHOFACIES_LITHOLOGY"]]
         .rename(columns={"FORCE_2020_LITHOFACIES_LITHOLOGY": "FACIES"}) for w in ws}
tab = stack(wells, target="FACIES")
scores, _ = blind_well_facies(tab, n_estimators=100)
print(scores.round(3), scores.mean().round(3))
```

A random 5-fold split of the same table gives an accuracy of about 0.90. Blind wells give about 0.79 on average, ranging from 0.59 (25/10-9 Aegis) to 0.95 (25/11-15 Grane), with a macro F1 of only about 0.38.

1. Why is the gap so large?
2. Why do the wells differ so much?
3. What does the low macro F1 tell you about rare lithologies?
4. Run the same comparison on the synthetic field (`field()`). Both splits give about 0.94 there, because every synthetic well comes from the same generator. What does that say about testing on synthetic data only?

### 3.3 ●●● Predict a missing sonic log

Use `blind_well_curve()` to predict DT from the other curves on the real wells. Where does the prediction fail (washouts, gas, unusual lithologies)? Would you trust a synthetic sonic for a seismic well tie, and with what checks?

---

## 4. Going further

- ●●● **Shaly sands.** Archie overestimates Sw in shaly sands. Read about the Simandoux or Indonesia equations, implement one, and compare net pay on the demo well.
- ●●● **From wells to maps.** `gis_package.py` writes wells, zones and tops to one GeoPackage. Make a net-pay map of the ten real wells, and explain why interpolating pay between so few wells is risky.
- ●●● **Reproducibility.** List every parameter behind a net-pay number and explain why `params.json` should be stored with the results.

## Further reading

The references in the [README](README.md#references): Archie (1942), Asquith & Krygowski (2004) for the standard methods, Wyllie et al. (1956) on sonic porosity, Pickett (1966) on the Pickett plot, Hall (2016) on blind-well facies classification, and Bormann et al. (2020) for the FORCE 2020 dataset.
