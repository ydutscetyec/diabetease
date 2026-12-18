"""The cohort distribution shown on the research page.

The manuscript's Table 1 has an age row reading 30% where 6 of 200 is 3%, and
an empty TOTAL row. Both are the kind of error that survives proofreading and
dies to arithmetic, so these tests do the arithmetic.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

from app.services import cohort_profile
from app.services.triage import THRESHOLDS

ROOT = Path(__file__).resolve().parents[2]
JS = (ROOT / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")


@pytest.fixture
def prof():
    cohort_profile.profile.cache_clear()
    p = cohort_profile.profile()
    assert p is not None, "the cohort file should be present in the repository"
    return p


def test_the_count_is_the_file(prof):
    with cohort_profile.COHORT.open(encoding="utf-8", newline="") as fh:
        assert prof["n"] == len(list(csv.DictReader(fh)))


def test_every_group_accounts_for_every_record(prof):
    """A category that silently drops rows is how a table ends up not summing."""
    for g in prof["groups"]:
        assert sum(r["count"] for r in g["rows"]) == prof["n"], g["name"]


def test_every_group_sums_to_one_hundred_percent(prof):
    for g in prof["groups"]:
        assert round(sum(r["percent"] for r in g["rows"]), 1) == 100.0, g["name"]


def test_each_percentage_matches_its_own_count(prof):
    """The manuscript's 6 records at 30% is exactly this check failing."""
    for g in prof["groups"]:
        for r in g["rows"]:
            assert r["percent"] == round(r["count"] * 100 / prof["n"], 1), (g["name"], r)


def test_age_is_a_range_not_invented_bands(prof):
    age = prof["age_years"]
    assert set(age) == {"minimum", "median", "maximum"}
    assert age["minimum"] <= age["median"] <= age["maximum"]


@pytest.mark.parametrize("group,low,diagnostic", [
    ("Fasting blood glucose (mg/dL)",
     THRESHOLDS["fasting_glucose_intermediate_low_mgdl"],
     THRESHOLDS["fasting_glucose_diagnostic_mgdl"]),
    ("HbA1c (%)",
     THRESHOLDS["hba1c_intermediate_low_pct"],
     THRESHOLDS["hba1c_diagnostic_pct"]),
])
def test_band_labels_carry_the_threshold_values(prof, group, low, diagnostic):
    """If a label says 100 while the comparison uses 110, the table lies and
    every total still adds up. The labels are built from the constants."""
    labels = " ".join(r["label"] for g in prof["groups"] if g["name"] == group
                      for r in g["rows"])
    assert f"{low:g}" in labels
    assert f"{diagnostic:g}" in labels


def test_the_diagnostic_band_matches_the_label_rule(prof):
    """Positive is FPG >= 126 or HbA1c >= 6.5. The counts in the top bands must
    therefore not exceed the positive count."""
    with cohort_profile.COHORT.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    positives = sum(1 for r in rows if (r.get("ada_label") or "").strip() == "Positive")
    top = {}
    for g in prof["groups"]:
        if "and above" in " ".join(r["label"] for r in g["rows"]):
            for r in g["rows"]:
                if r["label"].endswith("and above"):
                    top[g["name"]] = r["count"]
    for name, count in top.items():
        assert count <= positives, f"{name}: {count} in the diagnostic band but {positives} positives"


# ------------------------------------------------------------------ the page

def _strip_comments(src: str) -> str:
    """A figure mentioned in a comment is not a figure the page shows."""
    return re.sub(r"//[^\n]*", "", src)


def _card() -> str:
    i = JS.index('ph.textContent = "Cohort distribution"')
    return _strip_comments(
        JS[JS.index("var dist = ds.distribution;"): JS.index("host.appendChild(pcard);", i)])


def test_the_page_writes_no_figure_of_its_own():
    stray = re.findall(r"\b\d{2,}\b", _card())
    assert not stray, f"hardcoded figures in the distribution card: {stray}"


def test_the_page_shows_a_total_row():
    """The manuscript's TOTAL row is blank; this one is filled from the count."""
    assert "TOTAL" in _card()
    assert "dist.n" in _card()
