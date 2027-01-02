"""`python -m src.train --seed 43` is the same training with other luck: same pictures for training and for the test,
other first weights and another order. On sixty tiny pictures and a network of one layer."""
import os

import numpy as np
import pytest
from PIL import Image

if os.environ.get("CI") != "true":
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
import torch  # noqa: E402

import config  # noqa: E402
from src import data, train  # noqa: E402


@pytest.fixture()
def tiny(tmp_path, monkeypatch):
    luck = np.random.default_rng(0)
    for number, name in enumerate(config.CLASS_NAMES):
        (tmp_path / "pictures" / name).mkdir(parents=True)
        for n in range(6):
            tone = np.full((8, 8, 3), 25 * number) + luck.integers(0, 20, (8, 8, 3))
            Image.fromarray(tone.astype(np.uint8)).save(tmp_path / "pictures" / name / f"{n}.png")
    for name, value in {"DATA_DIR": tmp_path / "pictures", "OUTPUT_DIR": tmp_path / "out", "BEST_CKPT": tmp_path / "out" / "best.pt",
                        "IMG_SIZE": 8, "NUM_WORKERS": 0, "BATCH_SIZE": 8, "HEAD_EPOCHS": 5, "FINETUNE_EPOCHS": 1,
                        "HEAD_LR": 0.05}.items():
        monkeypatch.setattr(config, name, value)
    monkeypatch.setattr(train, "build_model", lambda: torch.nn.Sequential(torch.nn.Flatten(), torch.nn.Linear(192, 10)))
    return tmp_path


def learned(seed):
    config.BEST_CKPT.unlink(missing_ok=True)
    train.main(seed)
    return torch.load(config.BEST_CKPT)["model_state"]["1.weight"]


def test_the_same_seed_gives_the_same_network_and_another_one_gives_another(tiny):
    first, other, again = learned(42), learned(43), learned(42)
    assert torch.equal(first, again)
    assert not torch.allclose(first, other)


def test_the_split_stays_the_same_whatever_the_luck(tiny):
    splits = []
    for seed in (42, 43):
        train.set_seed(seed)
        splits.append([part.indices for part in data.build_datasets()])
    assert splits[0] == splits[1]
    assert [len(part) for part in splits[0]] == [48, 6, 6]
    assert sorted(sum(splits[0], [])) == list(range(60))
