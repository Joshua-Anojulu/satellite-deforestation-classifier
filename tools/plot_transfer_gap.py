"""Draw docs/transfer-gap.png, the figure at the top of the README.

One row per study area, one dot per detector, F1 against Global Forest Watch on
the x axis, and the eight-site mean on a separate row at the bottom. Numbers come
from tools/results_table.py, which reads the committed results table.

Run:  python tools/plot_transfer_gap.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.results_table import METHODS, mean, read_sites, sample_sd  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "transfer-gap.png"

# Categorical slots 1-3 of a palette checked for colour-vision deficiency, so the
# three detectors stay apart for a red-green or blue-yellow colourblind reader.
COLOR = {"cnn": "#257de0", "adabn": "#f47230", "ndvi": "#00b894"}
LABEL = {"cnn": "ResNet50, no adaptation",
         "adabn": "ResNet50 + AdaBN",
         "ndvi": "NDVI difference (no learning)"}

INK = "#191919"
MUTED = "#666666"
RULE = "#d8d8d8"


def main() -> None:
    sites = read_sites()
    means = {m: mean(s.f1[m] for s in sites) for m in METHODS}
    sds = {m: sample_sd([s.f1[m] for s in sites]) for m in METHODS}

    n = len(sites)
    # Rows run top to bottom in table order; the mean row sits below a rule.
    y_site = {s.name: n - i for i, s in enumerate(sites)}
    y_mean = -0.6

    fig, ax = plt.subplots(figsize=(8.0, 5.2), dpi=150)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    for s in sites:
        y = y_site[s.name]
        lo = min(s.f1[m] for m in METHODS)
        hi = max(s.f1[m] for m in METHODS)
        ax.plot([lo, hi], [y, y], color=RULE, lw=1.4, zorder=1,
                solid_capstyle="round")
        for m in METHODS:
            ax.plot(s.f1[m], y, "o", ms=9, color=COLOR[m], zorder=3,
                    markeredgecolor="white", markeredgewidth=1.6)

    # Mean row, below a separating rule.
    ax.axhline(0.3, color=RULE, lw=1, zorder=0)
    lo = min(means[m] for m in METHODS)
    hi = max(means[m] for m in METHODS)
    ax.plot([lo, hi], [y_mean, y_mean], color=RULE, lw=1.4, zorder=1,
            solid_capstyle="round")
    for m in METHODS:
        ax.plot(means[m], y_mean, "o", ms=11, color=COLOR[m], zorder=3,
                markeredgecolor="white", markeredgewidth=1.8)
        ax.annotate(f"{means[m]:.2f}", (means[m], y_mean), textcoords="offset points",
                    xytext=(0, -17), ha="center", va="top", fontsize=9.5,
                    color=INK, fontweight="bold")

    # Mark the sites where the plain CNN returns nothing usable. They are not
    # adjacent rows, so each dot is labelled where it sits rather than bracketed.
    for s in sites:
        if s.f1["cnn"] <= 0.01:
            ax.annotate("0.00", (s.f1["cnn"], y_site[s.name]),
                        textcoords="offset points", xytext=(11, 0),
                        ha="left", va="center", fontsize=8.5, color=MUTED,
                        zorder=4,
                        bbox=dict(boxstyle="square,pad=0.15", fc="white", ec="none"))

    labels = [f"{_display_name(s.name)}  ({_short_biome(s.biome)})" for s in sites]
    ax.set_yticks([y_site[s.name] for s in sites] + [y_mean])
    ax.set_yticklabels(labels + ["mean of 8 sites"], fontsize=10, color=INK)
    for tick, s in zip(ax.get_yticklabels(), sites):
        tick.set_color(INK)
    ax.get_yticklabels()[-1].set_fontweight("bold")

    ax.set_xlim(-0.025, 0.745)
    ax.set_ylim(y_mean - 0.95, n + 1.15)
    ax.set_xticks([0, 0.2, 0.4, 0.6])
    ax.set_xlabel("F1 against Global Forest Watch  (cells with \u226525% tree-cover loss)",
                  fontsize=10, color=MUTED, labelpad=8)
    ax.tick_params(axis="x", colors=MUTED, labelsize=9.5, length=0)
    ax.tick_params(axis="y", length=0)
    ax.xaxis.grid(True, color="#eeeeee", lw=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)

    handles = [Line2D([], [], marker="o", ls="", ms=8, color=COLOR[m],
                      markeredgecolor="white", markeredgewidth=1.4, label=LABEL[m])
               for m in METHODS]
    leg = ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.0),
                    ncol=3, frameon=False, fontsize=9.5, handletextpad=0.35,
                    columnspacing=1.6)
    for text in leg.get_texts():
        text.set_color(INK)

    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, facecolor="white", bbox_inches="tight", pad_inches=0.22)
    print(f"Wrote {OUT}")
    for m in METHODS:
        print(f"  {LABEL[m]:32s} mean F1 {means[m]:.3f} +/- {sds[m]:.3f}")


def _short_biome(biome: str) -> str:
    """Trim the table's biome string to what fits a y-axis label."""
    head = biome.split("/")[0].strip()
    head = head.replace("Congo Basin rainforest", "Congo Basin")
    head = head.replace("Chiquitano dry forest", "dry forest")
    head = head.split("(")[0].strip() or biome
    return head if head == "Amazon" or head == "Congo Basin" else head.lower()


# The results table is plain ASCII; the figure can spell the places properly.
_ACCENTED = {"Rondonia": "Rond\u00f4nia", "Sao Felix do Xingu": "S\u00e3o F\u00e9lix do Xingu"}


def _display_name(name: str) -> str:
    return _ACCENTED.get(name, name)


if __name__ == "__main__":
    main()
