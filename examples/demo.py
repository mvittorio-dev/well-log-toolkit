"""End-to-end demo on synthetic wells with known answers.

python examples/demo.py [--quick]
"""
import pathlib
import sys

import numpy as np

from welllog import Params, clean, interpret, pickett_fit, qc_report, zone_summary
from welllog import ml, synthetic
from welllog.plots import composite, pickett

quick = "--quick" in sys.argv
out = pathlib.Path(__file__).resolve().parents[1] / "docs" / "figures"
out.mkdir(parents=True, exist_ok=True)

wells = synthetic.field(3 if quick else 5)
w, truth = wells[0]
print(f"QC {w.name}:"); print(qc_report(w.data)[["coverage", "out_of_range", "spikes"]].to_string())

# 1. Pickett plot on samples below the (known) water contact gives m and a*Rw from the logs
p0 = Params(gr_clean=20, gr_shale=130)
r0 = interpret(clean(w.data), p0)
water = (truth.FACIES != "shale") & (truth.SW == 1)
m, arw = pickett_fit(r0.RT, r0.PHIE, water)
print(f"\nPickett fit: m = {m:.2f} (true 2.00), a*Rw = {arw:.3f} (true 0.050)")

# 2. Interpret with those parameters and summarise net pay
res = interpret(clean(w.data), Params(gr_clean=20, gr_shale=130, rw=arw, m=m))
s = zone_summary(res).loc["all"]
true_pay = ((truth.SW <= 0.6) & (truth.FACIES != "shale")).sum() * 0.1524
print(f"net pay {s.net_pay:.1f} m (truth {true_pay:.1f} m), pay porosity {s.phi_pay:.3f}, pay Sw {s.sw_pay:.2f}")

# 3. Facies classification and sonic prediction, scored on blind wells
tables = {}
for wl, t in wells:
    df = wl.data.copy(); df["FACIES"] = t.FACIES; tables[wl.name] = df
scores, preds = ml.blind_well_facies(ml.stack(tables, "FACIES"), n_estimators=60 if quick else 200)
print("\nFacies, leave-one-well-out:"); print(scores.round(3).to_string())
dt = ml.blind_well_curve(ml.stack({k: v.drop(columns="FACIES") for k, v in tables.items()}, "DT"))
print("\nSonic (DT) prediction, leave-one-well-out:"); print(dt.round(3).to_string())

if not quick:
    pred = preds[0].reindex(res.index).fillna("n/a")
    composite(res.loc[2050:2300], f"{w.name} (synthetic): interpretation and blind-well facies",
              out / "composite.png", facies=pred.loc[2050:2300].to_numpy())
    pickett(r0.RT[water], r0.PHIE[water], m, arw, path=out / "pickett.png",
            title=f"{w.name} water-bearing samples")
    print("\nfigures written to", out)
