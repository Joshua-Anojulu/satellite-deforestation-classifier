"""Draw docs/question.png: the same frozen networks, asked two different questions.

One row a detector, its mean F1 over the eight sites on the x axis: a full dot on the pictures as in the
study, a ring without the clouds. The numbers come from paper/backbones.json.

Run:  python tools/plot_question.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.backbones_table import DATA, WAYS, overall, trained  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "question.png"
LAND, LOSS, NDVI = "#257de0", "#c2417c", "#00b894"              # NDVI as in transfer-gap.png
INK, MUTED, RULE = "#191919", "#666666", "#d8d8d8"
NETWORKS = {"resnet50_frozen": "ResNet50, frozen", "dinov2_small": "DINOv2 small, frozen", "dinov2_base": "DINOv2 base, frozen"}


def rows(data):
    """(what the row is called, its colour, the value on the study's pictures, the value without the clouds)"""
    def both(name):
        return [overall(data, kind, name) for kind in ("study", "clear")]
    resnets = [mean(trained(data, kind, WAYS["cnn"])) for kind in ("study", "clear")]
    return [
        ("Which of ten kinds of land is this?", [("ResNet50, trained on EuroSAT", LAND, *resnets),
                                                 *((label, LAND, *both(f"{name}, {WAYS['cnn']}")) for name, label in NETWORKS.items())]),
        ("Was forest lost here?", [("colours, no network", LOSS, *both(f"colours, {WAYS['taught']}")),
                                   *((label, LOSS, *both(f"{name}, {WAYS['taught']}")) for name, label in NETWORKS.items())]),
        ("For comparison, nothing learned", [("NDVI's rule", NDVI, *both("ndvi")), ("every square called lost", MUTED, *both("every square"))])]


def draw(data, out=OUT):
    groups = rows(data)
    fig, ax = plt.subplots(figsize=(8.0, 5.4), dpi=150)
    fig.patch.set_facecolor("white")
    y, ticks = 0.0, []
    for title, members in groups:
        ax.text(0, y + 0.1, title, fontsize=10.5, fontweight="bold", color=INK, va="center", ha="left")
        y -= 1
        for label, colour, study, clear in members:
            ax.plot([study, clear], [y, y], color=RULE, lw=1.6, zorder=1, solid_capstyle="round")
            ax.plot(clear, y, "o", ms=9, mfc="white", mec=colour, mew=2, zorder=3)
            ax.plot(study, y, "o", ms=10, color=colour, mec="white", mew=1.4, zorder=4)
            right = max(study, clear)
            ax.annotate(f"{study:.2f}" if abs(study - clear) < 0.005 else f"{study:.2f}, {clear:.2f}", (right, y),
                        textcoords="offset points", xytext=(11, 0), va="center", fontsize=9, color=MUTED)
            ticks.append((y, label))
            y -= 1
        y -= 0.45
    ax.set_yticks([at for at, _ in ticks], [label for _, label in ticks], fontsize=10, color=INK)
    ax.set_ylim(y + 0.9, 0.7)
    ax.set_xlim(0, 0.62)
    ax.set_xticks([0, 0.2, 0.4, 0.6])
    ax.set_xlabel("mean F1 against Global Forest Watch, eight sites", fontsize=10, color=MUTED, labelpad=8)
    ax.tick_params(axis="x", colors=MUTED, labelsize=9.5, length=0)
    ax.tick_params(axis="y", length=0)
    ax.xaxis.grid(True, color="#eeeeee", lw=1)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_visible(False)
    marks = [Line2D([], [], marker="o", ls="", ms=9, color=MUTED, mec="white", mew=1.2, label="pictures as in the study"),
             Line2D([], [], marker="o", ls="", ms=8, mfc="white", mec=MUTED, mew=2, label="without the clouds")]
    ax.legend(handles=marks, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=2, frameon=False, fontsize=9.5, handletextpad=0.35)
    fig.tight_layout()
    fig.savefig(out, facecolor="white", bbox_inches="tight", pad_inches=0.22)
    plt.close(fig)


if __name__ == "__main__":
    draw(json.loads(DATA.read_text()))
    print(f"Wrote {OUT}")
