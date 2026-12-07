"""Deterministic petrophysics: shale volume, porosity, water saturation, net pay.

Equations are the standard ones collected in Asquith & Krygowski (2004):

* Gamma-ray index ``IGR = (GR - GRclean) / (GRshale - GRclean)``; shale volume from IGR
  either linearly or with the Larionov (1969) Tertiary / older-rock curves as given in
  Asquith & Krygowski (2004, pp. 31–35).
* Density porosity ``phiD = (rho_ma - RHOB) / (rho_ma - rho_fl)``; neutron-density
  combination (mean, or root-mean-square where gas crossover is present).
* Sonic porosity, Wyllie et al. (1956) time-average: ``phiS = (DT - DTma) / (DTfl - DTma)``.
* Archie (1942) water saturation: ``Sw = ((a * Rw) / (Rt * phi^m)) ^ (1/n)``.
* Pickett (1966) plot: in water-bearing rock ``log Rt = log(a Rw) - m log phi``; a
  straight-line fit through water-bearing samples gives ``m`` and ``a*Rw`` from the logs.

Archie applies to clean (shale-free) rock; shaly sands need a shaly-sand model. All
parameters (matrix density, Rw, a, m, n, cutoffs) are explicit arguments: choose them from
core, water samples and local practice, and record them with the results.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

MATRIX_DENSITY = {"sandstone": 2.65, "limestone": 2.71, "dolomite": 2.87}
MATRIX_DT = {"sandstone": 55.5, "limestone": 47.5, "dolomite": 43.5}   # us/ft


def gr_index(gr, gr_clean, gr_shale):
    if not gr_shale > gr_clean:
        raise ValueError(f"gr_shale ({gr_shale}) must be greater than gr_clean ({gr_clean})")
    return np.clip((np.asarray(gr, float) - gr_clean) / (gr_shale - gr_clean), 0, 1)


def vsh_from_gr(gr, gr_clean, gr_shale, method: str = "linear"):
    igr = gr_index(gr, gr_clean, gr_shale)
    if method == "linear":
        return igr
    if method == "larionov_tertiary":
        return 0.083 * (2 ** (3.7 * igr) - 1)
    if method == "larionov_older":
        return 0.33 * (2 ** (2 * igr) - 1)
    raise ValueError("method must be linear, larionov_tertiary or larionov_older")


def phi_density(rhob, rho_ma: float = 2.65, rho_fl: float = 1.0):
    return (rho_ma - np.asarray(rhob, float)) / (rho_ma - rho_fl)


def phi_neutron_density(nphi, phid):
    """Mean of neutron and density porosity; RMS where neutron < density (gas effect)."""
    nphi, phid = np.asarray(nphi, float), np.asarray(phid, float)
    gas = nphi < phid
    return np.where(gas, np.sqrt((nphi ** 2 + phid ** 2) / 2), (nphi + phid) / 2), gas


def phi_sonic_wyllie(dt, dt_ma: float = 55.5, dt_fl: float = 189.0):
    return (np.asarray(dt, float) - dt_ma) / (dt_fl - dt_ma)


def sw_archie(rt, phi, rw: float, a: float = 1.0, m: float = 2.0, n: float = 2.0):
    rt, phi = np.asarray(rt, float), np.asarray(phi, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        sw = ((a * rw) / (rt * phi ** m)) ** (1.0 / n)
    return np.clip(sw, 0, 1)


def pickett_fit(rt, phi, water=None):
    """Fit the Sw = 1 line on a Pickett plot. Returns (m, a*Rw).

    ``water`` selects samples known to be water-bearing reservoir (below a proven
    water contact, from tests or pressure data); without it every sample passed in is
    assumed water-bearing, so pre-select them. Porosity from logs is the noisier variable,
    so ``log phi`` is regressed on ``log Rt`` (ordinary least squares of log Rt on log phi
    would flatten the line and underestimate m). Include a wide porosity range.
    """
    rt, phi = np.asarray(rt, float), np.asarray(phi, float)
    ok = (rt > 0) & (phi > 0.02) & np.isfinite(rt) & np.isfinite(phi)
    if water is not None:
        ok &= np.asarray(water, bool)
    if ok.sum() < 10:
        raise ValueError("need at least 10 water-bearing samples")
    slope, intercept = np.polyfit(np.log10(rt[ok]), np.log10(phi[ok]), 1)
    m = -1.0 / slope
    return float(m), float(10 ** (intercept * m))


@dataclass
class Params:
    gr_clean: float = 20.0
    gr_shale: float = 120.0
    vsh_method: str = "linear"
    rho_ma: float = 2.65
    rho_fl: float = 1.0
    rw: float = 0.05          # ohm.m at formation temperature
    a: float = 1.0
    m: float = 2.0
    n: float = 2.0
    vsh_cut: float = 0.4      # net reservoir: Vsh <= cut and phi >= cut
    phi_cut: float = 0.08
    sw_cut: float = 0.6       # net pay: also Sw <= cut
    gr_pct: tuple | None = None   # e.g. (5, 95): take gr_clean / gr_shale from each well's
                                  # GR percentiles instead of the fixed values above


def interpret(df: pd.DataFrame, p: Params = Params()) -> pd.DataFrame:
    """Add VSH, PHID, PHIE, SW, GAS_FLAG, RES (net reservoir) and PAY flags.

    With ``p.gr_pct`` set, the GR baselines are the given percentiles of this well's GR over
    the interval passed in; the values used are stored in ``out.attrs["params"]``.
    """
    missing = [c for c in ("GR", "RHOB", "RT") if c not in df]
    if missing:
        raise ValueError(f"interpret needs the curves {missing}; check the mnemonic mapping "
                         "(io.standardize) or supply them")
    out = df.copy()
    if p.gr_pct is not None and out["GR"].notna().sum() > 10:
        lo, hi = np.nanpercentile(out["GR"], list(p.gr_pct))
        if not hi > lo:
            raise ValueError(f"GR percentiles {p.gr_pct} are equal ({lo:.1f}); the GR curve has no "
                             "clean-shale contrast here, so set gr_clean and gr_shale by hand")
        p = replace(p, gr_clean=round(float(lo), 2), gr_shale=round(float(hi), 2))
    out["VSH"] = vsh_from_gr(out["GR"], p.gr_clean, p.gr_shale, p.vsh_method)
    out["PHID"] = phi_density(out["RHOB"], p.rho_ma, p.rho_fl)
    if "NPHI" in out:
        phit, gas = phi_neutron_density(out["NPHI"], out["PHID"])
        out["GAS_FLAG"] = gas & (out["VSH"] < p.vsh_cut)
    else:
        phit, out["GAS_FLAG"] = out["PHID"].to_numpy(), False
    out["PHIE"] = np.clip(phit * (1 - out["VSH"]), 0, 0.45)
    out["SW"] = sw_archie(out["RT"], out["PHIE"].clip(lower=1e-3), p.rw, p.a, p.m, p.n)
    out["RES"] = (out["VSH"] <= p.vsh_cut) & (out["PHIE"] >= p.phi_cut)
    out["PAY"] = out["RES"] & (out["SW"] <= p.sw_cut)
    out.attrs["params"] = asdict(p)
    return out


def zone_summary(res: pd.DataFrame, tops: dict | None = None) -> pd.DataFrame:
    """Gross, net reservoir, net pay, N/G and pay-averaged properties per zone.

    ``tops`` maps zone name -> (top, base) depth; default: the whole logged interval.
    HPHIH = sum(PHIE * (1 - SW) * h) over pay: hydrocarbon pore thickness.
    """
    step = float(np.median(np.diff(res.index.to_numpy())))
    tops = tops or {"all": (res.index.min(), res.index.max())}
    rows = []
    for zone, (top, base) in tops.items():
        z = res.loc[(res.index >= top) & (res.index <= base)]
        pay = z[z["PAY"]]
        rows.append({"zone": zone, "top": top, "base": base, "gross": len(z) * step,
                     "net_reservoir": int(z["RES"].sum()) * step, "net_pay": len(pay) * step,
                     "ntg": z["RES"].mean() if len(z) else np.nan,
                     "phi_pay": pay["PHIE"].mean() if len(pay) else np.nan,
                     "sw_pay": pay["SW"].mean() if len(pay) else np.nan,
                     "hphih": float((pay["PHIE"] * (1 - pay["SW"])).sum() * step)})
    return pd.DataFrame(rows).set_index("zone")
