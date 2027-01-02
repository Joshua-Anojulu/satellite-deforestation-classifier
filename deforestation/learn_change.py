"""
One linear layer that learns the question itself: was forest lost in this square?

run_all_sites.py asks a classifier of European land what it sees in 2016 and in 2024, and compares
the two answers. Here the layer on top gets the features of both pictures at once and learns from
the record of Global Forest Watch at seven sites. Then it is scored at the eighth, which it has never
seen. Every site is the unseen one once. docs/backbones.md has the plan and what came out.

The features come from a frozen backbone (src/backbones.py), or from no network at all:

    colours      the mean and the spread of the four bands in the square, in each picture
    greenness    the mean and the spread of its NDVI, in each picture

or from several of them side by side, as in dinov2_small+colours.

Run:  python -m deforestation.learn_change dinov2_small          # taught at seven sites, scored at the eighth, eight times
      python -m deforestation.learn_change dinov2_small --keep   # taught at all eight, and kept for watch.py
"""
import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import rasterio
from scipy.special import expit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation import patchify
from deforestation.run_all_sites import HEADLINE, SITES_DIR, STRIDE, folder
from deforestation.sites import SITES, gfc_url
from deforestation.validate_gfw import build_reference, score

PLAIN = ("colours", "greenness")
DECAYS = [10.0 ** power for power in range(-4, 1)]
OVER = ("the picture", "the sites")            # what the features are standardised over. The first is the idea of AdaBN
LIMITS = np.linspace(0.01, 0.99, 99)           # from which probability on a square counts as lost
KEPT = Path(__file__).resolve().parent / "layers"


# ---- what is known about a square ----

def measure(tif, which):
    """Mean and spread of every band, or of NDVI, in every square of the grid that patchify.py cuts."""
    with rasterio.open(tif) as scene:
        bands = scene.read().astype(np.float32)                        # red, green, blue, near infrared
    if which == "greenness":
        bands = ((bands[3] - bands[0]) / (bands[3] + bands[0] + 1e-6))[None]
    size, out = patchify.PATCH, []
    for y in range(0, bands.shape[1] - size + 1, STRIDE):
        for x in range(0, bands.shape[2] - size + 1, STRIDE):
            square = bands[:, y:y + size, x:x + size].reshape(len(bands), -1)
            out.append(np.concatenate([square.mean(1), square.std(1)]))
    return np.stack(out)


def look(name, patches, batch_size=128):
    """What the frozen backbone makes of every square."""
    import torch
    from PIL import Image

    from src.backbones import Frozen
    from src.data import build_transforms
    from src.utils import get_device, half_precision

    device = get_device()
    model = Frozen(name).to(device, memory_format=torch.channels_last).eval()
    _, plain = build_transforms()
    out = []
    with torch.inference_mode(), half_precision(device):
        for start in range(0, len(patches), batch_size):
            images = torch.stack([plain(Image.fromarray(p)) for p in patches[start:start + batch_size]])
            out.append(model.features(images.to(device)).float().cpu().numpy())
    return np.concatenate(out)


def gather(name, key, work):
    """The features of every square in both pictures, and where the square lies on the grid."""
    sides = []
    for year in (2016, 2024):
        tif, squares = SITES_DIR / f"{key}_{year}.tif", work / f"{key}_{year}.npz"
        patchify.patchify(str(tif), str(squares), stride=STRIDE)
        sides.append(np.hstack([measure(tif, part) if part in PLAIN else look(part, np.load(squares)["patches"]) for part in name.split("+")]))
    return {"sides": sides, "place": np.load(squares)["grid_rc"]}


def record(key, work, place, share=HEADLINE):
    """Whether each square lost at least that share of its forest, by Global Forest Watch."""
    return build_reference(str(work / f"{key}_2024.npz"), gfc_url(key), 2016, 2024, min_loss_frac=share)[place[:, 0], place[:, 1]]


# ---- the one layer ----

def standard(features, like):
    return (features - like.mean(0)) / (like.std(0) + 1e-6)


class Layer:
    """One weight for each feature of 2016 and of 2024. `alone`: it wants them standardised over the picture itself."""

    def __init__(self, weight, bias, alone):
        self.weight, self.bias, self.alone = np.asarray(weight, dtype=np.float64), float(bias), bool(alone)

    def says(self, sides):
        """The probability that the forest was lost, for every square."""
        sides = [standard(side, side) for side in sides] if self.alone else sides
        return expit(np.hstack(sides) @ self.weight + self.bias)


def teach(sites, learn_from, over, decays):
    """A layer for every weight decay, taught at these sites."""
    import torch

    from src.probe import fit

    alone = over == "the picture"
    like = None if alone else [np.concatenate([sites[key]["sides"][n] for key in learn_from]) for n in (0, 1)]
    rows, lost = [], []
    for key in learn_from:
        apart = (sites[key]["place"] % (patchify.PATCH // STRIDE) == 0).all(1)                   # squares that don't overlap
        rows.append(np.hstack([standard(side, side if alone else like[n])[apart] for n, side in enumerate(sites[key]["sides"])]))
        lost.append(sites[key]["lost"][apart])
    rows, lost = torch.tensor(np.concatenate(rows)).float(), torch.tensor(np.concatenate(lost)).long()
    out = []
    for decay in decays:
        weights, biases = (part.double().numpy() for part in fit(rows, lost, decay, kinds=2))
        weight, bias = weights[1] - weights[0], biases[1] - biases[0]
        if not alone:                          # the common scale goes into the weights, so the layer takes the features as they are
            middle, spread = (np.concatenate([how(side, axis=0) for side in like]) for how in (np.mean, np.std))
            weight = weight / (spread + 1e-6)
            bias = bias - weight @ middle
        out.append(Layer(weight, bias, alone))
    return out


def f1_at(said, lost, limits):
    flagged = said[:, None] >= limits
    return 2 * (flagged & lost[:, None]).sum(0) / np.maximum(flagged.sum(0) + lost.sum(), 1)


def grade(ways, site, limits):
    """F1 at a site for every way to set the layer up: what it is standardised over, the weight decay, the limit."""
    return np.stack([[f1_at(layer.says(site["sides"]), site["lost"], limits) for layer in layers] for layers in ways])


def settle(worth, decays, limits):
    """The way that did best on average over the sites that were tried."""
    mean = np.mean(worth, axis=0)
    over, decay, limit = np.unravel_index(mean.argmax(), mean.shape)
    return OVER[over], decays[decay], float(limits[limit]), {
        "standardised_over": OVER[over], "weight_decay": decays[decay], "limit": round(float(limits[limit]), 2),
        "f1_at_the_others": round(float(mean.max()), 4)}


def light(sites):
    return {key: {**site, "sides": [side.astype(np.float32) for side in site["sides"]]} for key, site in sites.items()}


def learn(sites, decays=DECAYS, limits=LIMITS):
    """Every site judged by a layer that was taught, and set up, at the others. Returns {site: (flags, how it was set up)}."""
    sites, worth = light(sites), {}                    # worth[the site left aside, another one]: F1 there, for every way
    for pair in combinations(sites, 2):
        others = [key for key in sites if key not in pair]
        ways = [teach(sites, others, over, decays) for over in OVER]
        for aside, tried in (pair, pair[::-1]):        # the layer knows neither, so what it says at one can serve the other
            worth[aside, tried] = grade(ways, sites[tried], limits)
        print(f"  without {pair[0]} and {pair[1]}: taught at {len(others)} sites", flush=True)
    out = {}
    for aside in sites:
        others = [key for key in sites if key != aside]
        over, decay, limit, how = settle([worth[aside, tried] for tried in others], decays, limits)
        layer, = teach(sites, others, over, [decay])
        out[aside] = layer.says(sites[aside]["sides"]) >= limit, how
    return out


def finish(sites, decays=DECAYS, limits=LIMITS):
    """The layer to keep: set up by leaving each site out in turn, then taught at all of them."""
    sites, worth = light(sites), []
    for aside in sites:
        others = [key for key in sites if key != aside]
        worth.append(grade([teach(sites, others, over, decays) for over in OVER], sites[aside], limits))
        print(f"  without {aside}: taught at {len(others)} sites", flush=True)
    over, decay, limit, how = settle(worth, decays, limits)
    layer, = teach(sites, list(sites), over, [decay])
    return layer, limit, how


def write(path, name, layer, limit, how):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"features": name, "alone": layer.alone, "limit": round(limit, 2), **how, "bias": layer.bias,
                                "weight": [float(f"{w:.6g}") for w in layer.weight]}) + "\n")


def read(name):
    """(features, layer, limit) of a layer that was kept."""
    kept = json.loads((KEPT / f"{name}.json").read_text())
    return kept["features"], Layer(kept["weight"], kept["bias"], kept["alone"]), kept["limit"]


def main(name, keep=False):
    work = folder(f"change_{name}")
    work.mkdir(parents=True, exist_ok=True)
    sites = {}
    for key in SITES:
        if not SITES[key].get("exclude"):
            sites[key] = gather(name, key, work)
            sites[key]["lost"] = record(key, work, sites[key]["place"])
            print(f"{key}: {len(sites[key]['lost'])} squares, {int(sites[key]['lost'].sum())} of them lost", flush=True)
    if keep:
        write(KEPT / f"{name}.json", name, *finish(sites))
        print(f"kept in {KEPT / f'{name}.json'}")
        return
    for key, (flags, how) in learn(sites).items():
        result = score(flags, sites[key]["lost"], 2016, 2024, HEADLINE)
        (work / f"{key}_result.json").write_text(json.dumps({"biome": SITES[key]["biome"], "taught": {f"{HEADLINE:.2f}": result | how}}, indent=1) + "\n")
        print(f"{key:20s} F1 {result['f1']:.3f}  precision {result['precision']:.2f}  recall {result['recall']:.2f}  {how}", flush=True)


def known(name):
    from src.backbones import FROZEN
    if strange := set(name.split("+")) - {*FROZEN, *PLAIN}:
        raise argparse.ArgumentTypeError(f"{', '.join(sorted(strange))} is none of {', '.join([*FROZEN, *PLAIN])}")
    return name


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Teach one linear layer to see forest loss, and score it where it has never been.")
    ap.add_argument("features", type=known)
    ap.add_argument("--keep", action="store_true", help="Teach it at all eight sites and keep it for watch.py.")
    args = ap.parse_args()
    main(args.features, args.keep)
