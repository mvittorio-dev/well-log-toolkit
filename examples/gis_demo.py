"""From LAS files to a GIS map: how each log is tied to a point on the map.

Real data: ten wells from the FORCE 2020 release (Norwegian North Sea, CC BY 4.0), see
data/real/force2020_balder_grane/README.md.

    python examples/gis_demo.py            # writes docs/sample_outputs/well_package/ and docs/figures/wells_map.png
    python examples/gis_demo.py --quick    # four wells, outputs to a temporary folder

Steps
1. Read the LAS files. Each one carries its own location (projected X / Y with a CRS and
   WGS 84 LAT / LON in the header, plus X_LOC / Y_LOC position curves) and a well id (UWI).
2. QC and interpret each well (shale volume, porosity, Archie Sw, net pay).
3. Write one GeoPackage: a 'wells' point layer (one feature per LAS file, with the pay summary,
   the path to the LAS file and to a composite log picture) and three tables related to it by
   well_id: 'zones' (pay per formation, from NPD tops), 'tops' and 'log_samples'.
4. Follow the link back: pick a well on the map, get its zones and its samples.
5. Draw the map: wells coloured by net pay, each with its logs beside the map.
"""
import json
import pathlib
import sys
import tempfile
import warnings

import geopandas as gpd
import numpy as np
import pandas as pd

from welllog import Params, qc_report, read_las
from welllog.gis_package import build_package
from welllog.maps import well_map

warnings.filterwarnings("ignore", category=UserWarning)  # lasio header notices
quick = "--quick" in sys.argv
repo = pathlib.Path(__file__).resolve().parents[1]
data = repo / "data" / "real" / "force2020_balder_grane"
if quick:
    tmp = pathlib.Path(tempfile.mkdtemp())
    pkg_dir, fig_dir = tmp / "well_package", tmp
else:
    pkg_dir, fig_dir = repo / "docs" / "sample_outputs" / "well_package", repo / "docs" / "figures"
LITH = {30000: "sandstone", 65030: "sandstone/shale", 65000: "shale", 80000: "marl", 74000: "dolomite",
        70000: "limestone", 70032: "chalk", 88000: "halite", 86000: "anhydrite", 99000: "tuff",
        90000: "coal", 93000: "basement"}   # FORCE 2020 starter notebook codes

# 1. LAS files -> wells with a location -------------------------------------------------------
paths = sorted(data.glob("*.las"))
if quick:
    paths = [p for p in paths if p.stem in ("25_11-15", "25_11-19S", "25_10-9", "25_7-2")]
wells = [read_las(p) for p in paths]
print("1. What ties each LAS file to the map")
print(pd.DataFrame([{"well_id": w.well_id, "crs": w.crs, "x": w.x, "y": w.y, "lon": round(w.lon, 5),
                     "lat": round(w.lat, 5), "kb_m": w.kb, "md_range": f"{w.data.index.min():.0f}-"
                     f"{w.data.index.max():.0f}"} for w in wells]).to_string(index=False))

# 2. QC ------------------------------------------------------------------------------------
print("\n2. QC: curve coverage in the interval (1 = complete) and bad-hole fraction")
qc = {w.well_id: qc_report(w.data) for w in wells}
print(pd.DataFrame({k: {**v["coverage"].reindex(["GR", "RHOB", "NPHI", "RT"]).round(2).to_dict(),
                        "bad_hole": round(v.attrs["bad_hole_fraction"], 2)} for k, v in qc.items()}).T.to_string())

# 3. Interpret and write the GeoPackage --------------------------------------------------------
params = Params(**json.loads((data / "params.json").read_text()))
out = build_package(wells, pkg_dir / "wells.gpkg", params, tops=data / "tops.csv",
                    sample_every=3, composite_logs=not quick,
                    extra_columns=["FORCE_2020_LITHOFACIES_LITHOLOGY"],
                    facies_column="FORCE_2020_LITHOFACIES_LITHOLOGY", facies_names=LITH)
w_layer = out["wells"]
w_layer.drop(columns="geometry").to_csv(pkg_dir / "wells.csv", index=False)
w_layer.to_file(pkg_dir / "wells.geojson", driver="GeoJSON")      # GitHub draws this as a map
print("\n3. GeoPackage", out["path"] if quick else out["path"].relative_to(repo))
for name in ("wells", "zones", "tops", "log_samples"):
    print(f"   {name:12s} {len(out[name]):6d} rows")
print(w_layer[["well_id", "net_pay", "phi_pay", "sw_pay", "offset_m", "note"]].round(3).to_string(index=False))

# How far the log-based reservoir flag agrees with the FORCE interpreters' sandstone label
s = out["log_samples"]
sand = s["FORCE_2020_LITHOFACIES_LITHOLOGY"] == 30000
res = s["RES"] == 1
print(f"\n   Net-reservoir flag vs FORCE 'sandstone' label (all wells, {len(s)} samples): "
      f"{(res & sand).sum() / max(res.sum(), 1):.0%} of flagged samples are labelled sandstone; "
      f"{(res & sand).sum() / max(sand.sum(), 1):.0%} of sandstone samples are flagged")

# 4. Follow the link back from a map feature ------------------------------------------------
gpkg = out["path"]
wl = gpd.read_file(gpkg, layer="wells")
pick = wl.sort_values("net_pay", ascending=False).iloc[0]
zones = gpd.read_file(gpkg, layer="zones")
print(f"\n4. Selected on the map: {pick['name']} (well_id {pick.well_id}); LAS file {pick.las_path}"
      + (f"; log picture {pick.log_png}" if "log_png" in wl else ""))
z = zones[zones.well_id == pick.well_id]
print(z.loc[z.net_pay > 0, ["zone", "top", "base", "net_pay", "phi_pay", "sw_pay"]].round(3).to_string(index=False))

# 5. Map --------------------------------------------------------------------------------------
land = gpd.read_file(repo / "data" / "basemap" / "ne_10m_land_north_sea.geojson")
footer = ("Logs: FORCE 2020 (Bormann et al. 2020, CC BY 4.0; original data Norwegian Offshore Directorate, NLOD 2.0). "
          "Land: Natural Earth. Interval: top Rogaland Gp -60 m to top Shetland Gp +20 m. "
          "Parameters are placeholders (Rw 0.05 ohm.m, a=1, m=n=2, GR baselines P5/P95 per well). "
          "* QC note in the 'note' attribute (bad hole or partial density). Dots are surface locations; "
          "the deviated wells 25/8-5 S and 25/11-19 S log the interval 0.3-0.4 km away (attribute offset_m).")
well_map(w_layer, out["results"], fig_dir / "wells_map.png", basemap=land, tops=out["tops"],
         trajectories=out["trajectories"], footer=footer,
         title="Paleogene net pay from logs, Balder-Grane-Jotun area, Norwegian North Sea")
print("\n5. map written to", fig_dir / "wells_map.png")
assert np.isfinite(w_layer["net_pay"]).all()
