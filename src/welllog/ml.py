"""Machine learning on logs, validated on wells the model has never seen.

Samples from one well are strongly autocorrelated, so a random train/test split leaks
information and overstates accuracy. Every score here is **leave-one-well-out**: train on
all other wells, predict the held-out well, repeat (the blind-well practice popularised by
the SEG facies-classification contest, Hall 2016).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score

DEFAULT_FEATURES = ["GR", "RHOB", "NPHI", "DT", "LOG_RT"]


def features(df: pd.DataFrame, cols=DEFAULT_FEATURES) -> pd.DataFrame:
    out = df.copy()
    if "RT" in out:
        out["LOG_RT"] = np.log10(out["RT"].clip(lower=1e-3))
    cols = [c for c in cols if c in out]
    # local context: smoothed gradient of each curve (about 1.5 m window at 0.15 m sampling)
    for c in list(cols):
        out[f"d_{c}"] = out[c].rolling(11, center=True, min_periods=1).mean().diff()
        cols.append(f"d_{c}")
    return out[cols]


def stack(wells: dict, target: str | None = None) -> pd.DataFrame:
    """Concatenate {well_name: df} into one table with a WELL column (NaN rows dropped)."""
    parts = []
    for name, df in wells.items():
        f = features(df)
        if target is not None:
            f[target] = df[target]
        f["WELL"] = name
        parts.append(f.dropna())
    return pd.concat(parts)


def blind_well_facies(table: pd.DataFrame, target="FACIES", seed=0, **rf):
    rows, preds = [], []
    feats = [c for c in table.columns if c not in (target, "WELL")]
    for w in table["WELL"].unique():
        tr, te = table[table.WELL != w], table[table.WELL == w]
        clf = RandomForestClassifier(n_estimators=rf.get("n_estimators", 200), random_state=seed,
                                     n_jobs=-1, class_weight="balanced").fit(tr[feats], tr[target])
        p = clf.predict(te[feats])
        preds.append(pd.Series(p, index=te.index, name=w))
        rows.append({"well": w, "accuracy": accuracy_score(te[target], p),
                     "f1_macro": f1_score(te[target], p, average="macro")})
    return pd.DataFrame(rows).set_index("well"), preds


def blind_well_curve(table: pd.DataFrame, target="DT", seed=0):
    """Predict a missing curve (e.g. sonic) from the others; score on each blind well."""
    feats = [c for c in table.columns if c not in (target, "WELL") and not c.endswith(target)]
    rows = []
    for w in table["WELL"].unique():
        tr, te = table[table.WELL != w], table[table.WELL == w]
        reg = RandomForestRegressor(n_estimators=200, random_state=seed, n_jobs=-1)
        p = reg.fit(tr[feats], tr[target]).predict(te[feats])
        rows.append({"well": w, "mae": mean_absolute_error(te[target], p), "r2": r2_score(te[target], p)})
    return pd.DataFrame(rows).set_index("well")


def train_facies(table: pd.DataFrame, target="FACIES", seed=0):
    feats = [c for c in table.columns if c not in (target, "WELL")]
    return RandomForestClassifier(n_estimators=300, random_state=seed, n_jobs=-1,
                                  class_weight="balanced").fit(table[feats], table[target]), feats
