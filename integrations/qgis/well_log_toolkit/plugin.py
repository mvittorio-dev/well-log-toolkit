"""QGIS plugin for Well Log Toolkit. Not exercised by CI (needs a QGIS install)."""
import json
import os
import tempfile

from qgis.core import QgsAction, QgsDataSourceUri, QgsProject, QgsRelation, QgsVectorLayer
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtWidgets import QAction, QFileDialog, QInputDialog, QLineEdit, QMessageBox

LAYERS = [
    {
        "id": "wells",
        "title": "Wells with petrophysical summary",
        "geometry": "POINT"
    }
]
MENU = "&Well Log Toolkit"
DEFAULT_URL = "http://127.0.0.1:8082"


class Plugin:
    def __init__(self, iface):
        self.iface, self.actions = iface, []

    def initGui(self):
        for label, slot in (("Open well package (GeoPackage)...", self.open_package),
                            ("Connect to service...", self.connect_service),
                            ("Build layers locally", self.build_local)):
            action = QAction(label, self.iface.mainWindow())
            action.triggered.connect(slot)
            self.iface.addPluginToMenu(MENU, action)
            self.actions.append(action)

    def unload(self):
        for action in self.actions:
            self.iface.removePluginMenu(MENU, action)

    def open_package(self):
        path, _ = QFileDialog.getOpenFileName(self.iface.mainWindow(), "Well package", "",
                                              "GeoPackage (*.gpkg)")
        if path:
            msg = load_package(path)
            self.iface.messageBar().pushInfo("Well Log Toolkit", msg)

    def connect_service(self):
        url, ok = QInputDialog.getText(self.iface.mainWindow(), "Well Log Toolkit",
                                       "OGC API - Features root URL:", text=DEFAULT_URL)
        if not ok or not url:
            return
        user, _ = QInputDialog.getText(self.iface.mainWindow(), "Well Log Toolkit",
                                       "Username (leave empty if the service is open):")
        pwd = ""
        if user:
            pwd, _ = QInputDialog.getText(self.iface.mainWindow(), "Well Log Toolkit", "Password:",
                                          QLineEdit.Password)
        for layer in LAYERS:
            uri = QgsDataSourceUri()
            uri.setParam("url", url.rstrip("/"))
            uri.setParam("typename", layer["id"])
            if user:
                uri.setUsername(user)
                uri.setPassword(pwd)
            vl = QgsVectorLayer(uri.uri(False), layer["title"], "OAPIF")
            if vl.isValid():
                QgsProject.instance().addMapLayer(vl)
            else:
                QMessageBox.warning(None, "Well Log Toolkit", f"Could not load {layer['id']} from {url}")

    def build_local(self):
        try:
            from welllog.gis_layers import build_layer
        except ImportError:
            QMessageBox.warning(None, "Well Log Toolkit",
                                "Install the welllog package into QGIS's Python first "
                                "(e.g. from the OSGeo4W shell: pip install <repo folder>).")
            return
        folder = tempfile.mkdtemp()
        for layer in LAYERS:
            path = os.path.join(folder, layer["id"] + ".geojson")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(build_layer(layer["id"]), f)
            QgsProject.instance().addMapLayer(QgsVectorLayer(path, layer["title"], "ogr"))


CHILD_TABLES = ("zones", "tops", "log_samples")


def load_package(path, project=None):
    """Load a welllog GeoPackage and wire it up the way the README describes.

    * adds the wells layer and the zones / tops / log_samples tables;
    * creates one project relation per table (wells.well_id = table.well_id), so the
      attribute form of a well lists its zones, tops and samples;
    * adds two actions to the wells layer, "Open composite log" and "Open LAS file"
      (Identify a well, then right-click > Actions, or the Actions toolbar button);
    * sets a map tip that shows the composite log picture (View > Show Map Tips).
    Paths stored in the layer are relative to the GeoPackage; they are resolved here.
    """
    project = project or QgsProject.instance()
    folder = os.path.dirname(os.path.abspath(path))
    layers = {}
    for name in ("wells",) + CHILD_TABLES:
        vl = QgsVectorLayer(f"{path}|layername={name}", name, "ogr")
        if vl.isValid():
            project.addMapLayer(vl)
            layers[name] = vl
    wells = layers.get("wells")
    if wells is None:
        return "No 'wells' layer in " + path
    made = []
    for child in CHILD_TABLES:
        if child not in layers:
            continue
        rel = QgsRelation()
        rel.setId(f"wells_{child}_{wells.id()}")
        rel.setName(f"{child} of well")
        rel.setReferencedLayer(wells.id())          # parent: one well
        rel.setReferencingLayer(layers[child].id())  # child: many rows
        rel.addFieldPair("well_id", "well_id")      # (child field, parent field)
        if rel.isValid():
            project.relationManager().addRelation(rel)
            made.append(child)
    base = QUrl.fromLocalFile(folder).toString()
    open_url = getattr(QgsAction, "OpenUrl", None)
    if open_url is None:  # newer QGIS keeps the enum on Qgis
        from qgis.core import Qgis
        open_url = Qgis.AttributeActionType.OpenUrl
    names = wells.fields().names()
    for field, label in (("log_png", "Open composite log"), ("las_path", "Open LAS file")):
        if field in names:
            wells.actions().addAction(QgsAction(open_url, label, f"[% '{base}/' || \"{field}\" %]"))
    if "log_png" in names:
        wells.setMapTipTemplate(
            '<b>[% "name" %]</b><br>net pay [% round("net_pay", 1) %] m, '
            'pay porosity [% round("phi_pay", 3) %], pay Sw [% round("sw_pay", 2) %]<br>'
            f'<img src="{base}/[% "log_png" %]" width="360">')
    return f"Loaded {len(layers)} layers; relations: {', '.join(made) or 'none'}"
