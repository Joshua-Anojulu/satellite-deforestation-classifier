"""What each detector decides: the Forest -> non-Forest rule, the confidence
gate, the EuroSAT radiometric match, and the NDVI baseline's Otsu threshold."""
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

import config
from deforestation import change_detection, ndvi_baseline, patchify

FOREST = config.CLASS_NAMES.index("Forest")
PASTURE = config.CLASS_NAMES.index("Pasture")
RIVER = config.CLASS_NAMES.index("River")       # not a deforestation target
SEALAKE = config.CLASS_NAMES.index("SeaLake")   # not a deforestation target


def _grid(tmp_path, name, labels, confs=None):
    """Write a land-cover grid .npz of the shape classify_patches produces."""
    labels = np.asarray(labels, dtype=np.int64)
    confs = np.ones_like(labels, dtype=np.float32) if confs is None else \
        np.asarray(confs, dtype=np.float32)
    n_rows, n_cols = labels.shape
    rc = [(r, c) for r in range(n_rows) for c in range(n_cols)]
    bounds = [(c * 640.0, -r * 640.0, (c + 1) * 640.0, (-r + 1) * 640.0) for r, c in rc]
    path = tmp_path / f"{name}.npz"
    np.savez_compressed(
        path, label_grid=labels, conf_grid=confs,
        grid_shape=np.array([n_rows, n_cols], dtype=np.int32),
        geo_bounds=np.array(bounds, dtype=np.float64),
        grid_rc=np.array(rc, dtype=np.int32), crs=np.array("EPSG:32720"))
    return str(path)


def _run_detect(tmp_path, a_labels, b_labels, min_conf=0.0, a_conf=None, b_conf=None):
    a = _grid(tmp_path, "a", a_labels, a_conf)
    b = _grid(tmp_path, "b", b_labels, b_conf)
    change_detection.detect(a, b, str(tmp_path / "out"), min_conf=min_conf)
    return np.load(tmp_path / "out_mask.npz", allow_pickle=True)["change"]


def test_forest_to_pasture_is_the_only_cell_flagged(tmp_path):
    a = [[FOREST, FOREST], [PASTURE, FOREST]]
    b = [[PASTURE, FOREST], [PASTURE, FOREST]]
    change = _run_detect(tmp_path, a, b)
    assert change.tolist() == [[True, False], [False, False]]


def test_forest_turning_into_water_or_river_is_not_deforestation(tmp_path):
    """SeaLake and River are deliberately outside DEFORESTATION_TARGETS: the
    classifier reads forest as water under domain shift, so counting that as
    clearing would manufacture detections."""
    a = [[FOREST, FOREST]]
    b = [[SEALAKE, RIVER]]
    assert not _run_detect(tmp_path, a, b).any()


def test_a_cell_that_was_never_forest_is_never_flagged(tmp_path):
    a = [[PASTURE, RIVER]]
    b = [[PASTURE, PASTURE]]
    assert not _run_detect(tmp_path, a, b).any()


def test_the_confidence_gate_drops_low_confidence_cells(tmp_path):
    a = [[FOREST, FOREST, FOREST]]
    b = [[PASTURE, PASTURE, PASTURE]]
    # cell 0 confident both dates; cell 1 unsure in A; cell 2 unsure in B
    a_conf = [[0.9, 0.5, 0.9]]
    b_conf = [[0.9, 0.9, 0.5]]
    ungated = _run_detect(tmp_path, a, b, 0.0, a_conf, b_conf)
    gated = _run_detect(tmp_path, a, b, 0.7, a_conf, b_conf)
    assert ungated.sum() == 3
    assert gated.tolist() == [[True, False, False]]
    exactly = _run_detect(tmp_path, a, b, 0.5, a_conf, b_conf)
    assert exactly.tolist() == [[True, True, True]]   # a cell on the limit stays


def test_mismatched_grids_are_refused(tmp_path):
    a = _grid(tmp_path, "a", [[FOREST, FOREST]])
    b = _grid(tmp_path, "b", [[FOREST], [FOREST]])
    with pytest.raises(ValueError, match="Grid shapes differ"):
        change_detection.detect(a, b, str(tmp_path / "out"))


# --- EuroSAT radiometric match --------------------------------------------

def test_moment_matching_lands_on_the_eurosat_statistics():
    """The whole deforestation pipeline depends on this: an L2A scene rendered
    naively is read as water, and matching each channel's mean/std to EuroSAT's
    is what fixes it. The residual is the clip to [0, 255], which bites hardest
    on red (mean 86.4, sd 49.7, so a few per cent of the mass falls below 0)."""
    rng = np.random.default_rng(0)
    scene = (rng.normal(40, 6, size=(3, 200, 200))).astype(np.float32) + 20
    out = patchify._moment_match(scene).astype(np.float32)
    for c in range(3):
        assert out[c].mean() == pytest.approx(patchify.EUROSAT_MEAN[c], abs=1.0)
        assert out[c].std() == pytest.approx(patchify.EUROSAT_STD[c], abs=2.0)


def test_compositing_gaps_do_not_drag_the_match_toward_black():
    """Gaps are all-zero in every band. Folding them into the source mean drags
    the whole scene in proportion to how gappy it is, so they are excluded."""
    rng = np.random.default_rng(1)
    scene = rng.normal(40, 6, size=(3, 100, 100)).astype(np.float32) + 20
    scene[:, :40, :] = 0.0                      # 40% of the scene is a gap
    matched = patchify._moment_match(scene)[:, 40:, :].astype(np.float32)

    # What the same scene would give if the zeros went into the statistics.
    naive = np.empty_like(scene)
    for c in range(3):
        band = scene[c]
        naive[c] = ((band - band.mean()) / (band.std() + 1e-6)
                    * patchify.EUROSAT_STD[c] + patchify.EUROSAT_MEAN[c])
    naive = np.clip(naive, 0, 255)[:, 40:, :]

    for c in range(3):
        assert matched[c].mean() == pytest.approx(patchify.EUROSAT_MEAN[c], abs=1.0)
        # The naive version lands tens of levels away, which is the bug guarded here.
        assert abs(naive[c].mean() - patchify.EUROSAT_MEAN[c]) > 20


def test_a_zero_in_one_band_is_no_gap():
    """Only a pixel that is zero in every band was never filled. Dark water can be zero in red alone."""
    scene = np.random.default_rng(2).normal(60, 6, size=(3, 100, 100)).astype(np.float32)
    scene[0, :50] = 0.0
    matched = patchify._moment_match(scene).astype(np.float32)
    assert matched[1].mean() == pytest.approx(patchify.EUROSAT_MEAN[1], abs=1.0)
    assert matched[0].mean() == pytest.approx(patchify.EUROSAT_MEAN[0], abs=1.0)


def test_the_bands_of_a_scene_are_read_as_red_green_blue(tmp_path, monkeypatch):
    with rasterio.open(tmp_path / "scene.tif", "w", driver="GTiff", height=64, width=64, count=4, dtype="uint16",
                       crs="EPSG:32720", transform=from_origin(0, 640, 10, 10)) as out:
        out.write(np.stack([np.full((64, 64), 100 * band, np.uint16) for band in (1, 2, 3, 4)]))
    read = []
    monkeypatch.setattr(patchify, "_moment_match", lambda scene: read.append(scene) or scene.astype(np.uint8))
    patchify.patchify(str(tmp_path / "scene.tif"), str(tmp_path / "patches.npz"))
    assert [int(band.mean()) for band in read[0]] == [100, 200, 300]


def test_every_square_is_cut_from_its_own_place_on_the_map(tmp_path, monkeypatch):
    rows, cols = np.mgrid[0:128, 0:192]
    with rasterio.open(tmp_path / "scene.tif", "w", driver="GTiff", height=128, width=192, count=3, dtype="uint16",
                       crs="EPSG:32720", transform=from_origin(5000, 9000, 10, 10)) as out:
        out.write(np.stack([rows, cols, rows]).astype(np.uint16))
    monkeypatch.setattr(patchify, "_moment_match", lambda scene: scene.astype(np.uint8))
    patchify.patchify(str(tmp_path / "scene.tif"), str(tmp_path / "patches.npz"), stride=32)
    got = np.load(tmp_path / "patches.npz")
    assert got["grid_shape"].tolist() == [3, 5] and len(got["patches"]) == 15
    for (r, c), square, place in zip(got["grid_rc"], got["patches"], got["geo_bounds"]):
        assert square[0, 0, :2].tolist() == [32 * r, 32 * c]
        left, top = 5000 + 320 * c, 9000 - 320 * r
        assert place.tolist() == [left, top - 640, left + 640, top]


def test_an_all_nodata_scene_raises_rather_than_producing_patches():
    with pytest.raises(ValueError, match="nodata"):
        patchify._moment_match(np.zeros((3, 10, 10), dtype=np.float32))


# --- NDVI baseline ---------------------------------------------------------

def test_otsu_finds_the_valley_between_forest_and_cleared_land():
    rng = np.random.default_rng(2)
    cleared = rng.normal(0.25, 0.03, 4000)
    forest = rng.normal(0.80, 0.03, 4000)
    thr = ndvi_baseline._otsu(np.concatenate([cleared, forest]))
    assert 0.35 < thr < 0.70


def test_otsu_ignores_nan_and_falls_back_when_there_is_nothing_to_split():
    assert ndvi_baseline._otsu(np.array([np.nan, np.nan])) == 0.6
    mixed = np.concatenate([np.full(100, np.nan), np.full(100, 0.8)])
    assert np.isfinite(ndvi_baseline._otsu(mixed))


def test_otsu_is_adaptive_to_a_drier_biome():
    """A fixed 0.6 cutoff is what the paper replaced: dry forest sits below it,
    so every cell would read as already cleared."""
    rng = np.random.default_rng(3)
    dry_cleared = rng.normal(0.15, 0.02, 4000)
    dry_forest = rng.normal(0.45, 0.02, 4000)
    thr = ndvi_baseline._otsu(np.concatenate([dry_cleared, dry_forest]))
    assert thr < 0.45, "threshold must sit below the dry-forest NDVI, not above it"
