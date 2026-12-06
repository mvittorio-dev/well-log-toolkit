"""Read LAS files into tidy tables with standard curve names and a well location.

LAS 2.0 parsing is delegated to ``lasio``, the widely used open-source reader. Curve
mnemonics vary by vendor and vintage (ILD, LLD, RDEP, AT90 ... for deep resistivity),
so ``standardize`` maps them to one canonical set and records what it mapped.

Location is what ties a LAS file to a map. ``read_las`` looks for it in this order:

1. ``LAT`` / ``LON`` header items (WGS 84 degrees);
2. projected coordinates with a CRS: header items ``X`` / ``Y`` (or ``XCOORD``, ``EASTING`` ...)
   or position curves ``X_LOC`` / ``Y_LOC`` (as in the FORCE 2020 release), plus a ``CRS``
   or ``EPSG`` header item such as ``EPSG:23031`` (or the ``crs=`` argument). These are
   converted to WGS 84 with pyproj when LAT / LON are missing (``pip install ".[gis]"``).
3. for older files without a CRS, ``X`` / ``Y`` values that look like degrees are read as
   longitude / latitude.

Kelly-bushing elevation comes from ``EKB`` / ``KB`` / ``EREF`` or, failing that, from
``DEPTH + Z_LOC`` at the shallowest sample when a ``Z_LOC`` (TVD subsea, negative down)
curve is present. Position curves are moved out of the log table into ``Well.trajectory``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import re

import numpy as np
import pandas as pd

ALIASES = {
    "GR": ["GR", "GRC", "SGR", "CGR", "GAM", "GRD", "GR_EDTC", "HGR"],
    "RHOB": ["RHOB", "RHOZ", "DEN", "ZDEN", "RHO", "DENB"],
    "NPHI": ["NPHI", "TNPH", "NPOR", "CNC", "NPHI_LS", "PHIN", "NEU"],
    "DT": ["DT", "DTC", "DTCO", "AC", "DT4P", "SONIC"],
    "RT": ["RT", "ILD", "LLD", "RDEP", "RD", "AT90", "RILD", "RES_DEEP", "HDRS", "M2R9"],
    "RXO": ["RXO", "MSFL", "RXOZ", "SFL", "RS", "RMED", "ILM", "AT10"],
    "CALI": ["CALI", "CAL", "HCAL", "CALS", "C1"],
    "BS": ["BS", "BIT", "BITSIZE"],
    "SP": ["SP", "SPBR"],
    "PEF": ["PEF", "PE", "PEFZ"],
}
NULLS = [-999.25, -999.0, -9999.0]
POSITION_CURVES = {"X_LOC": "x", "Y_LOC": "y", "Z_LOC": "z", "DEPTH_MD": "md"}


@dataclass
class Well:
    name: str
    data: pd.DataFrame                    # index = measured depth
    depth_unit: str = "m"
    lon: float | None = None              # WGS 84
    lat: float | None = None
    uwi: str = ""
    mapping: dict = field(default_factory=dict)
    x: float | None = None                # projected coordinates in ``crs``
    y: float | None = None
    crs: str | None = None                # e.g. "EPSG:23031"
    kb: float | None = None               # kelly-bushing elevation above datum
    kb_source: str = ""
    path: str | None = None               # LAS file this well was read from
    trajectory: pd.DataFrame | None = None   # md index; x, y, tvdss (from position curves)

    @property
    def well_id(self) -> str:
        """Key that links this well to related tables: the UWI if present, else the name."""
        return (self.uwi or self.name).strip()


def standardize(df: pd.DataFrame):
    """Rename curves to canonical mnemonics; first matching alias wins. Returns (df, mapping)."""
    upper = {c.upper(): c for c in df.columns}
    mapping, rename = {}, {}
    for canon, names in ALIASES.items():
        for n in names:
            if n in upper and upper[n] not in rename:
                rename[upper[n]] = canon
                mapping[canon] = upper[n]
                break
    out = df.rename(columns=rename)
    out = out.loc[:, ~out.columns.duplicated()]
    return out.replace(NULLS, np.nan), mapping


def _header_float(las, *keys):
    for k in keys:
        try:
            v = las.well[k].value
            return float(v)
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return None


def _header_crs(las):
    """'EPSG:nnnn' from a CRS / EPSG header item, or from any PROJ / GDAT text naming an EPSG code."""
    for k in ("CRS", "EPSG", "PROJ", "GDAT"):
        try:
            v = str(las.well[k].value).strip()
        except (KeyError, AttributeError):
            continue
        m = re.search(r"EPSG\s*:?\s*(\d{4,5})", v, re.I) or \
            (re.fullmatch(r"(\d{4,5})", v) if k in ("CRS", "EPSG") else None)
        if m:
            return f"EPSG:{m.group(1)}"
    return None


def to_wgs84(x, y, crs):
    """Projected (x, y) in ``crs`` -> (lon, lat) WGS 84; (None, None) without pyproj."""
    try:
        from pyproj import Transformer
    except ImportError:  # pragma: no cover
        return None, None
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(x, y)
    return float(lon), float(lat)


def read_las(path, crs: str | None = None) -> Well:
    """Read a LAS file. ``crs`` overrides the CRS of projected coordinates in the file."""
    import lasio
    las = lasio.read(str(path))
    raw = las.df()
    pos = raw[[c for c in raw.columns if c.upper() in POSITION_CURVES]]
    raw = raw.drop(columns=pos.columns)
    pos = pos.rename(columns=lambda c: POSITION_CURVES[c.upper()]).replace(NULLS, np.nan)
    df, mapping = standardize(raw)
    unit = (las.index_unit or "m").lower()
    name = " ".join(str(las.well["WELL"].value).split()) if "WELL" in las.well else str(path)
    uwi = str(las.well["UWI"].value).strip() if "UWI" in las.well else ""
    crs = crs or _header_crs(las)

    lon = _header_float(las, "LON", "LONG", "LONGITUDE")
    lat = _header_float(las, "LAT", "LATI", "LATITUDE")
    x = _header_float(las, "X", "XCOORD", "XWELL", "EASTING", "EAST")
    y = _header_float(las, "Y", "YCOORD", "YWELL", "NORTHING", "NORT")
    traj = None
    if {"x", "y"} <= set(pos.columns) and pos[["x", "y"]].notna().all(axis=1).any():
        first = pos[["x", "y"]].dropna().iloc[0]
        if x is None or y is None:
            x, y = float(first.x), float(first.y)
        traj = pd.DataFrame({"x": pos["x"], "y": pos["y"],
                             "tvdss": -pos["z"] if "z" in pos else np.nan}).dropna(subset=["x", "y"])
    if crs is None and x is not None and y is not None and lon is None and abs(x) <= 180 and abs(y) <= 90:
        lon, lat, x, y = x, y, None, None          # legacy files: X / Y in degrees, no CRS
    if (lon is None or lat is None) and x is not None and y is not None and crs:
        lon, lat = to_wgs84(x, y, crs)

    kb, kb_src = _header_float(las, "EKB", "KB", "EREF"), "header"
    if kb is None and "z" in pos and pos["z"].notna().any():
        z = pos["z"].dropna()
        md = pos["md"].reindex(z.index) if "md" in pos else pd.Series(z.index, index=z.index)
        kb, kb_src = round(float(md.iloc[0] + z.iloc[0]), 2), "DEPTH + Z_LOC at shallowest sample"
    return Well(name=name, data=df, depth_unit="ft" if unit.startswith("f") else "m",
                lon=lon, lat=lat, uwi=uwi, mapping=mapping, x=x, y=y, crs=crs,
                kb=kb, kb_source=kb_src if kb is not None else "", path=str(path), trajectory=traj)


def write_las(well: Well, path):
    """Write a Well to LAS 2.0 (canonical mnemonics), including LAT / LON header items."""
    import lasio
    las = lasio.LASFile()
    las.well["WELL"] = lasio.HeaderItem("WELL", value=well.name)
    if well.uwi:
        las.well["UWI"] = lasio.HeaderItem("UWI", value=well.uwi)
    if well.lat is not None:
        las.well["LAT"] = lasio.HeaderItem("LAT", unit="deg", value=well.lat)
        las.well["LON"] = lasio.HeaderItem("LON", unit="deg", value=well.lon)
    if well.x is not None and well.crs:
        las.well["X"] = lasio.HeaderItem("X", unit="m", value=well.x)
        las.well["Y"] = lasio.HeaderItem("Y", unit="m", value=well.y)
        las.well["CRS"] = lasio.HeaderItem("CRS", value=well.crs)
    if well.kb is not None:
        las.well["EKB"] = lasio.HeaderItem("EKB", unit="m", value=well.kb)
    las.append_curve("DEPT", well.data.index.to_numpy(), unit=well.depth_unit.upper())
    units = {"GR": "API", "RHOB": "G/C3", "NPHI": "V/V", "DT": "US/F", "RT": "OHMM", "RXO": "OHMM",
             "CALI": "IN", "BS": "IN", "SP": "MV", "PEF": "B/E"}
    for c in well.data.columns:
        las.append_curve(c, well.data[c].to_numpy(dtype=float), unit=units.get(c, ""))
    las.write(str(path), version=2.0)
