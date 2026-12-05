"""Composite log display and Pickett plot."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def composite(res, title="", path=None, facies=None):
    tracks = 5 if facies is None else 6
    fig, ax = plt.subplots(1, tracks, figsize=(2.1 * tracks, 9), sharey=True)
    d = res.index
    ax[0].plot(res["GR"], d, color="#2e7d32", lw=0.7); ax[0].set_xlim(0, 160); ax[0].set_xlabel("GR (API)")
    ax[0].fill_betweenx(d, res["GR"], 160, where=res.get("PAY", False), color="#c62828", alpha=0.25)
    ax[1].semilogx(res["RT"], d, color="#111", lw=0.7); ax[1].set_xlim(0.2, 2000); ax[1].set_xlabel("RT (ohm.m)")
    ax[2].plot(res["RHOB"], d, color="#c62828", lw=0.7); ax[2].set_xlim(1.95, 2.95); ax[2].set_xlabel("RHOB 1.95-2.95 (red)\nNPHI 0.45 to -0.15 (blue)")
    if "NPHI" in res:
        tw = ax[2].twiny(); tw.plot(res["NPHI"], d, color="#1565c0", lw=0.7, ls="--")
        tw.set_xlim(0.45, -0.15); tw.set_xticks([])
    ax[3].plot(res["PHIE"], d, color="#1565c0", lw=0.8); ax[3].plot(res["VSH"], d, color="#8d6e63", lw=0.8)
    ax[3].set_xlim(0, 1); ax[3].set_xlabel("PHIE (blue), VSH (brown)")
    ax[4].plot(res["SW"], d, color="#111", lw=0.8); ax[4].set_xlim(1, 0); ax[4].set_xlabel("SW (v/v)")
    ax[4].fill_betweenx(d, res["SW"], 1, where=res["PAY"], color="#2e7d32", alpha=0.4)
    if facies is not None:
        codes = {f: i for i, f in enumerate(sorted(set(facies)))}
        img = np.array([codes[f] for f in facies])[:, None]
        ax[5].imshow(img, aspect="auto", extent=[0, 1, d.max(), d.min()], cmap="tab10",
                     vmin=0, vmax=9, interpolation="nearest")
        ax[5].set_xticks([]); ax[5].set_xlabel("facies")
        for f, i in codes.items():
            ax[5].plot([], [], "s", color=plt.cm.tab10(i), label=f)
        ax[5].legend(fontsize=6, loc="lower right")
    ax[0].set_ylim(d.max(), d.min()); ax[0].set_ylabel("depth")
    for a in ax:
        a.grid(alpha=0.3); a.xaxis.set_label_position("top")
    fig.suptitle(title)
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig


def pickett(rt, phi, m, a_rw, n=2.0, path=None, title="Pickett plot"):
    fig, ax = plt.subplots(figsize=(5.5, 5))
    ax.loglog(rt, phi, ".", ms=2, alpha=0.4, color="#555")
    r = np.logspace(-1, 4, 50)
    for sw in (1.0, 0.5, 0.3, 0.2):
        ax.loglog(r, (a_rw / (r * sw ** n)) ** (1 / m), lw=1, label=f"Sw = {sw:.0%}")
    ax.set_xlim(0.1, 2000); ax.set_ylim(0.01, 0.5)
    ax.set_xlabel("RT (ohm.m)"); ax.set_ylabel("porosity (v/v)")
    ax.set_title(f"{title}: m = {m:.2f}, a·Rw = {a_rw:.3f}"); ax.legend(fontsize=7); ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    return fig
