# GIS integrations: ArcGIS Pro, QGIS, GeoLibre

Every layer this package produces can reach your GIS in four ways. Sections 1-3 give the
wells layer alone; section 4 gives the full link between the map and the logs.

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

## 4. Well package: logs linked to the map

```bash
pip install ".[gis]"
welllog package data/real/force2020_balder_grane --out well_package/wells.gpkg --map well_package/map.png
```

writes `well_package/wells.gpkg` and `well_package/logs/<well>.png`. A ready-made copy for the
ten real wells shipped with the repository is in `docs/sample_outputs/well_package/`.

| Layer | Kind | Rows | Key |
|---|---|---|---|
| `wells` | points, EPSG:4326 | one per LAS file | `well_id` (UWI), unique |
| `zones` | table | one per well and zone between tops (gross, net reservoir, net pay, N/G, pay porosity, pay Sw, HPHIH) | `well_id` |
| `tops` | table | one per formation top (MD, TVDSS, x, y) | `well_id` |
| `log_samples` | table | one per depth sample (logs, VSH, PHIE, SW, RES, PAY flags) | `well_id` |

Attributes of `wells`: `well_id`, `uwi`, `name`, `lon`, `lat`, `x`, `y`, `crs` (the native
projected coordinates and their CRS from the LAS header), `kb_m` and `kb_source`, `md_top`,
`md_base` (logged interval), `curves`, QC fields (`rhob_coverage`, `rt_coverage`,
`bad_hole_frac`, `note`), the pay summary (`gross`, `net_reservoir`, `net_pay`, `ntg`,
`phi_pay`, `sw_pay`, `hphih`, and the GR baselines used), `offset_m` (horizontal distance
from the surface location to the middle of the logged interval, for deviated wells),
`las_path` and `log_png` (both relative to the GeoPackage folder).

A GeoPackage written by this package does not store the relationship itself. Define it once,
by hand or with the plug-ins:

### QGIS (3.22 or later)

Automatic: Plugins > Well Log Toolkit > **Open well package (GeoPackage)...** loads the four
layers, creates the three relations, adds the actions and the map tip described below.

By hand:

1. Drag `wells.gpkg` into QGIS and add all four layers.
2. **Project > Properties > Relations > Add Relation**. Referenced (parent) layer `wells`, field
   `well_id`; referencing (child) layer `zones`, field `well_id`. Repeat for `tops` and
   `log_samples`. Identify a well (or open its attribute form) and the related rows appear
   at the bottom of the form.
3. Open the log picture from a well: **Layer Properties > Actions > Add** a new action of type
   *Open URL* with the text `[% 'file:///C:/path/to/well_package/' || "log_png" %]` (use your
   folder). Run it with the Actions tool or the Identify panel. The same works for `las_path`.
4. Or show the picture on hover: in the wells layer's map-tip settings (Layer Properties >
   Display, or the Map Tips tab in recent versions) use
   `<img src="file:///C:/path/to/well_package/[% "log_png" %]" width="360">`, then
   **View > Show Map Tips**.
5. Or show it inside the form: **Attributes Form > log_png > Widget type: Attachment**, with
   the integrated document viewer set to *Image* and paths relative to the project; save the
   project in the `well_package` folder so the relative paths resolve.

### ArcGIS Pro

Automatic: the toolbox tool **Import Well Package** (`arcgis_pro/WellLogToolkit.pyt`) copies
the layers into a file geodatabase, creates the relationship classes and attaches the
pictures.

By hand:

* Quick, no copy: add `wells.gpkg` (layers appear as `main.wells`, `main.zones` ...), then
  right-click the wells layer > **Joins and Relates > Add Relate**: input field `well_id`,
  related table `main.zones`, related field `well_id`. The relate is stored in the map, not
  the data.
* Lasting: relationship classes and attachments need both sides in the same geodatabase.
  Copy the layers into a file geodatabase (**Export Features** for `wells`, **Export Table**
  for the others), then run **Create Relationship Class** (origin `wells`, destination
  `zones`, cardinality one to many, origin primary key and foreign key both `well_id`). The
  pop-up of a well then lists its related zones.
* Pictures in the pop-up: **Enable Attachments** on the copied wells feature class, then
  **Add Attachments** with input join field `well_id`, match table = the same wells feature
  class, match join field `well_id`, match path field `log_png`, and working folder = the
  folder that holds `wells.gpkg`.

### GeoLibre

The plug-in reads the wells layer as GeoJSON (`docs/sample_outputs/well_package/wells.geojson`
is an example). Each feature carries `log_png` and `las_path`; GeoLibre does not model
related tables, so use the GeoPackage in QGIS or ArcGIS Pro for zones, tops and samples.

The QGIS plug-in and ArcGIS Pro toolbox are not run by CI. The GeoPackage itself is tested:
four layers, a unique `well_id` in `wells`, and every row of the three tables pointing at a well.
