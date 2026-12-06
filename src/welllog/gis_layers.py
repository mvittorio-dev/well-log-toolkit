"""Map layer for ArcGIS Pro, QGIS and GeoLibre: wells with a petrophysical summary.

Point ``WELLLOG_DATA`` (or ``data_dir``) at a folder of LAS files with a location in the
header (LAT / LON, or projected X / Y with a CRS; see ``io.read_las``). Interpretation
parameters can go in ``params.json`` in that folder (keys of ``petro.Params``). Without a
folder, the synthetic demo field is served and flagged. Wells without coordinates are
skipped and listed in the layer's ``skipped`` member.

This is the live, single-layer view used by the OGC API service. For the full link between
logs and GIS (wells plus zones, tops and depth samples related by ``well_id``, and paths to
the LAS file and composite log picture) use ``gis_package.build_package``.
"""
from __future__ import annotations

import json
import os
import pathlib

from .gis_package import REQUIRED, well_record
from .gisio import point_features
from .io import read_las
from .petro import Params, interpret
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
        res = None if REQUIRED - set(w.data.columns) else interpret(clean(w.data), params)
        rec = well_record(w, res, synth)
        rec.update(well=w.name, top=rec["md_top"], base=rec["md_base"])
        recs.append(rec)
    fc = point_features(recs, id_field="well")
    fc["skipped"] = skipped
    return fc
