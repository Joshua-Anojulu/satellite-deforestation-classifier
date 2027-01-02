"""The EuroSAT numbers, re-derived from the committed confusion matrices.

The training run's own metrics files were never archived, but its two confusion
matrices were committed as figures, and a count matrix carries everything the
classifier section claims. paper/results_summary.md transcribes both figures into
count tables; this suite adds them up and checks the result against docs/study.md,
paper/paper.md and paper/paper.tex.

So these are the classifier claims a reader can verify without downloading
anything. The per-site deforestation numbers are not in that position, and
tests/test_published_numbers.py says what can be done about those instead.
"""
import re
from pathlib import Path

import pytest

from tools.results_table import read_confusion

REPO_ROOT = Path(__file__).resolve().parents[1]


def _flat(text: str) -> str:
    """One long line. The documents are hard-wrapped, so a phrase like 'one image'
    can sit across a line break; a test for the claim should not care."""
    return re.sub(r"\s+", " ", text)


DOCS = {name: _flat((REPO_ROOT / name).read_text(encoding="utf-8"))
        for name in ("docs/study.md", "paper/paper.md", "paper/paper.tex",
                     "paper/results_summary.md")}

RGB = read_confusion("rgb")
MS = read_confusion("ms")


def test_both_matrices_hold_the_whole_test_split():
    """2,700 images is 10% of EuroSAT's 27,000, which is the split the paper describes."""
    assert RGB.total == 2700
    assert MS.total == 2700


def test_the_two_runs_scored_the_same_images():
    """Row sums are the true-class counts. The seeded 80/10/10 split means the
    13-band run saw the same test set, so these must match class by class."""
    assert [RGB.support(c) for c in RGB.classes] == [MS.support(c) for c in MS.classes]


def test_the_rgb_accuracy_is_the_published_98_26_percent():
    assert RGB.correct == 2653
    assert round(RGB.accuracy * 100, 2) == 98.26
    for name in ("docs/study.md", "paper/paper.md", "paper/results_summary.md"):
        assert "98.26" in DOCS[name], f"{name} does not quote the accuracy it should"


def test_the_13_band_accuracy_is_the_published_98_22_percent():
    assert MS.correct == 2652
    assert round(MS.accuracy * 100, 2) == 98.22
    assert "98.22" in DOCS["paper/paper.md"]


def test_the_page_of_the_study_gives_the_same_numbers():
    """The sentences of docs/study.md, not only the paper's."""
    page = DOCS["docs/study.md"].replace("**", "")
    worst = min(RGB.classes, key=RGB.f1)
    for text in (f"{RGB.accuracy:.1%} on EuroSAT", f"{RGB.correct:,} of {RGB.total:,} for the RGB model",
                 f"{MS.correct:,} for the 13-band one", f"{RGB.accuracy:.2%} test accuracy on {RGB.total:,} held-out images",
                 f"macro-F1 {RGB.macro_f1():.3f}", f"The weakest class is {worst} at F1 {RGB.f1(worst):.3f}",
                 f"scores {MS.accuracy:.2%}"):
        assert text in page, f"docs/study.md does not say: {text}"


def test_the_two_models_differ_by_one_image():
    """This is the whole multispectral null result: ten extra bands, one image."""
    assert RGB.correct - MS.correct == 1
    assert "one image" in DOCS["docs/study.md"]


def test_the_macro_f1_is_the_published_0_982():
    assert round(RGB.macro_f1(), 3) == 0.982
    assert round(MS.macro_f1(), 3) == 0.981


def test_forest_recall_is_the_published_0_997():
    """The downstream pipeline only ever asks whether a cell reads Forest, so this
    is the one per-class number the deforestation study leans on."""
    assert round(RGB.recall("Forest"), 3) == 0.997


def test_permanentcrop_is_the_weakest_class_and_sits_below_0_97():
    """The claim 'every per-class F1 clears 0.97' was published and is false: the
    matrix gives PermanentCrop 0.969. Every document now names it."""
    by_f1 = sorted(RGB.classes, key=RGB.f1)
    assert by_f1[0] == "PermanentCrop"
    assert round(RGB.f1("PermanentCrop"), 3) == 0.969
    assert RGB.f1("PermanentCrop") < 0.97

    for name in ("docs/study.md", "paper/paper.md", "paper/paper.tex",
                 "paper/results_summary.md"):
        assert "PermanentCrop" in DOCS[name] and "0.969" in DOCS[name], \
            f"{name} still hides the weakest class"
        assert "per-class F1 clears 0.97" not in DOCS[name]
        assert "Per-class F1 all >= 0.97" not in DOCS[name]


def test_the_other_nine_classes_do_clear_0_97():
    others = [c for c in RGB.classes if c != "PermanentCrop"]
    assert min(RGB.f1(c) for c in others) >= 0.97


@pytest.mark.parametrize("name", list(DOCS))
def test_no_document_claims_a_per_class_floor_the_matrix_does_not_support(name):
    """A floor of 0.97 would have to hold for all ten classes. Guard the wording
    so the old claim cannot come back by copy and paste."""
    floor = min(RGB.f1(c) for c in RGB.classes)
    assert floor < 0.97
    text = DOCS[name].lower()
    for wording in ("all per-class f1 >= 0.97", "all per-class f1 \u2265 0.97",
                    "every per-class f1 clears 0.97", "per-class f1 all >= 0.97"):
        assert wording not in text


def test_the_biggest_mistake_is_seven_rivers_read_as_highways():
    """The alt text for the figure in docs/study.md says this, so it has to be true."""
    count, true, predicted = RGB.off_diagonal()[0]
    assert (count, true, predicted) == (7, "River", "Highway")
    assert "7 rivers read as highways" in DOCS["docs/study.md"]


def test_the_transcribed_matrix_is_what_the_summary_says_it_is():
    """The tables were read off the committed figures, so the page has to say so
    and has to point at the figures a reader can check them against."""
    summary = DOCS["paper/results_summary.md"]
    assert "paper/figures/confusion_matrix.png" in summary
    assert "paper/figures/confusion_matrix_ms.png" in summary
    for figure in ("paper/figures/confusion_matrix.png",
                   "paper/figures/confusion_matrix_ms.png"):
        assert (REPO_ROOT / figure).exists(), f"{figure} is quoted but missing"
