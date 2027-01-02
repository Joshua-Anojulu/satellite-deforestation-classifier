"""
Train the one layer on top of a frozen backbone, and score it on EuroSAT.

The images, the split and the 224 px are those of the ResNet50 (src/data.py). A frozen
backbone gives the same features for the same picture every time, so every picture goes
through it once and the layer is fitted to the features. Nothing in that depends on luck:
there is one best layer for every strength of weight decay, and the 2,700 validation
images pick the strength. The test images are scored once, at the end.

Run from the project root:
    python -m src.probe dinov2_small
"""
import argparse
import json
import time

import numpy as np
import torch
from sklearn.metrics import confusion_matrix, f1_score
from torch.nn import functional as F
from torch.utils.data import DataLoader

import config
from src.backbones import FROZEN, Frozen, checkpoint
from src.data import build_datasets, build_transforms
from src.utils import get_device, half_precision

DECAYS = [10.0 ** power for power in range(-6, 1)]


def look(model, dataset, device):
    """Features and labels of a whole split, in its order."""
    began, features, labels = time.time(), [], []
    with torch.inference_mode(), half_precision(device):
        for images, answers in DataLoader(dataset, batch_size=config.BATCH_SIZE, num_workers=config.NUM_WORKERS):
            features.append(model.features(images.to(device)).float().cpu())
            labels.append(answers)
    print(f"  {len(dataset):6d} images in {time.time() - began:.0f} s", flush=True)
    return torch.cat(features), torch.cat(labels)


def fit(features, labels, decay, rounds=1000):
    """The best linear layer for this weight decay. The problem has one answer, so it starts from zero."""
    weight = torch.zeros(config.NUM_CLASSES, features.shape[1], requires_grad=True)
    bias = torch.zeros(config.NUM_CLASSES, requires_grad=True)
    search = torch.optim.LBFGS([weight, bias], max_iter=rounds, history_size=20, line_search_fn="strong_wolfe",
                               tolerance_grad=1e-6, tolerance_change=1e-9)

    def loss():
        search.zero_grad()
        value = F.cross_entropy(features @ weight.T + bias, labels) + decay / 2 * weight.square().sum()
        value.backward()
        return value
    search.step(loss)
    return weight.detach(), bias.detach()


def choose(train, val):
    """A layer for every strength, and the one that the validation images like best."""
    tried = []
    for decay in DECAYS:
        weight, bias = fit(*train, decay)
        scores = val[0] @ weight.T + bias
        tried.append({"decay": decay, "val_loss": F.cross_entropy(scores, val[1]).item(),
                      "val_accuracy": (scores.argmax(1) == val[1]).float().mean().item(), "layer": (weight, bias)})
        print(f"  weight decay {decay:.0e}: validation loss {tried[-1]['val_loss']:.4f}, "
              f"accuracy {tried[-1]['val_accuracy']:.4f}", flush=True)
    return min(tried, key=lambda row: row["val_loss"])


def main(name: str) -> dict:
    device = get_device()
    model = Frozen(name).to(device, memory_format=torch.channels_last).eval()
    splits = build_datasets()
    _, plain = build_transforms()
    splits[0].transform = plain              # without the random flips, or there would be no "same features every time"
    train, val, test = (look(model, split, device) for split in splits)

    model = model.cpu()
    mean, spread = train[0].mean(0), train[0].var(0)
    model.norm.running_mean.copy_(mean)
    model.norm.running_var.copy_(spread)
    with torch.no_grad():
        best = choose((model.norm(train[0]), train[1]), (model.norm(val[0]), val[1]))
        model.head.weight.copy_(best["layer"][0])
        model.head.bias.copy_(best["layer"][1])
        answers = model.head(model.norm(test[0])).argmax(1)

    path = checkpoint(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"backbone": name, "weights": FROZEN[name], "norm": model.norm.state_dict(),
                "head": model.head.state_dict(), "val_acc": best["val_accuracy"]}, path)
    counts = confusion_matrix(test[1], answers, labels=range(config.NUM_CLASSES))
    result = {"backbone": name, "weights": FROZEN[name], "features": train[0].shape[1], "weight_decay": best["decay"],
              "val_accuracy": round(best["val_accuracy"], 4), "test_images": len(test[1]),
              "test_accuracy": round(float(np.trace(counts) / counts.sum()), 4),
              "macro_f1": round(float(f1_score(test[1], answers, average="macro")), 4),
              "confusion_matrix": counts.tolist()}
    path.with_suffix(".json").write_text(json.dumps(result, indent=1) + "\n")
    print(f"{name}: test accuracy {result['test_accuracy']:.4f}, macro-F1 {result['macro_f1']:.4f} (n={len(test[1])})")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fit a linear layer to a frozen backbone.")
    ap.add_argument("backbone", choices=list(FROZEN))
    main(ap.parse_args().backbone)
