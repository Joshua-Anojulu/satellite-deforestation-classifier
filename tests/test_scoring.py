"""The arithmetic every headline number rests on: building the Global Forest Watch
reference, scoring a change mask against it, and the block bootstrap that puts an
interval around the result."""
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from deforestation.run_all_sites import bootstrap_f1
from deforestation.validate_gfw import align_and_score, build_reference, score


def _mask(rows):
    """Build a boolean grid from rows of '.' and 'X'."""
    return np.array([[ch == "X" for ch in row] for row in rows], dtype=bool)


def test_score_counts_a_hand_checked_case():
    #        detected          reference
    change = _mask(["XX.", "..X"])     # 3 detections
    ref = _mask(["X..", ".XX"])        # 3 reference cells
    # tp = (0,0) and (1,2); fp = (0,1); fn = (1,1)
    r = score(change, ref, 2016, 2024, 0.25)
    assert (r["true_positives"], r["false_positives"], r["false_negatives"]) == (2, 1, 1)
    assert r["precision"] == pytest.approx(2 / 3, abs=5e-5)
    assert r["recall"] == pytest.approx(2 / 3, abs=5e-5)
    assert r["f1"] == pytest.approx(2 / 3, abs=5e-5)
    assert r["iou"] == pytest.approx(0.5, abs=5e-5)
    assert r["model_detected_cells"] == 3
    assert r["gfw_reference_cells"] == 3


def test_detections_and_reference_cells_are_counted_each_on_its_own_side():
    r = score(_mask(["XXX", "X.."]), _mask(["X..", "..."]), 2016, 2024, 0.25)
    assert (r["model_detected_cells"], r["gfw_reference_cells"]) == (4, 1)


def test_a_reference_from_another_grid_is_refused(tmp_path):
    """A shared reference that doesn't fit would score every square against the wrong one."""
    np.savez(tmp_path / "mask.npz", change=np.zeros((3, 4), bool))
    with pytest.raises(ValueError, match="does not match the change mask"):
        align_and_score(tmp_path / "mask.npz", "", 2016, 2024, ref=np.zeros((4, 3), bool), verbose=False)


def test_score_is_perfect_when_the_masks_agree():
    m = _mask(["X.X", ".X."])
    r = score(m, m.copy(), 2016, 2024, 0.25)
    assert r["precision"] == r["recall"] == r["f1"] == r["iou"] == 1.0


def test_a_detector_that_finds_nothing_scores_zero_not_nan():
    """The three collapsed sites in the paper go through this branch."""
    change = np.zeros((4, 4), dtype=bool)
    ref = _mask(["XX..", "....", "..X.", "...."])
    r = score(change, ref, 2016, 2024, 0.25)
    assert r["precision"] == 0.0        # 0/0 must not raise or come back NaN
    assert r["recall"] == 0.0
    assert r["f1"] == 0.0
    assert r["false_negatives"] == 3


def test_detections_with_no_reference_loss_score_zero():
    change = _mask(["XX", "X."])
    ref = np.zeros((2, 2), dtype=bool)
    r = score(change, ref, 2016, 2024, 0.25)
    assert r["precision"] == 0.0 and r["recall"] == 0.0 and r["f1"] == 0.0


def test_precision_and_recall_are_not_swapped():
    """A detector that over-detects must show high recall and low precision."""
    change = np.ones((4, 4), dtype=bool)          # flags everything
    ref = _mask(["XX..", "....", "....", "...."])  # only 2 cells really lost
    r = score(change, ref, 2016, 2024, 0.25)
    assert r["recall"] == 1.0
    assert r["precision"] == pytest.approx(2 / 16, abs=5e-5)


# --- block bootstrap -------------------------------------------------------

def _overlapping_grid(n=40, seed=0):
    """A grid whose 2x2 blocks are internally correlated, which is what a 64 px
    patch stepped 32 px produces: each ground pixel lands in up to four cells."""
    rng = np.random.default_rng(seed)
    blocks_ref = rng.random((n // 2, n // 2)) < 0.3
    blocks_hit = rng.random((n // 2, n // 2)) < 0.5
    ref = np.kron(blocks_ref, np.ones((2, 2), dtype=bool))
    change = ref & np.kron(blocks_hit, np.ones((2, 2), dtype=bool))
    return change, ref


def test_the_interval_brackets_the_point_estimate():
    change, ref = _overlapping_grid()
    point = score(change, ref, 2016, 2024, 0.25)["f1"]
    lo, hi = bootstrap_f1(change, ref)
    assert lo <= point <= hi


def test_block_resampling_gives_a_wider_interval_than_iid_cells():
    """docs/study.md claims the naive i.i.d. cell bootstrap is too narrow on this
    overlapping grid. block=1 is that naive bootstrap; the default block=2 is
    the one the paper reports."""
    change, ref = _overlapping_grid()
    naive_lo, naive_hi = bootstrap_f1(change, ref, block=1)
    block_lo, block_hi = bootstrap_f1(change, ref)
    assert (block_hi - block_lo) > (naive_hi - naive_lo)


def test_the_bootstrap_is_seeded_and_repeatable():
    change, ref = _overlapping_grid()
    assert bootstrap_f1(change, ref) == bootstrap_f1(change, ref)


def test_an_empty_grid_returns_a_zero_interval():
    empty = np.zeros((0, 0), dtype=bool)
    assert bootstrap_f1(empty, empty) == (0.0, 0.0)


# --- the GFW reference itself ----------------------------------------------
#
# build_reference turns the Hansen lossyear raster into the boolean reference the
# scores above are measured against, so the rule it applies decides every number
# in the paper. It is tested here on a small GeoTIFF written to disk, because the
# real tile is streamed from Google Storage and the test has to run offline.

WEST, NORTH = -60.0, -9.0
RES = 2 ** -7              # a power of two, so the cell edges land on whole pixels
CELL = 4                   # GFC pixels per cell edge
ROW0, COL0 = 4, 2          # the scene starts inside the tile, not at its corner


def _gfc_tile(tmp_path, cells):
    """Write a lossyear GeoTIFF and the cell grid that reads it.

    `cells` is a dict {(row, col): 16-value list} giving the lossyear codes inside
    each 4x4 cell. Everything outside the cells stays 0, which is 'no loss'.
    """
    raster = np.zeros((16, 12), dtype=np.int16)
    n_rows = max(r for r, _ in cells) + 1
    n_cols = max(c for _, c in cells) + 1
    for (r, c), values in cells.items():
        block = np.array(values, dtype=np.int16).reshape(CELL, CELL)
        raster[ROW0 + CELL * r:ROW0 + CELL * (r + 1),
               COL0 + CELL * c:COL0 + CELL * (c + 1)] = block

    path = tmp_path / "lossyear.tif"
    with rasterio.open(path, "w", driver="GTiff", height=raster.shape[0],
                       width=raster.shape[1], count=1, dtype="int16",
                       crs="EPSG:4326",
                       transform=from_origin(WEST, NORTH, RES, RES)) as dst:
        dst.write(raster, 1)

    rc, bounds = [], []
    for r in range(n_rows):
        for c in range(n_cols):
            left = WEST + (COL0 + CELL * c) * RES
            right = WEST + (COL0 + CELL * (c + 1)) * RES
            top = NORTH - (ROW0 + CELL * r) * RES
            bottom = NORTH - (ROW0 + CELL * (r + 1)) * RES
            rc.append((r, c))
            bounds.append((left, bottom, right, top))

    grid = tmp_path / "grid.npz"
    np.savez_compressed(
        grid, change=np.zeros((n_rows, n_cols), dtype=bool),
        grid_shape=np.array([n_rows, n_cols], dtype=np.int32),
        geo_bounds=np.array(bounds, dtype=np.float64),
        grid_rc=np.array(rc, dtype=np.int32), crs=np.array("EPSG:4326"))
    return str(grid), str(path)


def _reference(tmp_path, cells, frac):
    grid, tile = _gfc_tile(tmp_path, cells)
    return build_reference(grid, tile, 2016, 2024, min_loss_frac=frac)


# lossyear codes are year - 2000, so (2016, 2024] is 17 to 24 inclusive.
CELLS = {
    (0, 0): [17] * 16,                      # every pixel lost inside the window
    (0, 1): [16] * 16,                      # labelled 2016, the excluded year
    (1, 0): [24] * 4 + [0] * 12,            # exactly a quarter of the cell
    (1, 1): [20] + [0] * 15,                # one pixel in sixteen
    (2, 0): [25] * 16,                      # 2025, after the window closes
    (2, 1): [0] * 16,                       # never lost
}


def test_the_reference_applies_the_loss_fraction_inclusively(tmp_path):
    """The paper reports '>= 25% of the cell', so a cell at exactly 25% counts."""
    ref = _reference(tmp_path, CELLS, 0.25)
    assert ref.tolist() == [[True, False], [True, False], [False, False]]


def test_a_cell_below_the_threshold_is_not_reference_loss(tmp_path):
    ref = _reference(tmp_path, CELLS, 0.50)
    assert ref.tolist() == [[True, False], [False, False], [False, False]]


def test_a_zero_threshold_means_any_lost_pixel_at_all(tmp_path):
    ref = _reference(tmp_path, CELLS, 0.0)
    assert ref.tolist() == [[True, False], [True, True], [False, False]]


def test_the_year_window_is_half_open_at_both_ends(tmp_path):
    """Loss labelled 2016 is already visible in the 2016 composite, so it is not
    change; loss labelled 2025 happened after the 2024 composite. Neither counts,
    whatever the threshold."""
    ref = _reference(tmp_path, CELLS, 0.0)
    assert not ref[0][1], "loss labelled year_a must be excluded"
    assert not ref[2][0], "loss labelled after year_b must be excluded"


def test_a_scene_that_sticks_out_over_the_tile_still_reads_the_right_pixels(tmp_path):
    """The bug of 12 July 2026: read() clips the window and window_transform() does not, so every
    cell would look at pixels further to the south-east."""
    grid, tile = _gfc_tile(tmp_path, {(0, 0): [0] * 16, (0, 1): [0] * 16, (1, 0): [0] * 16, (1, 1): [20] * 16})
    cells = np.load(grid)
    # the top left two by two cells of the tile, and two rows above and two columns to the left that lie outside it
    bounds, rc = [], []
    for r in range(4):
        for c in range(4):
            left, top = WEST + (c - 2) * CELL * RES, NORTH - (r - 2) * CELL * RES
            rc.append((r, c))
            bounds.append((left, top - CELL * RES, left + CELL * RES, top))
    outside = tmp_path / "outside.npz"
    np.savez_compressed(outside, change=np.zeros((4, 4), bool), grid_shape=np.array([4, 4]),
                        geo_bounds=np.array(bounds), grid_rc=np.array(rc, np.int32), crs=cells["crs"])
    raster = np.zeros((16, 12), np.int16)
    raster[0:CELL, 0:CELL] = 20                     # lost: the tile's own north-west corner
    with rasterio.open(tile, "r+") as out:
        out.write(raster, 1)
    found = build_reference(str(outside), tile, 2016, 2024, min_loss_frac=0.25)
    assert np.argwhere(found).tolist() == [[2, 2]]


def test_the_interval_holds_the_middle_95_percent(monkeypatch):
    """Against a bootstrap of its own, cell by cell, with the percentiles written out."""
    dice = np.random.default_rng(3)
    ref = dice.random((20, 20)) < 0.4
    change = np.where(dice.random((20, 20)) < 0.8, ref, ~ref)
    draws = []
    for _ in range(20000):
        pick = dice.integers(0, ref.size, ref.size)
        r, c = ref.ravel()[pick], change.ravel()[pick]
        draws.append(2 * (r & c).sum() / (r.sum() + c.sum()))
    want = np.percentile(draws, [2.5, 97.5])
    # the middle 90 percent would end 0.008 to 0.009 further in
    assert bootstrap_f1(change, ref, n=20000, block=1) == pytest.approx(tuple(want), abs=0.003)
    asked, percentile = [], np.percentile
    monkeypatch.setattr(np, "percentile", lambda values, at: asked.append(at) or percentile(values, at))
    bootstrap_f1(change, ref)
    assert asked == [2.5, 97.5]


def test_the_window_offset_is_not_lost_when_the_scene_sits_inside_the_tile(tmp_path):
    """The scene starts four rows and two columns into the tile. If the read
    window and its transform ever disagree, every cell samples the wrong pixels
    and the whole reference shifts, with no error raised."""
    shifted = {(0, 0): [17] * 16, (0, 1): [0] * 16,
               (1, 0): [0] * 16, (1, 1): [17] * 16}
    ref = _reference(tmp_path, shifted, 0.25)
    assert ref.tolist() == [[True, False], [False, True]]
