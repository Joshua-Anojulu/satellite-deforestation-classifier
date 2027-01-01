"""The NDVI baseline and the composite report, on small four-band scenes written to disk."""
import numpy as np
import rasterio
from rasterio.transform import from_origin

import config
from deforestation import diagnose_composites
from deforestation.ndvi_baseline import baseline


def scene(path, ndvi_of_each_square):
    """One row of 64 px squares. Red is 1,000 everywhere, green and blue are something else, and NIR follows
    from the NDVI. A pair of values makes a square of two halves."""
    halves = [v if isinstance(v, tuple) else (v, v) for v in ndvi_of_each_square]
    red = np.full((64, 64 * len(halves)), 1000.0)
    nir = np.concatenate([np.full((64, 32), 1000 * (1 + v) / (1 - v)) for pair in halves for v in pair], axis=1)
    bands = np.stack([red, 3 * red, 2 * red, nir]).round().astype(np.uint16)
    with rasterio.open(path, "w", driver="GTiff", height=64, width=red.shape[1], count=4, dtype="uint16",
                       crs="EPSG:32720", transform=from_origin(0, 640, 10, 10)) as out:
        out.write(bands)
    return path


def test_only_a_clear_drop_from_forest_is_loss(tmp_path):
    #            cleared  kept  thinned  regrown  never forest
    a = scene(tmp_path / "a.tif", [0.80, 0.80, 0.80, 0.30, 0.45])
    b = scene(tmp_path / "b.tif", [0.30, 0.80, 0.65, 0.80, 0.10])
    baseline(a, b, tmp_path / "mask.npz", forest_thr=0.6)
    found = np.load(tmp_path / "mask.npz")["change"]
    # squares overlap by half, so every second cell is one whole square
    assert found[0, ::2].tolist() == [True, False, False, False, False]


def test_the_drop_has_to_reach_a_fifth(tmp_path):
    a = scene(tmp_path / "a.tif", [0.80, 0.80])
    b = scene(tmp_path / "b.tif", [0.61, 0.59])
    baseline(a, b, tmp_path / "mask.npz", forest_thr=0.6)
    assert np.load(tmp_path / "mask.npz")["change"][0, ::2].tolist() == [False, True]


def test_a_limit_that_is_met_exactly_counts(tmp_path):
    a, b = scene(tmp_path / "a.tif", [0.75]), scene(tmp_path / "b.tif", [0.50])
    baseline(a, b, tmp_path / "mask.npz", forest_thr=0.75, drop_thr=0.25)
    assert np.load(tmp_path / "mask.npz")["change"].tolist() == [[True]]


def test_a_square_counts_by_its_mean(tmp_path):
    a = scene(tmp_path / "a.tif", [(0.90, 0.10), (0.90, 0.50)])
    baseline(a, a, tmp_path / "mask.npz", forest_thr=0.6)
    assert np.load(tmp_path / "mask.npz")["was_forest"][0, ::2].tolist() == [False, True]


def forest_with_the_scenes_own_threshold(tmp_path, squares, later=None):
    a = scene(tmp_path / "a.tif", squares)
    b = scene(tmp_path / "b.tif", later or squares)
    baseline(a, b, tmp_path / "mask.npz")
    return np.load(tmp_path / "mask.npz")["was_forest"][0, ::2].tolist()


def test_each_scene_gets_a_threshold_of_its_own(tmp_path):
    """Dry forest at 0.55 is still forest when everything around it is bare, and 0.58 is not when the
    forest next to it has 0.68. No single threshold does both. The first of the two scenes decides."""
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.55, 0.55, 0.10, 0.10]) == [True, True, False, False]
    bare = [0.10] * 4
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.68, 0.68, 0.58, 0.58], bare) == [True, True, False, False]


def test_that_threshold_stays_between_035_and_070(tmp_path):
    """Otsu splits any scene in two. Without limits it would call the greener half of a bare plain
    forest, and the less green half of an unbroken forest bare."""
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.34, 0.34, 0.05, 0.05]) == [False] * 4
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.36, 0.36, 0.05, 0.05]) == [True, True, False, False]
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.95, 0.95, 0.71, 0.71]) == [True] * 4
    assert forest_with_the_scenes_own_threshold(tmp_path, [0.95, 0.95, 0.69, 0.69]) == [True, True, False, False]
    paper = (config.PROJECT_ROOT / "paper" / "paper.md").read_text(encoding="utf-8")
    assert "clamped to [0.35, 0.70]" in paper


def test_the_report_finds_the_composites_on_every_system(tmp_path, monkeypatch, capsys):
    assert diagnose_composites.DIR == config.DEFO_DIR / "sites"   # a Path, and the folder the scenes are in
    monkeypatch.setattr(diagnose_composites, "DIR", tmp_path)
    scene(tmp_path / "rondonia_2016.tif", [0.80, 0.80])
    diagnose_composites.main()
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("rondonia_2016"))
    assert "MISSING" not in line
    assert "0.800" in line, line
