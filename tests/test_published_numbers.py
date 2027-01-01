"""The README, paper/results_summary.md, paper/paper.md and paper/paper.tex all
quote the same multi-site run. The run's own output files are too large to commit,
so the numbers live only in prose, and prose drifts. These tests pin the four
copies to each other and re-derive every aggregate from the per-site values.

They are the reason a reader can trust the summary rows without the raw JSON.
"""
import re
import unicodedata
from pathlib import Path

import pytest

from tools.results_table import METHODS, mean, read_sites, sample_sd

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
PAPER = REPO_ROOT / "paper" / "paper.md"
PAPER_TEX = REPO_ROOT / "paper" / "paper.tex"
RESULTS_MD = REPO_ROOT / "paper" / "results_summary.md"

def _flat(path) -> str:
    """A document as one long line. The markdown is hard-wrapped, so a phrase can
    sit across a line break and a test for the claim should not care."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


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


def _plain(name: str) -> str:
    """First word, accents and punctuation dropped. The documents spell the sites
    differently ('Riau' for 'Riau, Sumatra', 'Rondonia' for 'Rondonia'), so rows
    are matched on this much and on their order."""
    stripped = "".join(c for c in unicodedata.normalize("NFKD", name)
                       if not unicodedata.combining(c))
    first = stripped.split()[0] if stripped.split() else stripped
    return "".join(c for c in first if c.isalnum()).lower()


_NUMBER_WITH_CI = re.compile(
    r"(-?\d+\.\d+)\s*(?:\[\s*(-?\d+\.\d+)\s*[-\u2013]\s*(-?\d+\.\d+)\s*\])?")


def _paper_table_rows():
    """Table 1 of paper/paper.md: eight site rows, each F1 with its interval."""
    rows = []
    for line in PAPER.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("*").strip() for c in line.strip("|").split("|")]
        if len(cells) != 5 or cells[0].lower() in ("site", "") or set(cells[0]) <= set("- "):
            continue
        parsed = [_NUMBER_WITH_CI.fullmatch(c) for c in cells[2:]]
        if not all(parsed):
            continue
        rows.append((cells[0], [(float(m.group(1)),
                                 None if m.group(2) is None
                                 else (float(m.group(2)), float(m.group(3))))
                                for m in parsed]))
    return rows


def _latex_table_rows():
    """The same table again in paper/paper.tex, where it carries no intervals."""
    rows = []
    for line in PAPER_TEX.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "&" not in line or not line.endswith(r"\\"):
            continue
        cells = [re.sub(r"\\textbf\{([^}]*)\}", r"\1", c).strip()
                 for c in line[:-2].split("&")]
        if len(cells) != 5:
            continue
        values = []
        for cell in cells[2:]:
            m = re.fullmatch(r"(-?\d+\.\d+)", cell)
            if m is None:
                break
            values.append(float(m.group(1)))
        if len(values) == 3:
            rows.append((cells[0], values))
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
    text = _flat(RESULTS_MD) + _flat(README)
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
    for text in (_flat(README), _flat(PAPER)):
        assert "3 of 8" in text or "three of the eight" in text


def test_the_per_site_wins_tally_matches_the_table():
    wins = {m: 0 for m in METHODS}
    for site in SITES:
        wins[max(METHODS, key=lambda m: site.f1[m])] += 1
    assert wins == {"cnn": 2, "adabn": 1, "ndvi": 5}
    assert "NDVI 5, CNN 2, CNN+AdaBN 1" in _flat(RESULTS_MD)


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


def test_the_papers_own_table_matches_the_results_file():
    """paper/paper.md keeps a second copy of the eight rows, with the intervals.
    Both halves have to agree with results_summary.md or the paper and the
    repository tell a reader different things."""
    rows = _paper_table_rows()
    assert len(rows) == len(SITES), "expected one row per site in paper Table 1"
    for site, (name, cells) in zip(SITES, rows):
        assert _plain(name) == _plain(site.name), \
            f"paper Table 1 row {name!r} is not {site.name!r}"
        for method, (f1, ci) in zip(METHODS, cells):
            assert f1 == pytest.approx(site.f1[method], abs=1e-9), \
                f"{name}/{method} differs between paper.md and results_summary.md"
            assert ci == site.ci[method], \
                f"{name}/{method} interval differs between paper.md and results_summary.md"


def test_the_papers_mean_row_is_the_mean_of_its_own_table():
    """Its cells read 'mean +/- sd', so they are parsed apart from the site rows."""
    line = next(ln for ln in PAPER.read_text(encoding="utf-8").splitlines()
                if "mean" in ln.lower() and ln.strip().startswith("|"))
    quoted = re.findall(r"(\d+\.\d+)\s*\u00b1\s*(\d+\.\d+)", line)
    assert len(quoted) == len(METHODS), f"could not read the mean row: {line!r}"
    for method, (m, sd) in zip(METHODS, quoted):
        values = [s.f1[method] for s in SITES]
        assert float(m) == pytest.approx(mean(values), abs=5e-4)
        # The sds come from the run's four-decimal values, so the CNN one reads
        # 0.168 where the published three-decimal table recomputes to 0.167.
        assert abs(float(sd) - sample_sd(values)) <= 0.0015


def test_the_latex_table_matches_the_results_file():
    """And a third copy in paper/paper.tex, which is what would be submitted."""
    rows = _latex_table_rows()
    site_rows = [r for r in rows if "mean" not in r[0].lower()]
    assert len(site_rows) == len(SITES)
    for site, (name, values) in zip(SITES, site_rows):
        assert _plain(name) == _plain(site.name), \
            f"paper.tex row {name!r} is not {site.name!r}"
        for method, value in zip(METHODS, values):
            assert value == pytest.approx(site.f1[method], abs=1e-9), \
                f"{name}/{method} differs between paper.tex and results_summary.md"


WILCOXON_PAIRS = (("adabn", "cnn"), ("adabn", "ndvi"), ("cnn", "ndvi"))


def _wilcoxon(a, b):
    stats = pytest.importorskip("scipy.stats")
    return stats.wilcoxon([s.f1[a] for s in SITES], [s.f1[b] for s in SITES])


@pytest.mark.parametrize("pair,quoted", list(zip(WILCOXON_PAIRS,
                                                 ("0.31", "0.20", "0.055"))))
def test_the_wilcoxon_p_values_follow_from_the_per_site_values(pair, quoted):
    """The across-site comparison the paper reports. p=0.055 carries the claim
    that the plain CNN trails NDVI, so it has to be the arithmetic of the table
    and not a number somebody remembers."""
    _, p = _wilcoxon(*pair)
    places = len(quoted.split(".")[1])
    assert f"{p:.{places}f}" == quoted, \
        f"{pair[0]} vs {pair[1]} recomputes to p={p:.4f}, documents quote {quoted}"
    assert f"p={quoted}" in _flat(RESULTS_MD)


def test_no_document_quotes_a_p_value_the_table_does_not_give():
    """The check above would still pass if a second, wrong p-value were sitting
    somewhere else in the prose. This one reads every p-value in every document
    and insists the table produces it."""
    allowed = set()
    for a, b in WILCOXON_PAIRS:
        _, p = _wilcoxon(a, b)
        allowed |= {f"{p:.2f}", f"{p:.3f}"}

    quoted = set()
    for path in (README, PAPER, PAPER_TEX, RESULTS_MD):
        quoted |= set(re.findall(r"p=(\d\.\d+)", _flat(path)))
    assert quoted, "the documents quote no p-value at all"
    assert quoted <= allowed, \
        f"quoted but not reproducible from the table: {sorted(quoted - allowed)}"


def test_the_cnn_versus_ndvi_statistic_is_the_published_w_of_4():
    stats = pytest.importorskip("scipy.stats")
    w, _ = stats.wilcoxon([s.f1["cnn"] for s in SITES], [s.f1["ndvi"] for s in SITES])
    assert w == 4
    assert "W=4" in _flat(RESULTS_MD)
    assert "p=0.055" in _flat(README)


def test_the_site_registry_holds_the_eight_evaluated_sites_and_the_one_excluded():
    """'eight frontiers' is a claim about deforestation/sites.py, not only about
    the table. Nine sites are registered; Kalimantan is flagged out on data-quality
    grounds and the documents say so rather than dropping it quietly."""
    from deforestation.sites import SITES

    evaluated = [k for k, v in SITES.items() if not v.get("exclude")]
    excluded = [k for k, v in SITES.items() if v.get("exclude")]
    assert len(evaluated) == len(SITES) - 1 == 8
    assert excluded == ["kalimantan"]
    for path in (README, PAPER, RESULTS_MD):
        assert "Kalimantan" in _flat(path), \
            f"{path.name} does not mention the site that was left out"


def test_every_evaluated_site_pins_a_hansen_tile():
    """The reference is only as good as the tile it reads, so each site names one."""
    from deforestation.sites import SITES

    for key, site in SITES.items():
        assert site["gfc_tile"], f"{key} has no GFC tile"
        assert set(site["bbox"]) == {"west", "south", "east", "north"}
        assert site["bbox"]["west"] < site["bbox"]["east"]
        assert site["bbox"]["south"] < site["bbox"]["north"]


def _readme_flat():
    return " ".join((REPO_ROOT / "README.md").read_text(encoding="utf-8").replace("**", "").split())


def test_the_readmes_last_row_and_sentences_follow_from_the_table():
    readme = _readme_flat()
    means = {m: mean([s.f1[m] for s in SITES]) for m in METHODS}
    row = next(line for line in (REPO_ROOT / "README.md").read_text(encoding="utf-8").splitlines()
               if line.startswith("| **mean"))
    quoted = [float(x) for x in re.findall(r"(\d\.\d+) ±", row)]
    assert quoted == [round(means[m], 3) for m in METHODS]
    cnn, adabn, ndvi = (means[m] for m in METHODS)
    assert f"F1 {cnn:.2f} on average" in readme and f"scores {ndvi:.2f} on the same squares" in readme
    assert f"the means are {cnn:.2f} for the plain ResNet50, {adabn:.2f} with AdaBN and {ndvi:.2f} for NDVI" in readme
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight"]
    wins = sum(s.f1[METHODS[2]] == max(s.f1.values()) for s in SITES)
    assert f"NDVI takes the highest mean and wins {words[wins]} sites" in readme
    collapsed = sum(s.f1[METHODS[0]] < 0.01 for s in SITES)
    assert f"At {words[collapsed]} of the eight sites the classifier finds nothing usable" in readme


def _from_the_record(pattern):
    """Numbers out of results_summary.md, as they stand there."""
    found = re.search(pattern, _flat(RESULTS_MD).replace("**", ""))
    assert found, f"results_summary.md no longer says {pattern!r}"
    return found.groups()


def test_the_readmes_spreads_are_the_recorded_ones():
    row = next(line for line in README.read_text(encoding="utf-8").splitlines() if line.startswith("| **mean"))
    recorded = [_from_the_record(rf"\| {re.escape(name)} \| \d\.\d+ \+/- (\d\.\d+) \|")[0]
                for name in ("CNN", "CNN+AdaBN", "NDVI (Otsu)")]
    assert re.findall(r"± (\d\.\d+)", row) == recorded


def test_the_readmes_sentences_about_single_sites_follow_from_the_record():
    readme = _readme_flat()
    site = {s.name: s.f1 for s in SITES}
    assert f"Tshopo goes from F1 {site['Tshopo']['cnn']:.3f} to {site['Tshopo']['adabn']:.3f}" in readme
    assert max(site, key=lambda name: site[name]["cnn"]) == "Mato Grosso"
    assert f"scores its best at Mato Grosso ({site['Mato Grosso']['cnn']:.3f})" in readme
    found, lost = _from_the_record(r"(\d+) detections against (\d+) reference loss cells; both correct")
    assert f"finding {found} of {lost} loss cells at Santa Cruz" in readme
    assert round(2 * int(found) / (int(found) + int(lost)), 3) == site["Santa Cruz"]["ndvi"]
    found, lost = _from_the_record(r"Mai-Ndombe \(([\d,]+) detections vs (\d+) reference cells")
    assert f"over-detects at Mai-Ndombe ({found} detections against {lost} reference squares)" in readme


def test_the_readmes_sentences_about_the_ablation_follow_from_the_record():
    readme = _readme_flat()
    moment, = _from_the_record(r"per-channel moment match \| [\d.]+ \| ([\d.]+%) \|")
    adabn, = _from_the_record(r"AdaBN \(recompute BatchNorm stats\) \| [\d.]+ \| ([\d.]+%) \|")
    assert f"recovering {adabn} of the accuracy lost to a radiometric shift against {moment} for moment matching" in readme
    assert f"recovered {adabn} of the accuracy lost to a nonlinear radiometric shift, against {moment} for moment matching" in readme
    water, = _from_the_record(r"classified ~(\d+%) SeaLake")
    assert f'the "{water} of a rainforest scene read as water" measurement' in readme


def test_the_reference_colours_are_the_ones_the_readme_gives():
    from deforestation.patchify import EUROSAT_MEAN
    assert f"({', '.join(str(round(float(v))) for v in EUROSAT_MEAN)})" in _readme_flat()
