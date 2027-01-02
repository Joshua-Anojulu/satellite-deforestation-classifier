"""The settings the published numbers were made with, against what docs/study.md and the paper say.

The rules take most of these as arguments, so their own tests can't tell whether the study ran them
with the right ones. With other settings the numbers on the page would belong to another study.
"""
import json
import math
import re
import sys
import types
from pathlib import Path

import numpy as np
import pytest

import config
from deforestation import change_detection, download_sites, patchify, run_all_sites
from deforestation.sites import SITES, gfc_url

ROOT = Path(__file__).resolve().parents[1]


def words(name):
    return " ".join((ROOT / name).read_text(encoding="utf-8").replace("**", "").split())


def test_a_square_is_lost_at_a_quarter_and_the_paper_reports_a_half_too():
    quarter = re.search(r"counting a square as lost when at least (\d+)% of its", words("docs/study.md"))
    assert run_all_sites.HEADLINE == int(quarter[1]) / 100 == 0.25
    both = re.search(r"GFW loss-frac thresholds of >=(\d+)% and >=(\d+)%", words("paper/results_summary.md"))
    assert run_all_sites.FRACS == [int(n) / 100 for n in both.groups()] == [0.25, 0.50]


def test_the_classes_that_count_as_clearing_are_the_five_the_page_and_the_paper_name():
    page = re.search(r"one of ([\w, ]+) in 2024\.", words("docs/study.md"))[1]
    paper = re.search(r"one of \{([\w, ]+)\} in 2024", words("paper/paper.md"))[1]
    for text in (page, paper):
        assert set(re.split(r", | or ", text)) == config.DEFORESTATION_TARGETS
    assert len(config.DEFORESTATION_TARGETS) == 5


def test_the_intervals_resample_blocks_of_two_by_two():
    assert "the bootstrap draws blocks of 2x2 squares" in words("docs/study.md")
    assert run_all_sites.BLOCK == 2
    assert (patchify.PATCH, run_all_sites.STRIDE) == (64, 32)
    assert "(64 px patches on a 32 px stride)" in words("docs/study.md")


def test_a_thousand_resamples_with_the_seed_the_paper_gives():
    said = re.search(r"\(([\d,]+) resamples of 2x2 cell blocks, seed (\d+)\)", words("paper/results_summary.md"))
    assert (run_all_sites.N_BOOT, run_all_sites.BOOT_SEED) == (int(said[1].replace(",", "")), int(said[2])) == (1000, 42)


def test_every_site_is_read_from_the_tile_that_covers_it():
    """Hansen's tiles are ten degrees wide and named after their north-west corner."""
    for key, site in SITES.items():
        box = site["bbox"]
        north, west = math.ceil(box["north"] / 10) * 10, math.floor(box["west"] / 10) * 10
        name = f"{abs(north):02d}{'N' if north >= 0 else 'S'}_{abs(west):03d}{'E' if west >= 0 else 'W'}"
        assert box["south"] >= north - 10 and box["east"] <= west + 10, key
        assert gfc_url(key).endswith(f"/GFC-2024-v1.12/Hansen_GFC-2024-v1.12_lossyear_{name}.tif"), key
    assert "Hansen GFC-2024-v1.12 `lossyear` raster" in words("paper/paper.md")


@pytest.mark.parametrize("backbone, place", [("resnet50", "."), ("dinov2_small", "dinov2_small")])
def test_one_site_goes_through_the_study_step_by_step(tmp_path, monkeypatch, backbone, place):
    """Every step with its files and its settings. Only the steps themselves are replaced.
    Another backbone goes through the very same steps, in a folder of its own."""
    steps, places = [], set()

    def note(name, answer=None):
        def step(*files, **settings):
            steps.append((name, *(Path(f).name if isinstance(f, str) else f for f in files), settings))
            places.update(Path(f).parent for f in files if isinstance(f, str) and "GFC" not in f and "_20" not in f)
            return answer(settings) if answer else None
        return step

    nothing = np.zeros((2, 2), bool)
    monkeypatch.setattr(run_all_sites, "SITES_DIR", tmp_path)
    monkeypatch.setattr(run_all_sites, "WORK", tmp_path)
    for year in (2016, 2024):
        (tmp_path / f"rondonia_{year}.tif").touch()
    monkeypatch.setattr(run_all_sites.patchify, "patchify", note("patchify"))
    monkeypatch.setattr(run_all_sites.classify_patches, "classify", note("classify"))
    monkeypatch.setattr(run_all_sites.change_detection, "detect", note("detect"))
    monkeypatch.setattr(run_all_sites.ndvi_baseline, "baseline", note("ndvi"))
    monkeypatch.setattr(run_all_sites, "build_reference", note("reference", lambda how: f"reference at {how['min_loss_frac']}"))
    monkeypatch.setattr(run_all_sites, "align_and_score", note("score", lambda how: ({"f1": 0.0}, nothing, nothing)))
    (tmp_path / place).mkdir(exist_ok=True)
    result = run_all_sites.run_site("rondonia", backbone=backbone)

    tile, model = Path(gfc_url("rondonia")).name, {"backbone": backbone}
    want = [
        ("patchify", "rondonia_2016.tif", "rondonia_pA.npz", {"stride": 32}),
        ("patchify", "rondonia_2024.tif", "rondonia_pB.npz", {"stride": 32}),
        ("classify", "rondonia_pA.npz", "rondonia_gA.npz", model),
        ("classify", "rondonia_pB.npz", "rondonia_gB.npz", model),
        ("detect", "rondonia_gA.npz", "rondonia_gB.npz", "rondonia_cnn", {}),
        ("classify", "rondonia_pA.npz", "rondonia_gA_bn.npz", {"adabn": True, **model}),
        ("classify", "rondonia_pB.npz", "rondonia_gB_bn.npz", {"adabn": True, **model}),
        ("detect", "rondonia_gA_bn.npz", "rondonia_gB_bn.npz", "rondonia_adabn", {}),
        ("ndvi", "rondonia_2016.tif", "rondonia_2024.tif", "rondonia_ndvi_mask.npz", {}),
        ("reference", "rondonia_cnn_mask.npz", tile, 2016, 2024, {"min_loss_frac": 0.25}),
        ("reference", "rondonia_cnn_mask.npz", tile, 2016, 2024, {"min_loss_frac": 0.5}),
    ]
    for detector in ("cnn", "adabn", "ndvi"):
        want += [("score", f"rondonia_{detector}_mask.npz", tile, 2016, 2024,
                  {"min_loss_frac": share, "return_masks": True, "ref": f"reference at {share}", "verbose": False})
                 for share in (0.25, 0.5)]
    assert steps == want
    assert places == {tmp_path / place}
    assert json.loads((tmp_path / place / "rondonia_result.json").read_text()) == json.loads(json.dumps(result))


def test_the_interval_of_a_site_is_the_one_over_blocks(monkeypatch):
    """Over single squares it would come out narrower than the page says."""
    rng = np.random.default_rng(3)
    lost = np.kron(rng.random((20, 20)) < 0.3, np.ones((2, 2), bool))
    found = lost & np.kron(rng.random((20, 20)) < 0.5, np.ones((2, 2), bool))
    monkeypatch.setattr(run_all_sites, "align_and_score", lambda *a, **k: ({"f1": 0.0}, found, lost))
    got = run_all_sites._score("mask.npz", "rondonia", {0.25: None, 0.5: None})
    assert got["0.25"]["f1_ci95"] == run_all_sites.bootstrap_f1(found, lost, block=2)
    assert got["0.25"]["f1_ci95"] != run_all_sites.bootstrap_f1(found, lost, block=1)
    assert "f1_ci95" not in got["0.50"]


def test_the_spread_over_the_sites_is_that_of_a_sample():
    assert run_all_sites._sd([0.1, 0.3]) == pytest.approx(0.2 / math.sqrt(2))     # 0.1 if these two were all there is


def test_the_scenes_are_asked_for_in_red_green_blue_and_near_infrared(tmp_path, monkeypatch):
    """patchify takes the first three bands as red, green and blue, and the greenness index takes the first and the fourth."""
    asked = []

    class Cube:
        def reduce_dimension(self, **how):
            asked.append(how)
            return self

        def download(self, path):
            Path(path).write_bytes(b"scene")

    def load_collection(name, **how):
        asked.append((name, how["bands"], how["temporal_extent"]))
        return Cube()

    connection = types.SimpleNamespace(load_collection=load_collection)
    monkeypatch.setitem(sys.modules, "openeo", types.SimpleNamespace(
        connect=lambda url: types.SimpleNamespace(authenticate_oidc=lambda: connection)))
    monkeypatch.setattr(download_sites, "OUT_DIR", str(tmp_path))
    download_sites.download("rondonia")
    bands, median = ["B04", "B03", "B02", "B08"], {"dimension": "t", "reducer": "median"}
    assert asked == [("SENTINEL2_L2A", bands, ["2016-06-01", "2016-09-30"]), median,
                     ("SENTINEL2_L2A", bands, ["2024-06-01", "2024-09-30"]), median]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["rondonia_2016.tif", "rondonia_2024.tif"]
    assert "the 2016 composite is a June to September median" in words("docs/study.md")


def test_only_forest_counts_as_forest_in_2016():
    assert [config.CLASS_NAMES[i] for i in change_detection.FOREST_IDX] == ["Forest"]


def test_the_scenes_are_matched_to_the_spread_that_was_measured_on_eurosat():
    """Measured once over 600 of its images. No document quotes it, so it is written down here."""
    assert [round(float(v), 1) for v in patchify.EUROSAT_STD] == [49.7, 34.0, 29.2]
