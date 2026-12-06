"""Rebuild the real-data sample in data/real/force2020_balder_grane/ from the original release.

Not run by CI. It needs the FORCE 2020 release from Zenodo (about 170 MB) and the
``.[gis]`` extra (pyproj) plus openpyxl:

    curl -L -o las.zip "https://zenodo.org/api/records/4351156/files/LAS_files_Force_2020_all_wells_train_test_blind_hidden_final.zip/content"
    curl -L -o groups.xlsx "https://zenodo.org/api/records/4351156/files/NPD_Lithostratigraphy_groups_all_wells.xlsx/content"
    curl -L -o formations.xlsx "https://zenodo.org/api/records/4351156/files/NPD_Lithostratigraphy_member_formations_all_wells.xlsx/content"
    unzip las.zip -d las
    python scripts/make_force2020_subset.py las/Force_2020_all_wells_train_test_blind_hidden_final groups.xlsx formations.xlsx

What it changes, so the files stay honest copies of the source:
* keeps ten wells around the Balder, Grane and Jotun fields (Norwegian North Sea);
* keeps only the Paleogene interval, from 60 m above the top of the Rogaland Group to
  20 m below the top of the Shetland Group (NPD tops), to keep the files small;
* keeps a subset of curves (no ROP, mud weight, shallow resistivity, SP);
* adds header items CRS, X, Y, LAT, LON and EKB (X / Y / LAT / LON: shallowest sample
  of the source file, close to the wellhead). X_LOC / Y_LOC in the source are ED50 / UTM
  zone 31N (EPSG:23031): they match the Sodir FactPages wellbore coordinates. LAT / LON
  are WGS 84, converted with pyproj's default ED50 -> WGS 84 transformation; EKB is
  DEPTH_MD + Z_LOC at the shallowest sample of the original file.
Sample values are not altered.
"""
from __future__ import annotations

import pathlib
import sys

import lasio
import numpy as np
import pandas as pd
from pyproj import Transformer

WELLS = ["25/7-2", "25/8-5 S", "25/8-7", "25/9-1", "25/10-9", "25/10-10", "25/11-5",
         "25/11-15", "25/11-19 S", "25/11-24"]
KEEP = ["GR", "RHOB", "NPHI", "RDEP", "RMED", "DTC", "PEF", "CALI", "BS", "DRHO",
        "FORCE_2020_LITHOFACIES_LITHOLOGY", "FORCE_2020_LITHOFACIES_CONFIDENCE",
        "X_LOC", "Y_LOC", "Z_LOC"]
OUT = pathlib.Path(__file__).resolve().parents[1] / "data" / "real" / "force2020_balder_grane"
NOTE = ("Subset of the FORCE 2020 well log and lithofacies dataset (Bormann et al. 2020, "
        "doi:10.5281/zenodo.4351156, CC BY 4.0; original logs from the Norwegian "
        "Offshore Directorate under NLOD 2.0). Modified by well-log-toolkit: depth range "
        "trimmed, curves subset, header items CRS/X/Y/LAT/LON/EKB added. Sample values unchanged.")


def main(las_dir, groups_xlsx, formations_xlsx):
    las_dir = pathlib.Path(las_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    g = pd.read_excel(groups_xlsx).assign(level="group")
    f = pd.read_excel(formations_xlsx).assign(level="formation")
    tops = pd.concat([g, f], ignore_index=True)
    tops["Well identifier"] = tops["Well identifier"].str.strip()
    to_wgs = Transformer.from_crs("EPSG:23031", "EPSG:4326", always_xy=True)
    kept_tops = []
    for uwi in WELLS:
        path = las_dir / (uwi.replace("/", "_") + ".las")
        las = lasio.read(str(path))
        df = las.df()
        t = tops[tops["Well identifier"] == uwi]
        top = float(t.loc[t.Surface == "ROGALAND GP. Top", "MD"].iloc[0]) - 60
        base = float(t.loc[t.Surface == "SHETLAND GP. Top", "MD"].iloc[0]) + 20
        first = df[["X_LOC", "Y_LOC", "Z_LOC", "DEPTH_MD"]].dropna().iloc[0]
        ekb = round(float(first.DEPTH_MD + first.Z_LOC), 1)
        lon, lat = to_wgs.transform(float(first.X_LOC), float(first.Y_LOC))
        sub = df.loc[top:base, [c for c in KEEP if c in df.columns]]
        out = lasio.LASFile()
        for item in las.well:
            if item.mnemonic == "DATE":  # lasio splits the source's "HH:mm:ss" at a colon
                out.well["DATE"] = lasio.HeaderItem("DATE", value=str(item.value).split("  ")[0].strip(),
                                                    descr="log export date of the source file")
            elif item.mnemonic not in ("STRT", "STOP", "STEP", "NULL"):
                out.well[item.mnemonic] = item
        out.well["NULL"] = lasio.HeaderItem("NULL", value=-999.25)
        out.well["CRS"] = lasio.HeaderItem("CRS", value="EPSG:23031",
                                           descr="CRS of X, Y, X_LOC, Y_LOC (ED50 UTM zone 31N)")
        out.well["X"] = lasio.HeaderItem("X", unit="m", value=round(float(first.X_LOC), 2),
                                         descr="ED50 UTM 31N (EPSG 23031), shallowest sample of source file")
        out.well["Y"] = lasio.HeaderItem("Y", unit="m", value=round(float(first.Y_LOC), 2),
                                         descr="ED50 UTM 31N (EPSG 23031), shallowest sample of source file")
        out.well["LAT"] = lasio.HeaderItem("LAT", unit="deg", value=round(lat, 6),
                                           descr="WGS 84, shallowest sample of source file")
        out.well["LON"] = lasio.HeaderItem("LON", unit="deg", value=round(lon, 6),
                                           descr="WGS 84, shallowest sample of source file")
        out.well["EKB"] = lasio.HeaderItem("EKB", unit="m", value=ekb,
                                           descr="KB elevation above MSL (DEPTH_MD + Z_LOC)")
        out.other = NOTE
        out.append_curve("DEPT", sub.index.to_numpy(), unit="m", descr="measured depth")
        for c in sub.columns:
            src = las.curves[c]
            out.append_curve(c, sub[c].to_numpy(dtype=float), unit=src.unit, descr=src.descr)
        name = uwi.replace("/", "_").replace(" ", "")
        out.write(str(OUT / f"{name}.las"), version=2.0, fmt="%.4f")
        kept_tops.append(t)
        print(uwi, f"{top:.0f}-{base:.0f} m", f"EKB {ekb}", (OUT / f"{name}.las").stat().st_size // 1024, "KB")
    tt = pd.concat(kept_tops)
    tt = pd.DataFrame({"well_id": tt["Well identifier"], "surface": tt.Surface.str.replace(" Top", "", regex=False),
                       "level": tt.level, "md": tt.MD, "tvdss": -tt.Z, "x": tt.X, "y": tt.Y,
                       "interpreter": tt.Interpreter})
    tt.sort_values(["well_id", "md", "level"]).to_csv(OUT / "tops.csv", index=False)
    print("tops:", len(tt))


if __name__ == "__main__":
    main(*sys.argv[1:4])
