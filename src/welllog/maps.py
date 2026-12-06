"""Map of wells coloured by a pay attribute, with each well's logs beside the map.

The map and the log thumbnails share one number per well, so a reader can go from a dot
to its logs. Coordinates are drawn in kilometres of a projected CRS (the wells' own CRS
when they share one, otherwise the local UTM zone); north is up.
"""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec

SEA, LAND, INK, MUTED = "#eef3f7", "#d9d6cf", "#222222", "#6b6b6b"
CMAP = matplotlib.colormaps["Blues"]


def _cmap():
    # single-hue sequential ramp; start above white so zero-pay wells stay visible on the sea
    return matplotlib.colors.LinearSegmentedColormap.from_list(
        "pay", CMAP(np.linspace(0.18, 1.0, 256)))


def _halo(t):
    t.set_path_effects([pe.withStroke(linewidth=3, foreground="white")])
    return t


def well_map(wells, results, path=None, value="net_pay", value_label="net pay (m MD)",
             basemap=None, tops=None, top_level="group", title="", footer="", max_thumbs=12,
             trajectories=None):
    """Draw the map figure.

    wells : GeoDataFrame from ``gis_package.build_package`` (needs well_id, name, x/y/crs or
        geometry, and ``value``).
    results : {well_id: interpreted log DataFrame} (GR, RT, PAY).
    basemap : optional GeoDataFrame of land polygons (e.g. Natural Earth).
    tops : optional tops table; picks with ``level == top_level`` are marked on the logs.
    trajectories : optional {well_id: DataFrame with x, y in the wells' CRS}; drawn as a line
        from the surface location, so deviated wells show where the logs were recorded.
    """
    import geopandas as gpd

    crs = wells["crs"].dropna().unique()
    crs = crs[0] if len(crs) == 1 else wells.estimate_utm_crs()
    w = wells.to_crs(crs).copy()
    w["px"], w["py"] = w.geometry.x / 1000, w.geometry.y / 1000
    w = w.sort_values("py", ascending=False).head(max_thumbs).reset_index(drop=True)
    w["num"] = np.arange(1, len(w) + 1)
    vmax = max(float(np.nanmax(w[value].astype(float))) if w[value].notna().any() else 1.0, 1.0)
    norm = matplotlib.colors.Normalize(0, vmax)
    cmap = _cmap()

    n = len(w)
    ncols = max(1, math.ceil(n / 2))
    fig = plt.figure(figsize=(6.2 + 1.55 * ncols, 8.6))
    gs = GridSpec(2, 2, figure=fig, width_ratios=[6.0, 1.55 * ncols], height_ratios=[1, 1],
                  wspace=0.12, hspace=0.38, left=0.06, right=0.985, top=0.9, bottom=0.15)
    ax = fig.add_subplot(gs[:, 0])
    ax.set_facecolor(SEA)

    pad = max(np.ptp(w.px), np.ptp(w.py)) * 0.18 + 3
    x0, x1 = w.px.min() - pad, w.px.max() + pad
    y0, y1 = w.py.min() - pad, w.py.max() + pad
    if basemap is not None:
        land = basemap.to_crs(crs)
        land = land.set_geometry(land.geometry.scale(1 / 1000, 1 / 1000, origin=(0, 0)))
        land.plot(ax=ax, color=LAND, edgecolor="#9a958b", lw=0.4)
    _graticule(ax, crs, (x0, x1, y0, y1))

    for _, r in w.iterrows():
        traj = (trajectories or {}).get(r.well_id)
        if traj is not None and len(traj):
            tx = np.r_[r.px, traj["x"].to_numpy() / 1000]
            ty = np.r_[r.py, traj["y"].to_numpy() / 1000]
            ax.plot(tx, ty, color=INK, lw=0.8, zorder=3)
    colors = [cmap(norm(v)) if v == v and v is not None else "white" for v in w[value]]
    ax.scatter(w.px, w.py, s=150, c=colors, edgecolor=INK, linewidth=1.0, zorder=4)
    key = []
    for _, r in w.iterrows():
        flag = " *" if isinstance(r.get("note"), str) and r.get("note") else ""
        _halo(ax.annotate(str(r.num), (r.px, r.py), xytext=(8, 5), textcoords="offset points",
                          fontsize=9, fontweight="bold", color=INK, zorder=5))
        key.append(f"{r.num:>2}  {r['name']}{flag}")
    _halo(ax.text(0.62, 0.64, "\n".join(key), transform=ax.transAxes, ha="left", va="top",
                  fontsize=7.5, color=INK, family="monospace", zorder=6, linespacing=1.35))
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal")
    ax.set_xlabel(f"easting (km, {crs})", fontsize=9, color=MUTED)
    ax.set_ylabel("northing (km)", fontsize=9, color=MUTED)
    ax.tick_params(labelsize=8, colors=MUTED)
    _scalebar(ax, (x0, x1, y0, y1))
    _north(ax)
    if basemap is not None:
        _locator(fig, ax, basemap, wells)

    cax = fig.add_axes([0.08, 0.07, 0.30, 0.018])
    cb = fig.colorbar(matplotlib.cm.ScalarMappable(norm, cmap), cax=cax, orientation="horizontal")
    cb.set_label(value_label, fontsize=9); cb.ax.tick_params(labelsize=8)

    sub = GridSpecFromSubplotSpec(2, ncols, subplot_spec=gs[:, 1], hspace=0.42, wspace=0.35)
    for i, r in w.iterrows():
        _thumb(fig, sub[i // ncols, i % ncols], r, results.get(r.well_id), tops, top_level,
               cmap(norm(r[value])) if r[value] == r[value] else "white")
    fig.suptitle(title, x=0.06, ha="left", fontsize=13, color=INK)
    if footer:
        fig.text(0.45, 0.012, footer, fontsize=7.5, color=MUTED, ha="left", va="bottom", wrap=True)
    if path:
        fig.savefig(path, dpi=130)
    return fig


def _thumb(fig, spec, r, res, tops, top_level, color):
    inner = GridSpecFromSubplotSpec(1, 3, subplot_spec=spec, width_ratios=[1, 1, 0.28], wspace=0.08)
    a_gr, a_rt, a_pay = (fig.add_subplot(inner[0, k]) for k in range(3))
    a_gr.set_title(f"{r.num}  {r.well_id}", fontsize=7.5, loc="left", color=INK, pad=13)
    val = r.get("net_pay")
    a_gr.text(0, 1.015, "no interpretation" if val is None or val != val else f"net pay {val:.0f} m",
              transform=a_gr.transAxes, fontsize=7, color=MUTED, va="bottom")
    if res is None:
        for a in (a_gr, a_rt, a_pay):
            a.set_axis_off()
        return
    d = res.index.to_numpy()
    a_gr.plot(res["GR"], d, color="#2e7d32", lw=0.5)
    a_gr.set_xlim(0, 150)
    a_rt.semilogx(res["RT"], d, color=INK, lw=0.5)
    a_rt.set_xlim(0.2, 200)
    a_pay.fill_betweenx(d, 0, 1, where=res["PAY"].to_numpy(bool), color="#08306b", lw=0, step="mid")
    a_pay.set_xlim(0, 1)
    a_pay.scatter([0.5], [1.0], s=40, color=color, edgecolor=INK, transform=a_pay.transAxes,
                  clip_on=False, zorder=5)
    for a, lab in ((a_gr, "GR"), (a_rt, "RT"), (a_pay, "pay")):
        a.set_ylim(d.max(), d.min())
        a.tick_params(labelsize=6, length=2, colors=MUTED)
        a.set_xlabel(lab, fontsize=6.5, color=MUTED, labelpad=1)
        a.grid(alpha=0.25, lw=0.4)
        if a is not a_gr:
            a.set_yticklabels([])
    if spec.colspan.start == 0:
        a_gr.set_ylabel("MD (m)", fontsize=7, color=MUTED, labelpad=1)
    a_pay.set_xticks([])
    a_rt.set_xticks([1, 10, 100]); a_rt.set_xticklabels(["1", "10", "100"])
    a_gr.set_xticks([0, 75, 150])
    if tops is not None:
        t = tops[(tops["well_id"] == r.well_id)]
        if "level" in t:
            t = t[t["level"] == top_level]
        for _, row in t.iterrows():
            if d.min() <= row.md <= d.max():
                for a in (a_gr, a_rt, a_pay):
                    a.axhline(row.md, color=MUTED, lw=0.5, ls="--")
                a_rt.text(0.98, row.md, row.surface.replace(" GP.", "").title(), fontsize=5,
                          color=MUTED, ha="right", va="bottom", transform=a_rt.get_yaxis_transform())


def _graticule(ax, crs, ext):
    from pyproj import Transformer
    inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    x0, x1, y0, y1 = ext
    lons, lats = inv.transform([x0 * 1000, x1 * 1000, x0 * 1000, x1 * 1000],
                               [y0 * 1000, y0 * 1000, y1 * 1000, y1 * 1000])
    step = 0.1 if max(lons) - min(lons) < 1.2 else 0.5
    for lon in np.arange(math.floor(min(lons) / step) * step, max(lons) + step, step):
        la = np.linspace(min(lats) - 0.2, max(lats) + 0.2, 50)
        gx, gy = fwd.transform(np.full_like(la, lon), la)
        ax.plot(np.array(gx) / 1000, np.array(gy) / 1000, color="white", lw=0.8, zorder=1)
        bx = fwd.transform(lon, min(lats))[0] / 1000
        if x0 < bx < x1:
            ax.text(bx, y0, f"{lon:.1f}°E", fontsize=7, color=MUTED, ha="center", va="bottom")
    for lat in np.arange(math.floor(min(lats) / step) * step, max(lats) + step, step):
        lo = np.linspace(min(lons) - 0.3, max(lons) + 0.3, 50)
        gx, gy = fwd.transform(lo, np.full_like(lo, lat))
        ax.plot(np.array(gx) / 1000, np.array(gy) / 1000, color="white", lw=0.8, zorder=1)
        by = fwd.transform(min(lons), lat)[1] / 1000
        if y0 < by < y1:
            ax.text(x0, by, f" {lat:.1f}°N", fontsize=7, color=MUTED, ha="left", va="bottom")


def _scalebar(ax, ext):
    x0, x1, y0, y1 = ext
    length = 10 if (x1 - x0) > 25 else 5
    bx, by = x0 + 0.05 * (x1 - x0), y0 + 0.06 * (y1 - y0)
    ax.plot([bx, bx + length], [by, by], color=INK, lw=3, solid_capstyle="butt", zorder=6)
    _halo(ax.text(bx + length / 2, by + 0.012 * (y1 - y0), f"{length} km", ha="center",
                  va="bottom", fontsize=8, color=INK, zorder=6))


def _north(ax):
    ax.annotate("N", xy=(0.95, 0.93), xytext=(0.95, 0.83), xycoords="axes fraction",
                ha="center", va="center", fontsize=10, color=INK,
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2))


def _locator(fig, ax, basemap, wells):
    lon, lat = wells.geometry.x, wells.geometry.y
    cx, cy = float(lon.mean()), float(lat.mean())
    ins = ax.inset_axes([0.015, 0.67, 0.30, 0.32])
    ins.set_facecolor(SEA)
    basemap.plot(ax=ins, color=LAND, edgecolor="#9a958b", lw=0.3)
    ins.set_xlim(cx - 7, cx + 7); ins.set_ylim(cy - 5, cy + 4.5)
    ins.set_aspect(1 / math.cos(math.radians(cy)))
    ins.add_patch(matplotlib.patches.Rectangle((lon.min() - 0.15, lat.min() - 0.1),
                                               lon.max() - lon.min() + 0.3, lat.max() - lat.min() + 0.2,
                                               fill=False, edgecolor="#b2182b", lw=1.2))
    ins.set_xticks([]); ins.set_yticks([]); ins.set_xlabel(""); ins.set_ylabel("")
    for s in ins.spines.values():
        s.set_edgecolor(MUTED)
    ins.text(0.03, 0.04, "North Sea", transform=ins.transAxes, fontsize=6.5, color=MUTED)
