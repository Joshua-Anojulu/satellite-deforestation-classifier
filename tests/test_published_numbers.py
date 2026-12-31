"""The README, paper/results_summary.md and paper/paper.md all quote the same
multi-site run. The run's own output files are too large to commit, so the
numbers live only in prose, and prose drifts. These tests pin the three copies
to each other and re-derive every aggregate from the per-site values.

They are the reason a reader can trust the summary rows without the raw JSON.
"""
import re
from pathlib import Path

import pytest

from tools.results_table import METHODS, mean, read_sites, sample_sd

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
PAPER = REPO_ROOT / "paper" / "paper.md"
RESULTS_MD = REPO_ROOT / "paper" / "results_summary.md"

SITES = read_sites()

# Site names as the README spells them (accented) against the results table.
README_NAME = {
    "Rondonia": "Rond\u00f4nia",
    "Sao Felix do Xingu": "S\u00e3o F\u00e9lix do Xingu",
}


def _readme_table_rows():
    """The 'Results at a glance' per-site table in the README."""
    rows = {}
    for line in README.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("*").strip() for c in line.strip("|").split("|")]
        if len(cells) != 5:
            continue
        values = []
        for cell in cells[2:]:
            m = re.fullmatch(r"\*{0,2}(-?\d+\.\d+)\*{0,2}", cell.strip())
            if m is None:
                break
            values.append(float(m.group(1)))
        if len(values) == 3:
            rows[cells[0]] = dict(zip(METHODS, values))
    return rows


def test_the_results_table_has_the_eight_sites_the_text_claims():
    assert len(SITES) == 8
    assert len({s.name for s in SITES}) == 8


def test_the_readme_table_matches_the_results_file():
    rows = _readme_table_rows()
    assert rows, "no per-site table found in README.md"
    for site in SITES:
        name = README_NAME.get(site.name, site.name)
        assert name in rows, f"{name} missing from the README table"
        for method in METHODS:
            assert rows[name][method] == pytest.approx(site.f1[method], abs=1e-9), \
                f"{name}/{method} differs between README.md and results_summary.md"


@pytest.mark.parametrize("method", METHODS)
def test_the_quoted_mean_and_sd_follow_from_the_per_site_values(method):
    """The 'mean +/- sd' row has to be the arithmetic of the rows above it,
    with the sample (n-1) sd that run_all_sites uses."""
    values = [s.f1[method] for s in SITES]
    m, sd = mean(values), sample_sd(values)
    text = RESULTS_MD.read_text(encoding="utf-8") + README.read_text(encoding="utf-8")
    assert f"{m:.3f}" in text, f"{method} mean {m:.3f} is quoted nowhere"
    # sd is quoted to 3 dp; allow the last digit to differ, since the published
    # per-site values are themselves rounded to 3 dp before this sum.
    assert any(f"{sd + delta:.3f}" in text for delta in (-0.001, 0.0, 0.001)), \
        f"{method} sd {sd:.3f} is quoted nowhere"


def test_the_collapse_count_matches_the_table():
    """'fails catastrophically at 3 of 8 sites' has to be countable."""
    collapsed = [s.name for s in SITES if s.f1["cnn"] <= 0.001]
    assert len(collapsed) == 3
    assert set(collapsed) == {"Tshopo", "Mai-Ndombe", "Gran Chaco"}
    for text in (README.read_text(encoding="utf-8"), PAPER.read_text(encoding="utf-8")):
        assert "3 of 8" in text or "three of the eight" in text


def test_the_per_site_wins_tally_matches_the_table():
    wins = {m: 0 for m in METHODS}
    for site in SITES:
        wins[max(METHODS, key=lambda m: site.f1[m])] += 1
    assert wins == {"cnn": 2, "adabn": 1, "ndvi": 5}
    assert "NDVI 5, CNN 2, CNN+AdaBN 1" in RESULTS_MD.read_text(encoding="utf-8")


def test_ndvi_beats_the_unadapted_cnn_on_average():
    """The README leads with this comparison, so it should break loudly if a
    future run reverses it."""
    assert mean(s.f1["ndvi"] for s in SITES) > mean(s.f1["cnn"] for s in SITES)


def test_adabn_is_the_steadiest_detector():
    """The other claim the README leads with: lowest spread, not highest mean."""
    sds = {m: sample_sd([s.f1[m] for s in SITES]) for m in METHODS}
    assert min(sds, key=sds.get) == "adabn"
    assert max((mean(s.f1[m] for s in SITES) for m in METHODS)) == \
        pytest.approx(mean(s.f1["ndvi"] for s in SITES))


def test_every_confidence_interval_brackets_its_point_estimate():
    for site in SITES:
        for method in METHODS:
            lo, hi = site.ci[method]
            assert lo <= round(site.f1[method], 2) <= hi, \
                f"{site.name}/{method}: {site.f1[method]} outside [{lo}, {hi}]"


def test_the_tshopo_intervals_do_not_overlap():
    """The paper's strongest single claim: AdaBN's interval clears the plain
    CNN's at Tshopo. If the numbers are ever re-run, this should be rechecked."""
    tshopo = next(s for s in SITES if s.name == "Tshopo")
    assert tshopo.ci["cnn"][1] < tshopo.ci["adabn"][0]


def test_the_papers_abstract_quotes_the_tables_numbers():
    abstract = PAPER.read_text(encoding="utf-8").split("## 1. Introduction")[0]
    tshopo = next(s for s in SITES if s.name == "Tshopo")
    assert f"{tshopo.f1['adabn']:.3f}" in abstract
    assert f"{mean(s.f1['ndvi'] for s in SITES):.3f}" in abstract
    assert f"{mean(s.f1['adabn'] for s in SITES):.3f}" in abstract
