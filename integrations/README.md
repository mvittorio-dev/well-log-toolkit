# GIS integrations: ArcGIS Pro, QGIS, GeoLibre

Every layer this package produces can reach your GIS three ways.

| Layer id | Title | Geometry |
|---|---|---|
| `wells` | Wells with petrophysical summary | Point |

## 1. Live feature service (OGC API - Features)

```bash
pip install ".[server]"
welllog serve --port 8082          # http://127.0.0.1:8082/collections
```

* **ArcGIS Pro**: Insert > Connections > Server > **New OGC API Server**, URL `http://127.0.0.1:8082`.
  The collections appear under *Servers* in the Catalog pane; drag one onto the map.
  ArcGIS Pro treats OGC API layers as read-only.
* **QGIS**: Layer > Add Layer > **Add WFS / OGC API - Features Layer** > New, URL `http://127.0.0.1:8082`.
* **GeoLibre**: use the plugin below, or any client that reads GeoJSON from
  `/collections/<id>/items`.

Host the service behind your organisation's reverse proxy and authentication if the data is
not public; the built-in server has no access control.

## 2. Plug-ins

| Platform | Folder | Install |
|---|---|---|
| ArcGIS Pro | `arcgis_pro/WellLogToolkit.pyt` | Catalog > Toolboxes > Add Toolbox |
| QGIS 3.22+ | `qgis/well_log_toolkit/` | copy the folder into your QGIS profile's `python/plugins/`, then enable it in Plugins > Manage |
| GeoLibre | `geolibre/well-log-toolkit/` | GeoLibre plugin manager > install from folder, zip or the raw `plugin.json` URL |

The ArcGIS Pro toolbox copies service layers into a geodatabase as editable feature classes,
or builds them locally if the package is installed in a clone of Pro's Python environment.
These plug-ins are not exercised by CI (no ArcGIS licence, QGIS or GeoLibre runtime in CI);
please report issues.

## 3. Files

```bash
welllog export layers/                 # GeoJSON (no extra dependencies)
pip install ".[gis]"
welllog export layers/ --format gpkg   # GeoPackage: ArcGIS Pro, QGIS
welllog export layers/ --format parquet  # GeoParquet: QGIS, GeoLibre (cloud-native)
welllog export layers/ --format fgb    # FlatGeobuf: QGIS, GeoLibre (cloud-native)
```

All outputs use WGS 84 longitude/latitude (EPSG:4326).
