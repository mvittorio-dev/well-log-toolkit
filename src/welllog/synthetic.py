"""Synthetic wells with known answers, for tests, demos and teaching.

Logs are forward-modelled from a facies column with known porosity, shale volume and
water saturation, using the same equations the interpretation inverts (density, Wyllie
sonic, Archie), plus noise. Because the truth is known, every step can be checked.
Coordinates are fictitious and flagged ``synthetic``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .io import Well

FACIES = ["shale", "shaly_sand", "clean_sand", "limestone"]
# (vsh, phi mean, phi sd)
_PROPS = {"shale": (0.85, 0.05, 0.02), "shaly_sand": (0.30, 0.17, 0.04),
          "clean_sand": (0.07, 0.24, 0.03), "limestone": (0.05, 0.10, 0.03)}
TRUE = dict(gr_clean=20.0, gr_shale=130.0, rw=0.05, a=1.0, m=2.0, n=2.0)


def make_well(name="SYN-1", top=2000.0, base=2400.0, step=0.1524, seed=0,
              owc=2250.0, gas_cap=2120.0, lon=2.0, lat=56.5) -> tuple[Well, pd.DataFrame]:
    """Return (Well, truth) where truth holds FACIES, VSH, PHI, SW per depth."""
    rng = np.random.default_rng(seed)
    depth = np.round(np.arange(top, base, step), 4)
    fac, i = [], 0
    while len(fac) < len(depth):
        f = rng.choice(FACIES, p=[0.4, 0.2, 0.3, 0.1])
        fac += [f] * int(rng.integers(15, 80))
    fac = np.array(fac[:len(depth)])
    vsh = np.array([_PROPS[f][0] for f in fac]) + rng.normal(0, 0.12, len(depth))
    phi = np.array([rng.normal(_PROPS[f][1], _PROPS[f][2]) for f in fac])
    vsh, phi = np.clip(vsh, 0, 1), np.clip(phi, 0.01, 0.35)
    reservoir = np.isin(fac, ["clean_sand", "shaly_sand", "limestone"])
    sw = np.ones(len(depth))
    hc = reservoir & (depth < owc)
    sw[hc] = np.clip(0.15 + 0.5 * (depth[hc] - top) / (owc - top) + rng.normal(0, 0.03, hc.sum()), 0.1, 1)
    gas = hc & (depth < gas_cap)
    lime = fac == "limestone"
    rho_ma = np.where(lime, 2.71, 2.65)
    rho_fl = np.where(gas, 0.7, 1.0)           # gas lowers the flushed-zone fluid density

    phit = phi / (1 - vsh).clip(0.05)          # interpret() uses PHIE = PHIT * (1 - VSH)
    phit = np.clip(phit, 0, 0.45)
    gr = TRUE["gr_clean"] + vsh * (TRUE["gr_shale"] - TRUE["gr_clean"]) + rng.normal(0, 4, len(depth))
    rhob = rho_ma - phit * (rho_ma - rho_fl) + rng.normal(0, 0.015, len(depth))
    nphi = phit + 0.15 * vsh - np.where(gas, 0.12, 0) + rng.normal(0, 0.01, len(depth))
    dt = np.where(lime, 47.5, 55.5) + phit * (189 - np.where(lime, 47.5, 55.5)) + 20 * vsh \
        + rng.normal(0, 2, len(depth))
    rt = TRUE["a"] * TRUE["rw"] / (np.clip(phi, 0.01, None) ** TRUE["m"] * sw ** TRUE["n"])
    rt = np.where(fac == "shale", 2.0, rt) * np.exp(rng.normal(0, 0.05, len(depth)))
    bs = np.full(len(depth), 8.5)
    cali = bs + np.where(fac == "shale", rng.gamma(1.0, 0.25, len(depth)), rng.normal(0, 0.05, len(depth)))

    data = pd.DataFrame({"GR": gr, "RHOB": rhob, "NPHI": nphi, "DT": dt, "RT": rt,
                         "CALI": cali, "BS": bs}, index=pd.Index(depth, name="DEPT"))
    truth = pd.DataFrame({"FACIES": fac, "VSH": vsh, "PHI": phi, "SW": sw, "GAS": gas},
                         index=data.index)
    return Well(name=name, data=data, depth_unit="m", lon=lon, lat=lat, uwi=f"SYNTH-{name}"), truth


def field(n_wells=5, seed=0):
    """Several synthetic wells in a fictitious field (offsets of ~2 km)."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n_wells):
        out.append(make_well(f"SYN-{k + 1}", seed=seed + k, owc=2250 + rng.normal(0, 15),
                             gas_cap=2120 + rng.normal(0, 15),
                             lon=2.0 + 0.03 * (k % 3), lat=56.5 + 0.02 * (k // 3)))
    return out
