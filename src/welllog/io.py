"""Read LAS files into tidy tables with standard curve names.

LAS 2.0 parsing is delegated to ``lasio``, the widely used open-source reader. Curve
mnemonics vary by vendor and vintage (ILD, LLD, RDEP, AT90 ... for deep resistivity),
so ``standardize`` maps them to one canonical set and records what it mapped.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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


@dataclass
class Well:
    name: str
    data: pd.DataFrame                    # index = measured depth
    depth_unit: str = "m"
    lon: float | None = None
    lat: float | None = None
    uwi: str = ""
    mapping: dict = field(default_factory=dict)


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


def read_las(path) -> Well:
    import lasio
    las = lasio.read(str(path))
    df, mapping = standardize(las.df())
    unit = (las.index_unit or "m").lower()
    name = str(las.well["WELL"].value) if "WELL" in las.well else str(path)
    uwi = str(las.well["UWI"].value) if "UWI" in las.well else ""
    return Well(name=name, data=df, depth_unit="ft" if unit.startswith("f") else "m",
                lon=_header_float(las, "LON", "LONG", "LONGITUDE", "X"),
                lat=_header_float(las, "LAT", "LATI", "LATITUDE", "Y"), uwi=uwi, mapping=mapping)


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
    las.append_curve("DEPT", well.data.index.to_numpy(), unit=well.depth_unit.upper())
    units = {"GR": "API", "RHOB": "G/C3", "NPHI": "V/V", "DT": "US/F", "RT": "OHMM", "RXO": "OHMM",
             "CALI": "IN", "BS": "IN", "SP": "MV", "PEF": "B/E"}
    for c in well.data.columns:
        las.append_curve(c, well.data[c].to_numpy(dtype=float), unit=units.get(c, ""))
    las.write(str(path), version=2.0)
