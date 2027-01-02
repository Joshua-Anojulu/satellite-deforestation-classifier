"""AdaBN and the classifying itself, on a small network and made-up squares.

It needs torch, which the rest of the suite does without:

    pip install torch --index-url https://download.pytorch.org/whl/cpu

Without torch these tests skip themselves. On GitHub they may not. The step they cover was broken
for a day by a moved import, and everything stayed green because nothing ran it.
"""
import os
import sys
import types

import numpy as np
import pytest

if os.environ.get("CI") != "true":
    pytest.importorskip("torch")
import torch  # noqa: E402
from torch import nn  # noqa: E402

import config  # noqa: E402
from deforestation import classify_patches  # noqa: E402
from deforestation.classify_patches import _adabn_adapt  # noqa: E402


@pytest.fixture(autouse=True)
def full_precision(monkeypatch):
    """Newer processors would use half of it, which is exact to three digits only."""
    monkeypatch.setattr("src.utils.half_precision", lambda device: torch.autocast(device.type, enabled=False))


def to_tensor(image):
    return torch.from_numpy(np.asarray(image, dtype=np.float32) / 255).permute(2, 0, 1)


@pytest.fixture
def network():
    torch.manual_seed(0)
    layers = nn.Conv2d(3, 4, 3), nn.BatchNorm2d(4), nn.ReLU(), nn.Flatten(), nn.Linear(4 * 62 * 62, 10)
    return nn.Sequential(*layers).eval()        # as classify() hands it over


def squares(count, brightness):
    noise = np.random.default_rng(1).normal(brightness, 25, size=(count, 64, 64, 3))
    return noise.clip(0, 255).astype(np.uint8)


def test_the_statistics_become_those_of_the_scene(network):
    scene = squares(12, 170)
    _adabn_adapt(network, scene, to_tensor, torch.device("cpu"), batch_size=4)
    with torch.no_grad():
        seen = network[0](torch.stack([to_tensor(s) for s in scene]))
    # an average over the batches, each of them counting the same
    want_mean = torch.stack([b.mean(dim=(0, 2, 3)) for b in seen.split(4)]).mean(0)
    want_var = torch.stack([b.var(dim=(0, 2, 3)) for b in seen.split(4)]).mean(0)
    torch.testing.assert_close(network[1].running_mean, want_mean, rtol=1e-4, atol=1e-5)
    torch.testing.assert_close(network[1].running_var, want_var, rtol=1e-4, atol=1e-5)


def test_it_learns_no_weight_and_leaves_the_network_ready_to_classify(network):
    before = {name: value.clone() for name, value in network.named_parameters()}
    _adabn_adapt(network, squares(6, 90), to_tensor, torch.device("cpu"), batch_size=4)
    for name, value in network.named_parameters():
        assert torch.equal(value, before[name]), name
    assert not network.training


def test_a_second_scene_leaves_nothing_of_the_first(network):
    _adabn_adapt(network, squares(6, 200), to_tensor, torch.device("cpu"), batch_size=3)
    _adabn_adapt(network, squares(6, 60), to_tensor, torch.device("cpu"), batch_size=3)
    after_both = network[1].running_mean.clone()
    _adabn_adapt(network, squares(6, 60), to_tensor, torch.device("cpu"), batch_size=3)
    torch.testing.assert_close(network[1].running_mean, after_both)


def test_every_square_gets_its_class_and_how_sure_that_is(tmp_path, monkeypatch):
    """The brightness of a square decides its class here, so the right answer is known for each of them."""
    class ByBrightness(nn.Module):
        def forward(self, squares):
            tens = (squares.mean(dim=(1, 2, 3)) * 255 / 10).round().long()
            return nn.functional.one_hot(tens, 10).float() * 3

    # the real ones need torchvision, which nothing else here does
    monkeypatch.setitem(sys.modules, "src.model", types.SimpleNamespace(build_model=ByBrightness))
    monkeypatch.setitem(sys.modules, "src.data", types.SimpleNamespace(build_transforms=lambda: (None, to_tensor)))
    monkeypatch.setattr(config, "BEST_CKPT", tmp_path / "model.pt")
    torch.save({"model_state": {}}, config.BEST_CKPT)
    classes = np.array([[1, 5, 9], [0, 1, 7]])
    places = [(r, c) for r in range(2) for c in range(3)]
    np.savez(tmp_path / "patches.npz", grid_rc=places, grid_shape=classes.shape, geo_bounds=np.zeros((6, 4)), crs="EPSG:32720",
             patches=np.stack([np.full((64, 64, 3), 10 * classes[place], np.uint8) for place in places]))
    classify_patches.classify(str(tmp_path / "patches.npz"), str(tmp_path / "grid.npz"), batch_size=4)
    got = np.load(tmp_path / "grid.npz")
    assert got["label_grid"].tolist() == classes.tolist()
    assert got["conf_grid"] == pytest.approx(np.exp(3) / (np.exp(3) + 9))
