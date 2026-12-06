# -*- coding: utf-8 -*-
"""ArcGIS Pro Python toolbox for Well Log Toolkit.

Add it in ArcGIS Pro: Catalog pane > Toolboxes > Add Toolbox > select this .pyt file.

Tools
-----
* Add Layers From Service: downloads one or more collections from a running
  Well Log Toolkit OGC API - Features service (``welllog serve``) into feature classes.
* Build Layers Locally: runs the welllog package inside ArcGIS Pro's Python environment
  (clone the environment, then ``pip install`` this repository) and writes feature classes.
* Import Well Package: copies a GeoPackage written by ``welllog package`` (wells layer plus
  zones, tops and log_samples tables) into a file geodatabase, creates one-to-many
  relationship classes on well_id (pop-ups then list a well's zones, tops and samples), and
  optionally attaches each well's composite log picture so it shows in the pop-up.

Note: ArcGIS Pro can also connect to the service directly, without this toolbox:
Insert > Connections > Server > New OGC API Server. The toolbox is useful when you want
editable feature classes in a geodatabase rather than a read-only service layer.
This file is not exercised by the repository's CI, which has no ArcGIS licence.
"""
import json
import os
import tempfile
import urllib.request

import arcpy

LAYERS = [
    {
        "id": "wells",
        "title": "Wells with petrophysical summary",
        "geometry": "POINT"
    }
]
DEFAULT_URL = "http://127.0.0.1:8082"


def _fetch_all(url, collection, username=None, password=None):
    """Follow 'next' links of an OGC API - Features items endpoint (optional HTTP Basic auth)."""
    import base64
    headers = {}
    if username:
        token = base64.b64encode(f"{username}:{password or ''}".encode()).decode()
        headers["Authorization"] = "Basic " + token
    feats, nxt = [], f"{url.rstrip('/')}/collections/{collection}/items?limit=1000"
    while nxt:
        with urllib.request.urlopen(urllib.request.Request(nxt, headers=headers)) as resp:
            page = json.loads(resp.read().decode("utf-8"))
        feats.extend(page.get("features", []))
        nxt = next((l["href"] for l in page.get("links", []) if l.get("rel") == "next"), None)
    return {"type": "FeatureCollection", "features": feats}


def _to_feature_class(fc, out_fc, geometry):
    tmp = os.path.join(tempfile.mkdtemp(), "layer.geojson")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(fc, f)
    arcpy.conversion.JSONToFeatures(tmp, out_fc, geometry)
    return out_fc


def _add_to_map(path):
    try:
        aprx = arcpy.mp.ArcGISProject("CURRENT")
        if aprx.activeMap:
            aprx.activeMap.addDataFromPath(path)
    except Exception:  # running outside an open project
        pass


class Toolbox:
    def __init__(self):
        self.label = "Well Log Toolkit"
        self.alias = "welllog"
        self.tools = [ImportWellPackage, AddLayersFromService, BuildLayersLocally]


def _layer_param():
    p = arcpy.Parameter(displayName="Layers", name="layers", datatype="GPString",
                        parameterType="Required", direction="Input", multiValue=True)
    p.filter.type = "ValueList"
    p.filter.list = [l["id"] for l in LAYERS]
    p.value = [LAYERS[0]["id"]]
    return p


def _workspace_param():
    p = arcpy.Parameter(displayName="Output geodatabase", name="workspace", datatype="DEWorkspace",
                        parameterType="Required", direction="Input")
    p.value = arcpy.env.workspace
    return p


class AddLayersFromService:
    def __init__(self):
        self.label = "Add Layers From Service"
        self.description = "Copy OGC API - Features collections served by welllog into feature classes."

    def getParameterInfo(self):
        url = arcpy.Parameter(displayName="Service URL", name="url", datatype="GPString",
                              parameterType="Required", direction="Input")
        url.value = DEFAULT_URL
        user = arcpy.Parameter(displayName="Username (if the service requires login)", name="username",
                               datatype="GPString", parameterType="Optional", direction="Input")
        pwd = arcpy.Parameter(displayName="Password", name="password", datatype="GPStringHidden",
                              parameterType="Optional", direction="Input")
        return [url, _layer_param(), _workspace_param(), user, pwd]

    def execute(self, parameters, messages):
        url, ids, ws = parameters[0].valueAsText, parameters[1].values, parameters[2].valueAsText
        user, pwd = parameters[3].valueAsText, parameters[4].valueAsText
        for layer in [l for l in LAYERS if l["id"] in ids]:
            fc = _fetch_all(url, layer["id"], user, pwd)
            out = os.path.join(ws, arcpy.ValidateTableName(layer["id"], ws))
            _add_to_map(_to_feature_class(fc, out, layer["geometry"]))
            messages.addMessage(f"{layer['title']}: {len(fc['features'])} features -> {out}")


class BuildLayersLocally:
    def __init__(self):
        self.label = "Build Layers Locally"
        self.description = "Run welllog in ArcGIS Pro's Python environment and write feature classes."

    def getParameterInfo(self):
        return [_layer_param(), _workspace_param()]

    def execute(self, parameters, messages):
        try:
            from welllog.gis_layers import build_layer
        except ImportError:
            messages.addErrorMessage("Install this repository into a clone of the ArcGIS Pro "
                                     "Python environment first (pip install <repo folder>).")
            raise
        ids, ws = parameters[0].values, parameters[1].valueAsText
        for layer in [l for l in LAYERS if l["id"] in ids]:
            fc = build_layer(layer["id"])
            out = os.path.join(ws, arcpy.ValidateTableName(layer["id"], ws))
            _add_to_map(_to_feature_class(fc, out, layer["geometry"]))
            messages.addMessage(f"{layer['title']}: {len(fc['features'])} features -> {out}")


class ImportWellPackage:
    """GeoPackage from ``welllog package`` -> file geodatabase with relationship classes.

    Relationship classes and attachments need both sides in the same geodatabase, so the
    layers are copied first (Export Features / Export Table, ArcGIS Pro 3.0 or later).
    """
    CHILDREN = ("zones", "tops", "log_samples")

    def __init__(self):
        self.label = "Import Well Package"
        self.description = ("Copy a welllog GeoPackage into a file geodatabase, relate zones, tops and "
                            "log samples to wells by well_id, and attach composite log pictures.")

    def getParameterInfo(self):
        gpkg = arcpy.Parameter(displayName="Well package (.gpkg)", name="gpkg", datatype="DEFile",
                               parameterType="Required", direction="Input")
        gpkg.filter.list = ["gpkg"]
        attach = arcpy.Parameter(displayName="Attach composite log pictures", name="attach",
                                 datatype="GPBoolean", parameterType="Optional", direction="Input")
        attach.value = True
        return [gpkg, _workspace_param(), attach]

    def execute(self, parameters, messages):
        gpkg, ws, attach = parameters[0].valueAsText, parameters[1].valueAsText, parameters[2].value
        folder = os.path.dirname(os.path.abspath(gpkg))
        wells = os.path.join(ws, arcpy.ValidateTableName("wells", ws))
        arcpy.conversion.ExportFeatures(os.path.join(gpkg, "main.wells"), wells)
        for child in self.CHILDREN:
            src = os.path.join(gpkg, "main." + child)
            if not arcpy.Exists(src):
                continue
            out = os.path.join(ws, arcpy.ValidateTableName(child, ws))
            arcpy.conversion.ExportTable(src, out)
            arcpy.management.CreateRelationshipClass(
                wells, out, os.path.join(ws, f"wells_{child}"), "SIMPLE", child, "well",
                "NONE", "ONE_TO_MANY", "NONE", "well_id", "well_id")
            messages.addMessage(f"related {child} to wells on well_id")
        if attach and "log_png" in [f.name for f in arcpy.ListFields(wells)]:
            arcpy.management.EnableAttachments(wells)
            # match table = the wells layer itself; paths in log_png are relative to the .gpkg folder
            arcpy.management.AddAttachments(wells, "well_id", wells, "well_id", "log_png", folder)
            messages.addMessage("attached composite log pictures (pop-up > Attachments)")
        _add_to_map(wells)
