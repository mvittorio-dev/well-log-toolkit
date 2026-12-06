"""Tie each well's logs to GIS: one GeoPackage with a wells layer and tables related to it.

A LAS file is a table of depth samples for one borehole. A GIS works with features that have a
location and attributes. This module turns a folder of LAS files (plus formation tops, if you
have them) into one GeoPackage that ArcGIS Pro, QGIS and GeoPandas open directly:

============  =================  ==========================  =========================
Layer         Kind               One row per                 Link
============  =================  ==========================  =========================
wells         points, EPSG:4326  well                        ``well_id`` (unique key)
zones         table              well and zone between tops  ``well_id`` -> wells (1:N)
tops          table              well and formation top      ``well_id`` -> wells (1:N)
log_samples   table              well and depth sample       ``well_id`` -> wells (1:N)
============  =================  ==========================  =========================

The wells layer also stores ``las_path`` (the source LAS file) and ``log_png`` (a composite
log picture written next to the GeoPackage), both relative to the GeoPackage's folder, so a
GIS can open the logs from a selected well. A GeoPackage written here holds no relationship
definition; create it once in the GIS (``integrations/README.md``) or let the QGIS plug-in /
ArcGIS Pro toolbox in ``integrations/`` do it.
"""
from __future__ import annotations

import os
import pathlib
import re
from typing import Iterable

import numpy as np
import pandas as pd

from .io import ALIASES, Well, read_las, write_las
from .petro import Params, interpret, zone_summary
from .qc import bad_hole, clean

SAMPLE_CURVES = list(ALIASES) + ["VSH", "PHIE", "SW", "RES", "PAY"]
SUMMARY = ("gross", "net_reservoir", "net_pay", "ntg", "phi_pay", "sw_pay", "hphih")
REQUIRED = {"GR", "RHOB", "RT"}


def safe_name(text: str) -> str:
    """File-system-safe version of a well id: '25/11-19 S' -> '25_11-19_S'."""
    return re.sub(r"[^A-Za-z0-9.-]+", "_", str(text)).strip("_")


def read_tops(source) -> pd.DataFrame:
    """Formation tops as a table with at least ``well_id``, ``surface`` and ``md``.

    ``source`` is a CSV path or a DataFrame. Optional columns (``level``, ``tvdss``, ``x``,
    ``y``, ``interpreter`` ...) are kept.
    """
    df = pd.read_csv(source) if not isinstance(source, pd.DataFrame) else source.copy()
    missing = {"well_id", "surface", "md"} - set(df.columns)
    if missing:
        raise ValueError(f"tops table needs columns {sorted(missing)}")
    df["well_id"] = df["well_id"].astype(str).str.strip()
    df["surface"] = df["surface"].astype(str).str.strip()
    return df.sort_values(["well_id", "md"]).reset_index(drop=True)


def zones_from_tops(tops: pd.DataFrame, top: float, base: float, level: str | None = "formation") -> dict:
    """Zones between consecutive tops, clipped to [top, base]: {name: (top, base)}.

    With a ``level`` column, picks of that level are used when the interval holds any. A zone
    that repeats (a formation cut twice) gets a suffix, e.g. 'Lista Fm. (2)'.
    """
    t = tops.sort_values("md")
    if level and "level" in t and ((t["level"] == level) & (t["md"] < base) & (t["md"] > top)).any():
        t = t[t["level"] == level]
    t = t.drop_duplicates("md", keep="first")
    names, mds = list(t["surface"]), list(t["md"].astype(float))
    zones, seen = {}, {}
    for i, (name, md) in enumerate(zip(names, mds)):
        z_top, z_base = max(md, top), min(mds[i + 1] if i + 1 < len(mds) else base, base)
        if z_base <= z_top:
            continue
        seen[name] = seen.get(name, 0) + 1
        zones[name if seen[name] == 1 else f"{name} ({seen[name]})"] = (z_top, z_base)
    if mds and mds[0] > top:
        zones = {f"above {names[0]}": (top, min(mds[0], base)), **zones}
    return zones or {"logged interval": (top, base)}


def _coverage(df, curve):
    return round(float(df[curve].notna().mean()), 3) if curve in df else 0.0


def well_record(w: Well, res: pd.DataFrame | None, synthetic: bool = False) -> dict:
    """Attributes of one well for the map layer (location, depths, curves, QC, pay summary)."""
    rec = {"well_id": w.well_id, "uwi": w.uwi, "name": w.name, "lon": w.lon, "lat": w.lat,
           "x": w.x, "y": w.y, "crs": w.crs, "kb_m": w.kb, "kb_source": w.kb_source,
           "depth_unit": w.depth_unit, "md_top": float(w.data.index.min()),
           "md_base": float(w.data.index.max()),
           "curves": ",".join(c for c in w.data.columns if c in ALIASES),
           "rhob_coverage": _coverage(w.data, "RHOB"), "rt_coverage": _coverage(w.data, "RT"),
           "bad_hole_frac": round(float(bad_hole(w.data).mean()), 3), "synthetic": synthetic}
    if w.trajectory is not None and len(w.trajectory) and w.x is not None:
        mid = w.trajectory.iloc[len(w.trajectory) // 2]
        rec["offset_m"] = round(float(np.hypot(mid.x - w.x, mid.y - w.y)), 1)
    if res is None:
        rec["note"] = "missing curves: " + ",".join(sorted(REQUIRED - set(w.data.columns)))
        return rec
    s = zone_summary(res).iloc[0]
    rec.update({k: (None if s[k] != s[k] else round(float(s[k]), 4)) for k in SUMMARY})
    rec["gr_clean"], rec["gr_shale"] = res.attrs["params"]["gr_clean"], res.attrs["params"]["gr_shale"]
    notes = []
    if rec["rhob_coverage"] < 0.8:
        notes.append(f"RHOB covers {rec['rhob_coverage']:.0%} of the interval")
    if rec["bad_hole_frac"] > 0.2:
        notes.append(f"bad hole over {rec['bad_hole_frac']:.0%} of the interval")
    rec["note"] = "; ".join(notes)
    return rec


def load_wells(source, crs: str | None = None) -> list[Well]:
    """A folder of LAS files, a list of paths, or a list of Well objects -> list of Well."""
    if isinstance(source, (str, os.PathLike)):
        d = pathlib.Path(source)
        return [read_las(p, crs) for p in sorted(set(d.glob("*.las")) | set(d.glob("*.LAS")))]
    return [w if isinstance(w, Well) else read_las(w, crs) for w in source]


def build_package(wells, out_path, params: Params = Params(), tops=None, synthetic: bool = False,
                  composite_logs: bool = True, sample_every: int = 1,
                  extra_columns: Iterable[str] = (), facies_column: str | None = None,
                  facies_names: dict | None = None) -> dict:
    """Interpret every well and write the linked GeoPackage (plus logs/*.png).

    Parameters
    ----------
    wells : folder of LAS files, list of paths, or list of ``Well``.
    out_path : the ``.gpkg`` to write (overwritten). Pictures go to ``<folder>/logs/``;
        wells that have no LAS file (synthetic ones) are written to ``<folder>/las/``.
    tops : CSV path or DataFrame for ``read_tops``; zones follow the tops when given.
    sample_every : keep every n-th depth sample in ``log_samples`` (1 = all).
    extra_columns : further columns of the LAS files to copy into ``log_samples``.
    facies_column, facies_names : a label curve (and code -> name map) to show in the
        composite log, e.g. an interpreter's lithology.

    Returns a dict with the four tables (``wells`` is a GeoDataFrame), the interpreted logs per
    well (``results``), position curves (``trajectories``) and the wells left out for lack of
    coordinates or curves (``skipped``).
    """
    import geopandas as gpd
    import pyogrio

    out_path = pathlib.Path(out_path)
    root = out_path.parent
    root.mkdir(parents=True, exist_ok=True)
    tops_df = read_tops(tops) if tops is not None else None
    recs, zone_rows, samples, tops_rows, results, skipped, trajs = [], [], [], [], {}, [], {}
    for w in load_wells(wells):
        if w.lon is None or w.lat is None:
            skipped.append((w.well_id, "no coordinates"))
            continue
        if REQUIRED - set(w.data.columns):
            skipped.append((w.well_id, "missing " + ",".join(sorted(REQUIRED - set(w.data.columns)))))
            continue
        if w.path is None:
            (root / "las").mkdir(exist_ok=True)
            w.path = str(root / "las" / f"{safe_name(w.well_id)}.las")
            write_las(w, w.path)
        res = interpret(clean(w.data), params)
        results[w.well_id] = res
        if w.trajectory is not None:
            trajs[w.well_id] = w.trajectory
        rec = well_record(w, res, synthetic)
        top, base = rec["md_top"], rec["md_base"]
        wt = tops_df[tops_df["well_id"] == w.well_id] if tops_df is not None else None
        zones = zones_from_tops(wt, top, base) if wt is not None and len(wt) else {"logged interval": (top, base)}
        for zname, row in zone_summary(res, zones).iterrows():
            zone_rows.append({"well_id": w.well_id, "zone": zname, **{k: (None if row[k] != row[k] else
                              round(float(row[k]), 4)) for k in ("top", "base") + SUMMARY}})
        if wt is not None:
            tops_rows.append(wt)
        cols = [c for c in SAMPLE_CURVES if c in res] + [c for c in extra_columns if c in res]
        s = res[cols].iloc[::max(1, int(sample_every))].copy()
        s[["RES", "PAY"]] = s[["RES", "PAY"]].astype(int)
        if w.trajectory is not None and "tvdss" in w.trajectory:
            s.insert(0, "tvdss", w.trajectory["tvdss"].reindex(s.index).round(2))
        s.insert(0, "md", s.index.to_numpy(dtype=float))
        s.insert(0, "well_id", w.well_id)
        samples.append(s.reset_index(drop=True))
        rec["n_tops"] = 0 if wt is None else int(len(wt))
        rec["las_path"] = pathlib.Path(os.path.relpath(w.path, root)).as_posix()
        if composite_logs:
            rec["log_png"] = f"logs/{safe_name(w.well_id)}.png"
            _composite(res, w, zones, root / rec["log_png"], facies_column, facies_names)
        recs.append(rec)

    gdf = gpd.GeoDataFrame(pd.DataFrame(recs), geometry=gpd.points_from_xy(
        [r["lon"] for r in recs], [r["lat"] for r in recs]), crs="EPSG:4326")
    tables = {"wells": gdf,
              "zones": pd.DataFrame(zone_rows),
              "tops": pd.concat(tops_rows, ignore_index=True) if tops_rows else
              pd.DataFrame(columns=["well_id", "surface", "md"]),
              "log_samples": pd.concat(samples, ignore_index=True) if samples else pd.DataFrame()}
    if out_path.exists():
        out_path.unlink()
    gdf.to_file(out_path, layer="wells", driver="GPKG")
    for name in ("zones", "tops", "log_samples"):
        if len(tables[name]):
            pyogrio.write_dataframe(tables[name], out_path, layer=name, driver="GPKG")
    return {**tables, "results": results, "trajectories": trajs, "skipped": skipped, "path": out_path}


def _composite(res, w, zones, path, facies_column=None, facies_names=None):
    import matplotlib.pyplot as plt

    from .plots import composite
    path.parent.mkdir(parents=True, exist_ok=True)
    facies = None
    if facies_column and facies_column in res:
        codes = res[facies_column]
        facies = codes.map(facies_names).fillna("n/a").to_numpy() if facies_names else codes.astype(str).to_numpy()
    tops = {z: t for z, (t, _) in zones.items()}
    fig = composite(res, f"{w.name}  (KB {w.kb if w.kb is not None else '?'} m; dashed lines: tops)",
                    path, facies=facies, tops=tops, facies_label=f"{facies_column} (labels)" if facies_column
                    and not facies_names else "lithology label", dpi=100)
    plt.close(fig)
