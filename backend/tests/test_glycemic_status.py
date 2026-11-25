"""Glycemic status: one published goal, one measured value, and no grading.

The request this was built for asked for "forecasting capability to determine
how severe the diabetes is". Two different things are bundled in that phrase and
neither arrives intact:

Forecasting needs longitudinal data -- a baseline, a follow-up period, and
whether diabetes developed in between. The cohort is 500 unique people with one
row each and no date, visit, or follow-up column of any kind. There is no
outcome-over-time to fit, so nothing here forecasts, and test_no_forecasting_
claim_anywhere holds that no part of the app says otherwise.

Severity has no validated scheme. ADA publishes a glycemic *goal* -- under 7%
for many nonpregnant adults, recommendation 6.3a -- and no graded bands above
it, so "A1C 9% = severe" would have been an invented clinical threshold. What is
reported instead is the comparison that is published, plus an explicit list of
the six dimensions a real severity assessment would need and this form does not
collect.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import triage
from app.services.triage import TriageInput, glycemic_assessment

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"


def mk(**kw) -> TriageInput:
    base = dict(age=55, family_history_t2d="no", asian_ancestry="unknown", bmi=27.0,
                risk_factors=[], symptoms=[], urgent_signs=[],
                glucose_test_type="fasting", glucose_mgdl=None, hba1c_pct=None)
    base.update(kw)
    return TriageInput(**base)


def test_the_goal_matches_the_published_recommendation():
    assert triage.GLYCEMIC_TARGET_PCT == 7.0
    src = triage.GLYCEMIC_SOURCE
    for needed in ("6.3a", "Section 6", "2026", "nonpregnant"):
        assert needed in src, f"the citation does not mention {needed!r}"
    assert "6.5" in src, (
        "the citation must record that less stringent goals are allowed; "
        "presenting <7% as universal would misstate the recommendation")


@pytest.mark.parametrize("a1c,expected", [
    (9.4, "above the general goal"),
    (7.0, "above the general goal"),      # the goal is "under 7%", so 7.0 is not under it
    (6.9, "at or below the general goal"),
    (6.5, "at or below the general goal"),
])
def test_status_is_the_comparison_with_the_goal(a1c, expected):
    out = glycemic_assessment(mk(hba1c_pct=a1c, glucose_mgdl=150))
    assert out["applicable"] is True
    assert out["glycemic_status"] == expected


def test_the_goal_is_not_applied_below_the_diagnostic_thresholds():
    """Section 6's goal is written for people being treated for diabetes.

    Telling someone with an A1C of 5.9% that they are "at or below the goal"
    would read as reassurance drawn from a recommendation that does not cover
    them, when the useful result is the prediabetes band and a referral.
    """
    out = glycemic_assessment(mk(hba1c_pct=5.9, glucose_mgdl=110))
    assert out["applicable"] is False
    assert out["glycemic_status"] is None
    assert "below the diagnostic thresholds" in out["reason"]


def test_no_a1c_means_no_comparison():
    out = glycemic_assessment(mk(glucose_mgdl=150))
    assert out["applicable"] is False
    assert "no A1C" in out["reason"]


def test_every_response_disclaims_being_a_severity_grade():
    """Including the ones where the comparison does not apply."""
    for case in (dict(hba1c_pct=9.0, glucose_mgdl=160), dict(hba1c_pct=5.5),
                 dict(glucose_mgdl=100), dict()):
        out = glycemic_assessment(mk(**case))
        assert out["is_severity_classification"] is False, case
        assert len(out["dimensions_not_assessed"]) == 6, (
            f"expected all six unassessed dimensions to be listed, got "
            f"{len(out['dimensions_not_assessed'])}: {case}")
        for d in out["dimensions_not_assessed"]:
            assert d["dimension"] and d["requires"], d


def test_the_unassessed_dimensions_name_what_they_would_need():
    """A reviewer's first question is what was left out, so the answer ships."""
    needs = {d["dimension"]: d["requires"] for d in triage.DIMENSIONS_NOT_ASSESSED}
    assert "eGFR" in needs["Kidney involvement"]
    assert "albumin" in needs["Kidney involvement"].lower()
    assert "lipid" in needs["Cardiovascular risk"].lower()
    assert "eye" in needs["Retinopathy"].lower()
    for dimension, requirement in needs.items():
        assert requirement.strip(), dimension


def test_the_service_can_never_return_a_graded_status():
    """No invented tier, checked by enumeration rather than by grep.

    The first version of this scanned triage.py for the words "mild" and
    "severe" and failed on the sentence that says no validated scheme sorts type
    2 diabetes into mild, moderate or severe -- the disclaimer, not a violation.
    What matters is the set of values the function can actually produce, so
    sweep the input range and look at the outputs.
    """
    allowed = {"above the general goal", "at or below the general goal", None}
    seen = set()
    for a1c in [x / 10 for x in range(40, 150)]:          # 4.0% to 14.9%
        for fpg in (None, 80, 110, 130, 200):
            out = glycemic_assessment(mk(hba1c_pct=a1c, glucose_mgdl=fpg))
            seen.add(out["glycemic_status"])
    assert seen <= allowed, f"unexpected status values produced: {seen - allowed}"
    graded = {v for v in seen if v and any(
        w in v.lower() for w in ("mild", "moderate", "severe", "stage", "grade"))}
    assert not graded, f"the service grades severity: {graded}"


def test_the_api_description_denies_predicting():
    """Assert the positive claim, which cannot be satisfied by a disclaimer.

    Scanning for forecasting words matched legitimate prose about risk factors,
    so this checks that main.py states the guarantee instead.
    """
    text = (BACKEND / "app" / "main.py").read_text(encoding="utf-8")
    assert "never a model prediction" in text, (
        "the API description no longer states that the assessment returns no "
        "prediction; that sentence is the user-facing guarantee")


def test_nothing_user_facing_offers_a_years_ahead_prediction():
    """The specific overclaim this data cannot support: a horizon.

    "5-year risk" or "risk of developing within N years" needs a follow-up
    period, and there isn't one. A horizon in the interface would be a number
    nobody could check.
    """
    import re

    offenders = []
    for path in (FRONTEND / "index.html", BACKEND / "app" / "schemas.py",
                 BACKEND / "app" / "services" / "triage.py"):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"(\d+)[- ]year (?:risk|probability|prediction)", text, re.I):
            offenders.append(f"{path.name}: {m.group(0)!r}")
        for m in re.finditer(r"(?:chance|probability|likelihood) of developing", text, re.I):
            offenders.append(f"{path.name}: {m.group(0)!r}")
    assert not offenders, (
        f"a prediction horizon appears in the interface: {offenders}")


def test_the_cohort_really_has_no_time_dimension():
    """The fact the two guards above rest on, asserted rather than assumed."""
    import csv

    with (BACKEND / "app" / "data" / "synthetic_cohort.csv").open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("Patient_ID")]
    ids = [r["Patient_ID"] for r in rows]
    assert len(ids) == len(set(ids)), (
        "a repeated Patient_ID would mean follow-up visits exist after all, and "
        "the no-forecasting reasoning would need revisiting")
    temporal = [c for c in rows[0]
                if any(k in c.lower() for k in ("date", "visit", "follow", "time", "month"))]
    assert not temporal, f"temporal columns appeared: {temporal}"


def test_the_assessment_returns_the_block_and_still_no_score(client):
    body = client.post("/api/v1/assessments", json={
        "age": 58, "municipality": "Surallah", "family_history_t2d": "yes",
        "asian_ancestry": "yes", "bmi": 31.0, "risk_factors": ["hypertension"],
        "symptoms": [], "urgent_signs": [], "glucose_test_type": "fasting",
        "glucose_mgdl": 168, "hba1c_pct": 8.4, "consent_to_store": False,
    }).json()
    gly = body["glycemic"]
    assert gly["applicable"] is True
    assert gly["glycemic_status"] == "above the general goal"
    assert gly["is_severity_classification"] is False
    assert "6.3a" in gly["source"]
    # keys, not a flat substring: is_severity_classification and
    # not_a_severity_note are the disclaimers and must be present
    def keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield k
                yield from keys(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from keys(v)

    present = set(keys(body))
    for banned in ("probability", "risk_score", "score", "confidence",
                   "likelihood", "severity_grade", "severity_score"):
        assert banned not in present, f"the response exposes a {banned!r} field"
    assert gly["not_a_severity_note"]
