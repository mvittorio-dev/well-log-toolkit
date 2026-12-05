"""Map layer for ArcGIS Pro, QGIS and GeoLibre: wells with a petrophysical summary.

Point ``WELLLOG_DATA`` (or ``data_dir``) at a folder of LAS files whose headers carry LAT
and LON. Interpretation parameters can go in ``params.json`` in that folder (keys of
``petro.Params``). Without a folder, the synthetic demo field is served and flagged.
Wells without coordinates are skipped and listed in the layer's ``skipped`` member.
"""
from __future__ import annotations

import json
import os
import pathlib

from .gisio import point_features
from .io import read_las
from .petro import Params, interpret, zone_summary
from .qc import clean
from . import synthetic

LAYERS = [{"id": "wells", "title": "Wells with petrophysical summary", "geometry": "POINT"}]


def _wells(data_dir=None):
    d = data_dir or os.environ.get("WELLLOG_DATA")
    if not d:
        return [w for w, _ in synthetic.field()], Params(**{k: synthetic.TRUE[k] for k in
                                                           ("gr_clean", "gr_shale", "rw", "a", "m", "n")}), True
    d = pathlib.Path(d)
    pfile = d / "params.json"
    params = Params(**json.loads(pfile.read_text())) if pfile.exists() else Params()
    return [read_las(p) for p in sorted(d.glob("*.las")) + sorted(d.glob("*.LAS"))], params, False


def build_layer(layer_id: str = "wells", data_dir=None) -> dict:
    if layer_id != "wells":
        raise KeyError(layer_id)
    wells, params, synth = _wells(data_dir)
    recs, skipped = [], []
    for w in wells:
        if w.lon is None or w.lat is None:
            skipped.append(w.name); continue
        need = {"GR", "RHOB", "RT"} - set(w.data.columns)
        rec = {"well": w.name, "uwi": w.uwi, "lon": w.lon, "lat": w.lat, "depth_unit": w.depth_unit,
               "top": float(w.data.index.min()), "base": float(w.data.index.max()),
               "curves": ",".join(w.data.columns), "synthetic": synth}
        if not need:
            s = zone_summary(interpret(clean(w.data), params)).iloc[0]
            rec.update({k: (None if s[k] != s[k] else round(float(s[k]), 4))
                        for k in ("gross", "net_reservoir", "net_pay", "ntg", "phi_pay", "sw_pay", "hphih")})
        else:
            rec["note"] = "missing curves: " + ",".join(sorted(need))
        recs.append(rec)
    fc = point_features(recs, id_field="well")
    fc["skipped"] = skipped
    return fc
