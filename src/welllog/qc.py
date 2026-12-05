"""Log quality control before interpretation.

Checks per curve: coverage, physically implausible values, spikes; per depth: bad hole
(caliper well above bit size, where density and neutron readings are unreliable).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RANGES = {"GR": (0, 400), "RHOB": (1.0, 3.2), "NPHI": (-0.15, 1.0), "DT": (35, 250),
          "RT": (0.01, 100000), "RXO": (0.01, 100000), "CALI": (3, 30), "PEF": (0, 15)}


def spikes(x: pd.Series, window: int = 11, k: float = 6.0) -> pd.Series:
    """Samples deviating more than k robust SDs from a rolling median."""
    med = x.rolling(window, center=True, min_periods=3).median()
    resid = x - med
    mad = 1.4826 * (resid.abs()).rolling(window * 5, center=True, min_periods=5).median()
    return (resid.abs() > k * mad.clip(lower=1e-9)).fillna(False)


def bad_hole(df: pd.DataFrame, washout_in: float = 1.0) -> pd.Series:
    if "CALI" not in df or "BS" not in df:
        return pd.Series(False, index=df.index)
    return ((df["CALI"] - df["BS"]) > washout_in).fillna(False)


def qc_report(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in df.columns:
        x = pd.to_numeric(df[c], errors="coerce")
        lo, hi = RANGES.get(c, (-np.inf, np.inf))
        rows.append({"curve": c, "coverage": float(x.notna().mean()),
                     "out_of_range": int(((x < lo) | (x > hi)).sum()),
                     "spikes": int(spikes(_spike_input(x, c)).sum()) if x.notna().sum() > 20 else 0,
                     "min": float(x.min()) if x.notna().any() else np.nan,
                     "max": float(x.max()) if x.notna().any() else np.nan})
    rep = pd.DataFrame(rows).set_index("curve")
    rep.attrs["bad_hole_fraction"] = float(bad_hole(df).mean())
    return rep


LOG_SCALE = {"RT", "RXO"}
DESPIKE = {"GR", "RHOB", "NPHI", "DT", "RT", "RXO", "PEF"}


def _spike_input(x: pd.Series, curve: str) -> pd.Series:
    return np.log10(x.clip(lower=1e-3)) if curve in LOG_SCALE else x


def clean(df: pd.DataFrame, despike: bool = True) -> pd.DataFrame:
    """Set out-of-range samples (and spikes, if asked) to NaN; never fills values in.

    Resistivity is despiked on a log scale, where bed-boundary steps are not mistaken for
    spikes. Caliper is not despiked: its excursions are washouts, reported by ``bad_hole``.
    """
    out = df.copy()
    for c, (lo, hi) in RANGES.items():
        if c in out:
            bad = (out[c] < lo) | (out[c] > hi)
            if despike and c in DESPIKE and out[c].notna().sum() > 20:
                bad |= spikes(_spike_input(out[c], c))
            out.loc[bad, c] = np.nan
    return out
