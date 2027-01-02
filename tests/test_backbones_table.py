"""The tables of docs/backbones.md: the arithmetic behind them, and that the page says what the counts say."""
import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from sklearn.metrics import f1_score, matthews_corrcoef

from deforestation import download_open, patchify, run_all_sites
from tools import backbones_table as tables


def flags(all_, lost, flagged, right):
    """One square a place: first the lost ones that were flagged, then the other lost ones, then the false alarms."""
    truth = np.array([1] * lost + [0] * (all_ - lost))
    said = np.array([1] * right + [0] * (lost - right) + [1] * (flagged - right) + [0] * (all_ - lost - flagged + right))
    return truth, said


@pytest.mark.parametrize("all_, lost, flagged, right", [
    (7310, 2432, 77, 39), (100, 30, 40, 20), (50, 10, 10, 10), (60, 20, 25, 0), (40, 15, 40, 15), (40, 15, 0, 0)])
def test_both_measures_agree_with_scikit_learn(all_, lost, flagged, right):
    truth, said = flags(all_, lost, flagged, right)
    assert tables.f1(flagged, right, lost) == pytest.approx(f1_score(truth, said, zero_division=0))
    assert tables.correlation(flagged, right, lost, all_) == pytest.approx(matthews_corrcoef(truth, said))


def test_flagging_everything_earns_f1_but_no_correlation():
    assert tables.f1(100, 40, 40) == pytest.approx(4 / 7)
    assert tables.correlation(100, 40, 40, 100) == 0


def test_as_many_squares_as_the_classifier_gets(tmp_path, monkeypatch):
    box = {"west": -60.0, "south": -10.0, "east": -59.97, "north": -9.975}
    monkeypatch.setitem(tables.SITES, "here", {"bbox": box})
    epsg, left, top, width, height = download_open.grid(box)
    with rasterio.open(tmp_path / "a.tif", "w", driver="GTiff", width=width, height=height, count=3, dtype="float32",
                       crs=f"EPSG:{epsg}", transform=from_origin(left, top, 10, 10)) as out:
        out.write(np.random.default_rng(0).uniform(100, 900, (3, height, width)).astype("float32"))
    patchify.patchify(str(tmp_path / "a.tif"), str(tmp_path / "a.npz"), stride=run_all_sites.STRIDE)
    assert tables.squares("here") == len(np.load(tmp_path / "a.npz")["patches"]) > 20


def written(folder, model, kind, site, **counts):
    """A result file as run_all_sites.py leaves it, with (flagged, right) for each of the three ways."""
    place = folder / model / kind
    place.mkdir(parents=True, exist_ok=True)
    row = {way: {"0.25": {"model_detected_cells": flagged, "true_positives": right, "gfw_reference_cells": 40},
                 "0.50": {"model_detected_cells": flagged, "true_positives": 1, "gfw_reference_cells": 7}}
           for way, (flagged, right) in counts.items()}
    (place / f"{site}.json").write_text(json.dumps({"biome": "", **row}))


def test_the_results_of_a_run_become_counts(tmp_path):
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "study", "rondonia", cnn=(11, 6), adabn=(21, 7), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "clear", "rondonia", cnn=(12, 3), adabn=(22, 2), ndvi=(31, 1))
    (tmp_path / "resnet50-42" / "eurosat.json").write_text('{"test_accuracy": 0.98256, "report": {}}')
    got = tables.collect(tmp_path)
    assert got["lost"] == {"rondonia": 40}
    assert got["eurosat"] == {"resnet50-42": {"test_accuracy": 0.9826, "test_images": 2700}}
    assert got["flagged"]["study"] == {
        "dinov2_small, as it comes": {"rondonia": [10, 5]}, "dinov2_small, with AdaBN": {"rondonia": [20, 8]},
        "ndvi": {"rondonia": [30, 9]},
        "resnet50-42, as it comes": {"rondonia": [11, 6]}, "resnet50-42, with AdaBN": {"rondonia": [21, 7]}}
    assert got["flagged"]["clear"]["ndvi"] == {"rondonia": [31, 1]}


def test_a_layer_that_was_taught_has_one_result_and_the_same_record(tmp_path):
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "taught-dinov2_small", "study", "rondonia", taught=(50, 30))
    got = tables.collect(tmp_path)
    assert got["lost"] == {"rondonia": 40}
    assert got["flagged"]["study"]["dinov2_small, taught the question"] == {"rondonia": [50, 30]}
    assert got["flagged"]["study"]["dinov2_small, as it comes"] == {"rondonia": [10, 5]}
    other = json.loads((tmp_path / "taught-dinov2_small" / "study" / "rondonia.json").read_text())
    other["taught"]["0.25"]["gfw_reference_cells"] = 41
    (tmp_path / "taught-dinov2_small" / "study" / "rondonia.json").write_text(json.dumps(other))
    with pytest.raises(AssertionError, match="another record"):
        tables.collect(tmp_path)


def test_ndvi_has_to_be_the_same_whoever_else_was_scored(tmp_path):
    """NDVI uses no classifier. Two results for one set of pictures would mean that the pictures weren't the same."""
    written(tmp_path, "dinov2_small", "study", "rondonia", cnn=(10, 5), adabn=(20, 8), ndvi=(30, 9))
    written(tmp_path, "resnet50-42", "study", "rondonia", cnn=(11, 6), adabn=(21, 7), ndvi=(30, 10))
    with pytest.raises(AssertionError, match="ndvi at rondonia came out in two ways"):
        tables.collect(tmp_path)
