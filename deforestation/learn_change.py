"""
One linear layer that learns the question itself: was forest lost in this square?

run_all_sites.py asks a classifier of European land what it sees in 2016 and in 2024, and compares
the two answers. Here the layer on top gets the features of both pictures at once and learns from
the record of Global Forest Watch at seven sites. Then it is scored at the eighth, which it has never
seen. Every site is the unseen one once. docs/backbones.md has the plan and what came out.

The features come from a frozen backbone (src/backbones.py), or from no network at all:

    colours      the mean and the spread of the four bands in the square, in each picture
    greenness    the mean and the spread of its NDVI, in each picture

Run:  python -m deforestation.learn_change dinov2_small
"""
import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as script OR as -m
from deforestation import patchify
from deforestation.run_all_sites import HEADLINE, SITES_DIR, STRIDE, folder
from deforestation.sites import SITES, gfc_url
from deforestation.validate_gfw import build_reference, score

PLAIN = ("colours", "greenness")
DECAYS = [10.0 ** power for power in range(-4, 1)]
OVER = ("the picture", "the sites")            # what the features are standardised over. The first is the idea of AdaBN
LIMITS = np.linspace(0.01, 0.99, 99)           # from which probability on a square counts as lost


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
    """Both pictures of a site: the features of every square, whether it was lost, and where it lies on the grid."""
    sides = []
    for year in (2016, 2024):
        tif, squares = SITES_DIR / f"{key}_{year}.tif", work / f"{key}_{year}.npz"
        patchify.patchify(str(tif), str(squares), stride=STRIDE)
        sides.append(measure(tif, name) if name in PLAIN else look(name, np.load(squares)["patches"]))
    lost = build_reference(str(squares), gfc_url(key), 2016, 2024, min_loss_frac=HEADLINE)
    place = np.load(squares)["grid_rc"]
    return {"sides": sides, "lost": lost[place[:, 0], place[:, 1]], "place": place}


# ---- the one layer ----

def standard(features, like):
    return (features - like.mean(0)) / (like.std(0) + 1e-6)


def prepare(sites, over, learn_from):
    """Every site's squares as rows, the features of 2016 next to those of 2024."""
    if over == "the picture":
        return {key: np.hstack([standard(side, side) for side in site["sides"]]) for key, site in sites.items()}
    like = [np.concatenate([sites[key]["sides"][n] for key in learn_from]) for n in (0, 1)]
    return {key: np.hstack([standard(side, like[n]) for n, side in enumerate(site["sides"])]) for key, site in sites.items()}


def teach(sites, learn_from, over, decays):
    """A layer for every weight decay, taught at these sites. Returns what each says at any site: the probability of a loss."""
    import torch

    from src.probe import fit

    rows = prepare(sites, over, learn_from)
    apart = {key: (sites[key]["place"] % (patchify.PATCH // STRIDE) == 0).all(1) for key in learn_from}     # no overlap
    features = torch.tensor(np.concatenate([rows[key][apart[key]] for key in learn_from])).float()
    lost = torch.tensor(np.concatenate([sites[key]["lost"][apart[key]] for key in learn_from])).long()
    layers = [fit(features, lost, decay, kinds=2) for decay in decays]

    def says(key):
        seen = torch.tensor(rows[key]).float()
        return [torch.softmax(seen @ weight.T + bias, 1)[:, 1].numpy() for weight, bias in layers]
    return says


def f1_at(said, lost, limits):
    flagged = said[:, None] >= limits
    return 2 * (flagged & lost[:, None]).sum(0) / np.maximum(flagged.sum(0) + lost.sum(), 1)


def learn(sites, decays=DECAYS, limits=LIMITS):
    """Every site judged by a layer that was taught, and set up, at the others. Returns {site: (flags, how it was set up)}."""
    sites = {key: {**site, "sides": [side.astype(np.float32) for side in site["sides"]]} for key, site in sites.items()}
    worth = {}                       # (the site left aside, another one): F1 there for every way to set the layer up
    for pair in combinations(sites, 2):
        others = [key for key in sites if key not in pair]
        ways = [teach(sites, others, over, decays) for over in OVER]
        for aside, tried in (pair, pair[::-1]):        # the layer knows neither, so what it says at one can serve the other
            worth[aside, tried] = np.stack([[f1_at(said, sites[tried]["lost"], limits) for said in way(tried)] for way in ways])
        print(f"  without {pair[0]} and {pair[1]}: taught at {len(others)} sites", flush=True)
    out = {}
    for aside in sites:
        others = [key for key in sites if key != aside]
        mean = np.mean([worth[aside, tried] for tried in others], axis=0)
        over, decay, limit = np.unravel_index(mean.argmax(), mean.shape)
        said = teach(sites, others, OVER[over], [decays[decay]])(aside)[0]
        out[aside] = said >= limits[limit], {"standardised_over": OVER[over], "weight_decay": decays[decay],
                                             "limit": round(float(limits[limit]), 2), "f1_at_the_others": round(float(mean.max()), 4)}
    return out


def main(name):
    work = folder(f"change_{name}")
    work.mkdir(parents=True, exist_ok=True)
    sites = {}
    for key in SITES:
        if not SITES[key].get("exclude"):
            sites[key] = gather(name, key, work)
            print(f"{key}: {len(sites[key]['lost'])} squares, {int(sites[key]['lost'].sum())} of them lost", flush=True)
    for key, (flags, how) in learn(sites).items():
        result = score(flags, sites[key]["lost"], 2016, 2024, HEADLINE)
        (work / f"{key}_result.json").write_text(json.dumps({"biome": SITES[key]["biome"], "taught": {f"{HEADLINE:.2f}": result | how}}, indent=1) + "\n")
        print(f"{key:20s} F1 {result['f1']:.3f}  precision {result['precision']:.2f}  recall {result['recall']:.2f}  {how}", flush=True)


if __name__ == "__main__":
    from src.backbones import FROZEN
    ap = argparse.ArgumentParser(description="Teach one linear layer to see forest loss, and score it where it has never been.")
    ap.add_argument("features", choices=[*FROZEN, *PLAIN])
    main(ap.parse_args().features)
