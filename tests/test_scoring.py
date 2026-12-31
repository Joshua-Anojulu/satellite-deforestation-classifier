"""The arithmetic every headline number rests on: scoring a change mask against
Global Forest Watch, and the block bootstrap that puts an interval around it."""
import numpy as np
import pytest

from deforestation.run_all_sites import bootstrap_f1
from deforestation.validate_gfw import score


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
    """The README claims the naive i.i.d. cell bootstrap is too narrow on this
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
