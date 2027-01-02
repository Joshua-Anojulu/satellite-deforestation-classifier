"""One trained layer on a frozen backbone, without the real weights: they are on Hugging Face and big.

It needs torch and timm, which the rest of the suite does without:

    pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
    pip install timm

Without them these tests skip themselves. On GitHub they may not.
"""
import os

import numpy as np
import pytest

if os.environ.get("CI") != "true":
    pytest.importorskip("torch")
    pytest.importorskip("timm")
import torch  # noqa: E402

import config  # noqa: E402
from deforestation.classify_patches import _adabn_adapt, classify  # noqa: E402
from src import backbones, probe  # noqa: E402

CPU = torch.device("cpu")


@pytest.fixture(autouse=True)
def nothing_seen(monkeypatch):
    monkeypatch.setattr(backbones, "SEEN", {})


@pytest.fixture(autouse=True)
def full_precision(monkeypatch):
    """Newer processors would use half of it, which is exact to three digits only."""
    monkeypatch.setattr("src.utils.half_precision", lambda device: torch.autocast(device.type, enabled=False))


@pytest.fixture(scope="module", params=["resnet50_frozen", "dinov2_small"])
def model(request):
    torch.manual_seed(0)
    return backbones.Frozen(request.param, pretrained=False).eval()


@pytest.fixture(scope="module")
def pictures():
    return torch.randn(3, 3, config.IMG_SIZE, config.IMG_SIZE, generator=torch.Generator().manual_seed(1))


def test_only_the_one_layer_can_learn(model):
    assert [name for name, weight in model.named_parameters() if weight.requires_grad] == ["head.weight", "head.bias"]
    assert sum(weight.numel() for weight in model.norm.parameters()) == 0


def test_dinov2_gives_its_summary_and_the_average_over_the_patches(pictures):
    torch.manual_seed(0)
    model = backbones.Frozen("dinov2_small", pretrained=False).eval()
    with torch.no_grad():
        tokens, features = model.body.forward_features(pictures), model.features(pictures)
    assert tokens.shape == (3, 1 + 16 * 16, 384)               # 224 px in patches of 14, and the summary in front
    torch.testing.assert_close(features[:, :384], tokens[:, 0])
    torch.testing.assert_close(features[:, 384:], tokens[:, 1:].mean(1))


def test_only_a_network_that_nothing_changes_remembers_what_it_saw(pictures, monkeypatch):
    for name, looks in (("dinov2_small", 2), ("resnet50_frozen", 4)):
        torch.manual_seed(0)
        model, asked = backbones.Frozen(name, pretrained=False).eval(), []
        straight = model.body.forward_features
        monkeypatch.setattr(model.body, "forward_features", lambda images: asked.append(1) or straight(images))
        with torch.no_grad():
            first, again, other = (model.features(p) for p in (pictures, pictures.clone(), pictures[:2]))
            twin = backbones.Frozen.features(model, pictures)
        assert len(asked) == looks, name
        torch.testing.assert_close(again, first)
        torch.testing.assert_close(twin, first)
        torch.testing.assert_close(other, first[:2], rtol=1e-3, atol=1e-3)


def test_two_networks_do_not_mix_up_what_they_remember(pictures):
    torch.manual_seed(0)
    small, base = (backbones.Frozen(name, pretrained=False).eval() for name in ("dinov2_small", "dinov2_base"))
    with torch.no_grad():
        assert [model.features(pictures).shape[1] for model in (small, base)] == [768, 1536]


def test_the_resnet_gives_what_its_own_last_layer_would_get(pictures):
    torch.manual_seed(0)
    model = backbones.Frozen("resnet50_frozen", pretrained=False).eval()
    with torch.no_grad():
        torch.testing.assert_close(model.features(pictures), model.body(pictures))
    assert model.head.in_features == 2048


def test_no_step_makes_the_layer_better():
    """With weight decay there is one best layer, and there the slope is zero. It is worked out here by hand."""
    rng = np.random.default_rng(0)
    labels = rng.integers(0, 10, 400)
    features, decay = rng.normal(size=(10, 12))[labels] + rng.normal(size=(400, 12)), 1e-2
    weight, bias = (part.double().numpy() for part in probe.fit(torch.tensor(features).float(), torch.tensor(labels), decay))
    scores = np.exp(features @ weight.T + bias)
    wrong = scores / scores.sum(1, keepdims=True) - np.eye(10)[labels]
    assert np.abs(wrong.T @ features / 400 + decay * weight).max() < 1e-4
    assert np.abs(wrong.mean(0)).max() < 1e-4
    assert np.abs(weight).max() > 0.1


def test_the_validation_images_choose_the_weight_decay():
    """Ten classes that only the first two features tell apart, and noise in 60 others: no decay at all fits the noise."""
    rng = np.random.default_rng(0)
    middles = np.array([[np.cos(a), np.sin(a)] for a in np.linspace(0, 2 * np.pi, 10, endpoint=False)]) * 4

    def some(count):
        labels = rng.integers(0, 10, count)
        features = np.hstack([middles[labels] + rng.normal(size=(count, 2)), rng.normal(size=(count, 60))])
        return torch.tensor(features, dtype=torch.float32), torch.tensor(labels)
    train, val = some(200), some(2000)
    best = probe.choose(train, val)
    losses = {decay: torch.nn.functional.cross_entropy(val[0] @ w.T + b, val[1]).item()
              for decay in probe.DECAYS for w, b in [probe.fit(*train, decay)]}
    assert best["decay"] == min(losses, key=losses.get) > min(probe.DECAYS)


def test_what_is_kept_gives_the_same_answers_when_loaded(model, pictures, tmp_path, monkeypatch):
    name = "resnet50_frozen" if model.head.in_features == 2048 else "dinov2_small"
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    with torch.no_grad():
        model.norm.running_mean.normal_()
        model.norm.running_var.uniform_(0.5, 2)
        want = model(pictures)
    torch.save({"backbone": name, "norm": model.norm.state_dict(), "head": model.head.state_dict()}, backbones.checkpoint(name))
    straight = backbones.Frozen

    def same_body(name):                                      # the frozen part comes from the internet, so it's lent here
        fresh = straight(name, pretrained=False)
        fresh.body.load_state_dict(model.body.state_dict())
        return fresh
    monkeypatch.setattr(backbones, "Frozen", same_body)
    loaded = backbones.load(name, CPU)
    assert not loaded.training
    with torch.no_grad():
        torch.testing.assert_close(loaded(pictures), want, rtol=1e-4, atol=1e-4)


def test_it_says_which_command_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(config, "BEST_CKPT", tmp_path / "none.pt")
    with pytest.raises(FileNotFoundError, match="python -m src.probe dinov2_small"):
        backbones.load("dinov2_small", CPU)
    with pytest.raises(FileNotFoundError, match="python -m src.train"):
        backbones.load("resnet50", CPU)


def to_tensor(image):
    return torch.from_numpy(np.asarray(image.resize((config.IMG_SIZE, config.IMG_SIZE)), dtype=np.float32) / 255).permute(2, 0, 1)


def test_adabn_makes_the_features_of_a_scene_normal_and_touches_nothing_else_in_a_transformer():
    torch.manual_seed(0)
    model = backbones.Frozen("dinov2_small", pretrained=False).eval()
    before = {name: value.clone() for name, value in model.state_dict().items() if not name.startswith("norm.")}
    scene = np.random.default_rng(2).integers(0, 255, size=(9, 64, 64, 3)).astype(np.uint8)
    _adabn_adapt(model, scene, to_tensor, CPU, batch_size=4)           # 4, 4 and one that is left over
    from PIL import Image
    with torch.no_grad():
        features = model.features(torch.stack([to_tensor(Image.fromarray(s)) for s in scene]))
    want = torch.stack([batch.mean(0) for batch in features[:8].split(4)]).mean(0)
    torch.testing.assert_close(model.norm.running_mean, want, rtol=1e-3, atol=1e-3)
    assert not model.training
    for name, value in before.items():
        assert torch.equal(model.state_dict()[name], value), name


def test_a_scene_is_classified_by_the_backbone_that_was_asked_for(tmp_path, monkeypatch):
    asked = []

    class Always(torch.nn.Module):
        def forward(self, squares):
            return torch.nn.functional.one_hot(torch.full((len(squares),), 3), 10).float()
    monkeypatch.setattr(backbones, "load", lambda name, device: asked.append(name) or Always())
    np.savez(tmp_path / "p.npz", patches=np.zeros((2, 64, 64, 3), np.uint8), grid_rc=[(0, 0), (0, 1)], grid_shape=(1, 2),
             geo_bounds=np.zeros((2, 4)), crs="EPSG:32720")
    import sys
    import types
    monkeypatch.setitem(sys.modules, "src.data", types.SimpleNamespace(build_transforms=lambda: (None, to_tensor)))
    classify(str(tmp_path / "p.npz"), str(tmp_path / "g.npz"), backbone="dinov2_base")
    assert asked == ["dinov2_base"]
    assert np.load(tmp_path / "g.npz")["label_grid"].tolist() == [[3, 3]]


def test_what_is_learned_comes_from_the_training_images_alone(tmp_path, monkeypatch):
    """The whole of src/probe.py, on ten brightnesses in place of ten kinds of land. Only the backbone is replaced."""
    class Brightness(torch.nn.Module):
        def __init__(self, name):
            super().__init__()
            self.norm, self.head = torch.nn.BatchNorm1d(2, affine=False), torch.nn.Linear(2, 10)

        def features(self, images):
            tone = images.mean(dim=(1, 2, 3))
            return torch.stack([tone, tone.square()], dim=1)

    class Split(torch.utils.data.Dataset):
        def __init__(self, count, seed):
            self.labels = np.random.default_rng(seed).integers(0, 10, count)
            self.transform = "random flips"

        def __len__(self):
            return len(self.labels)

        def __getitem__(self, n):
            assert self.transform != "random flips" or self.seed
            return torch.full((3, 4, 4), float(self.labels[n])), int(self.labels[n])

        seed = 0
    splits = Split(300, 1), Split(60, 2), Split(80, 3)
    splits[1].seed = splits[2].seed = 1                       # these two never had flips
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(config, "NUM_WORKERS", 0)
    monkeypatch.setattr(probe, "Frozen", Brightness)
    monkeypatch.setattr(probe, "build_datasets", lambda: splits)
    monkeypatch.setattr(probe, "build_transforms", lambda: ("random flips", None))
    result = probe.main("dinov2_small")
    seen = torch.tensor(splits[0].labels, dtype=torch.float32)
    kept = torch.load(backbones.checkpoint("dinov2_small"))
    assert kept["norm"]["running_mean"][0] == pytest.approx(seen.mean().item(), rel=1e-4)
    assert kept["norm"]["running_var"][0] == pytest.approx(seen.var().item(), rel=1e-4)
    assert result["test_accuracy"] == 1.0 and result["test_images"] == 80
    assert np.array(result["confusion_matrix"]).sum(1).tolist() == np.bincount(splits[2].labels, minlength=10).tolist()
