"""Command line: ``welllog qc | interpret | plot | export | package | serve``."""
from __future__ import annotations

import argparse
import json
import pathlib

from . import gis_layers
from .gisio import export
from .io import read_las
from .petro import Params, interpret, zone_summary
from .qc import clean, qc_report


def _params(path):
    return Params(**json.loads(pathlib.Path(path).read_text())) if path else Params()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="welllog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("qc", help="curve coverage, out-of-range values, spikes, bad hole")
    q.add_argument("las")
    i = sub.add_parser("interpret", help="Vsh, porosity, Archie Sw, net pay; writes CSV")
    i.add_argument("las"); i.add_argument("--params", help="JSON with petro.Params keys")
    i.add_argument("--out", default=None)
    p = sub.add_parser("plot", help="composite log plot (PNG)")
    p.add_argument("las"); p.add_argument("--params"); p.add_argument("--out", default="composite.png")
    e = sub.add_parser("export", help="write the wells map layer (GeoJSON / GeoPackage / GeoParquet / FlatGeobuf)")
    e.add_argument("outdir"); e.add_argument("--data", help="folder of LAS files (default: synthetic demo)")
    e.add_argument("--format", default="geojson", choices=["geojson", "gpkg", "parquet", "fgb"])
    k = sub.add_parser("package", help="LAS folder -> GeoPackage (wells + zones, tops, log samples) "
                                       "with composite log PNGs, and optionally a map")
    k.add_argument("data", help="folder of LAS files")
    k.add_argument("--out", default="well_package/wells.gpkg")
    k.add_argument("--tops", help="CSV with well_id, surface, md (default: tops.csv in the folder)")
    k.add_argument("--params", help="JSON with petro.Params keys (default: params.json in the folder)")
    k.add_argument("--sample-every", type=int, default=1, help="keep every n-th depth sample")
    k.add_argument("--map", help="also draw the wells map to this PNG")
    v = sub.add_parser("serve", help="run the OGC API - Features service")
    v.add_argument("--data"); v.add_argument("--host", default="127.0.0.1"); v.add_argument("--port", type=int, default=8082)
    a = ap.parse_args(argv)

    if a.cmd == "qc":
        w = read_las(a.las)
        rep = qc_report(w.data)
        print(f"{w.name}: curves mapped {w.mapping}")
        print(rep.round(3).to_string())
        print(f"bad-hole fraction: {rep.attrs['bad_hole_fraction']:.1%}")
    elif a.cmd == "interpret":
        w = read_las(a.las)
        res = interpret(clean(w.data), _params(a.params))
        print(zone_summary(res).round(3).to_string())
        out = a.out or pathlib.Path(a.las).with_suffix(".interp.csv")
        res.to_csv(out); print("wrote", out)
    elif a.cmd == "plot":
        from .plots import composite
        w = read_las(a.las)
        composite(interpret(clean(w.data), _params(a.params)), w.name, a.out); print("wrote", a.out)
    elif a.cmd == "export":
        out = pathlib.Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
        ext = {"geojson": ".geojson", "gpkg": ".gpkg", "parquet": ".parquet", "fgb": ".fgb"}[a.format]
        for layer in gis_layers.LAYERS:
            print(export(gis_layers.build_layer(layer["id"], a.data), out / f"{layer['id']}{ext}", layer["id"]))
    elif a.cmd == "package":
        from .gis_package import build_package
        d = pathlib.Path(a.data)
        params = a.params or (d / "params.json" if (d / "params.json").exists() else None)
        tops = a.tops or (d / "tops.csv" if (d / "tops.csv").exists() else None)
        out = build_package(d, a.out, _params(params), tops=tops, sample_every=a.sample_every)
        for name in ("wells", "zones", "tops", "log_samples"):
            print(f"{name:12s} {len(out[name]):7d} rows")
        for wid, why in out["skipped"]:
            print("skipped", wid, "-", why)
        print("wrote", out["path"])
        if a.map:
            from .maps import well_map
            well_map(out["wells"], out["results"], a.map, tops=out["tops"],
                     trajectories=out["trajectories"], title="Wells coloured by net pay")
            print("wrote", a.map)
    elif a.cmd == "serve":  # pragma: no cover
        from .ogcapi import serve
        serve(create_service(a.data), a.host, a.port)


def create_service(data=None):
    from .ogcapi import create_app
    cols = {l["id"]: {"title": l["title"], "loader": (lambda lid=l["id"]: gis_layers.build_layer(lid, data))}
            for l in gis_layers.LAYERS}
    return create_app(cols, "Well log toolkit", "Wells with petrophysical summaries")


if __name__ == "__main__":  # pragma: no cover
    main()
