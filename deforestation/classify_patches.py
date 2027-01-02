"""
Classify every patch from patchify.py with the EuroSAT-trained model and build
a land-cover grid. The model is the ResNet50 of the study unless another backbone is
named (src/backbones.py).

Output .npz contains:
  label_grid : (n_rows, n_cols) int  predicted class index per cell (-1 = empty)
  conf_grid  : (n_rows, n_cols) float softmax confidence of the predicted class
  grid_shape, geo_bounds, grid_rc, crs : passed through for mapping/validation
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root on path
import config

# torch and the src.* modules that import it are pulled in inside the functions
# below. run_all_sites imports this module, and `--rescore` only re-reads existing
# masks, so that path (and the test suite) should not need a torch install.


def _adabn_adapt(model, patches, eval_transform, device, batch_size):
    """AdaBN: recompute BatchNorm running stats on the TARGET scene's patches.

    Puts every BatchNorm layer into cumulative-average mode (momentum=None) and
    does label-free forward passes over the scene so the normalization statistics
    match the target domain instead of EuroSAT. This is the Part-5 ablation winner
    (recovered ~99% of a controlled domain-shift gap) applied to the real pipeline.
    Each scene/date is adapted independently, so both change-detection dates are
    normalized to their own radiometry.
    """
    import torch

    from src.utils import half_precision

    for m in model.modules():
        if isinstance(m, (torch.nn.BatchNorm1d, torch.nn.BatchNorm2d)):
            m.reset_running_stats()
            m.momentum = None            # cumulative moving average -> exact stats
    model.train()
    mixed = patches[np.random.default_rng(0).permutation(len(patches))]
    with torch.no_grad():
        for start in range(0, len(mixed), batch_size):
            chunk = mixed[start:start + batch_size]
            if len(chunk) == 1 and start:      # one square alone has no spread
                continue
            tensors = torch.stack([eval_transform(Image.fromarray(p)) for p in chunk]).to(device)
            with half_precision(device):
                model(tensors)
    model.eval()


def classify(patches_npz: str, out_npz: str, batch_size: int = 128, adabn: bool = False,
             backbone: str = "resnet50") -> None:
    import torch

    from src.backbones import load
    from src.data import build_transforms
    from src.utils import get_device, half_precision

    device = get_device()
    model = load(backbone, device)

    _, eval_transform = build_transforms()  # same preprocessing as training/eval

    data = np.load(patches_npz, allow_pickle=True)
    patches = data["patches"]            # (N,64,64,3) uint8
    n_rows, n_cols = data["grid_shape"]

    if adabn:
        _adabn_adapt(model, patches, eval_transform, device, batch_size)
        print(f"  [AdaBN] recomputed BatchNorm stats on {len(patches)} target patches")

    preds = np.empty(len(patches), dtype=np.int64)
    confs = np.empty(len(patches), dtype=np.float32)

    with torch.no_grad():
        for start in range(0, len(patches), batch_size):
            chunk = patches[start:start + batch_size]
            tensors = torch.stack([eval_transform(Image.fromarray(p)) for p in chunk]).to(device)
            with half_precision(device):
                logits = model(tensors)
            probs = torch.softmax(logits.float(), dim=1)
            conf, pred = probs.max(dim=1)
            preds[start:start + len(chunk)] = pred.cpu().numpy()
            confs[start:start + len(chunk)] = conf.cpu().numpy()

    label_grid = -np.ones((n_rows, n_cols), dtype=np.int64)
    conf_grid = np.zeros((n_rows, n_cols), dtype=np.float32)
    for (r, c), p, cf in zip(data["grid_rc"], preds, confs):
        label_grid[r, c] = p
        conf_grid[r, c] = cf

    np.savez_compressed(
        out_npz,
        label_grid=label_grid, conf_grid=conf_grid,
        grid_shape=data["grid_shape"], geo_bounds=data["geo_bounds"],
        grid_rc=data["grid_rc"], crs=data["crs"],
    )
    counts = {config.CLASS_NAMES[i]: int((preds == i).sum()) for i in range(config.NUM_CLASSES)}
    print(f"Classified {len(patches)} patches -> {out_npz}")
    for name, n in counts.items():
        print(f"  {name:22s}: {n}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Classify Sentinel-2 patches into a land-cover grid.")
    ap.add_argument("patches_npz", help="Output of patchify.py")
    ap.add_argument("out", help="Output land-cover .npz")
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--adabn", action="store_true",
                    help="Adapt BatchNorm stats to the target scene (domain adaptation).")
    ap.add_argument("--backbone", default="resnet50", help="resnet50, or one of src/backbones.py.")
    args = ap.parse_args()
    classify(args.patches_npz, args.out, args.batch_size, adabn=args.adabn, backbone=args.backbone)
