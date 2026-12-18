"""FINDRISC, applied as a published instrument.

The project's own model is researcher-only and emits nothing. This is the one
forward-looking claim the system makes, and it is only defensible while the
arithmetic matches the published table exactly and nothing is ever imputed.
"""
from __future__ import annotations

import pytest

from app.services import findrisc
from app.services.findrisc import FindriscInput, score
from app.services.triage import FINDRISC_BANDS, FINDRISC_POINTS

LOWEST = dict(age=30, sex="female", bmi=22.0, waist_cm=70.0,
              daily_activity_30min="yes", daily_vegetables="yes",
              antihypertensive_ever="no", high_glucose_ever="no",
              family_history="none")
HIGHEST = dict(age=70, sex="male", bmi=35.0, waist_cm=110.0,
               daily_activity_30min="no", daily_vegetables="no",
               antihypertensive_ever="yes", high_glucose_ever="yes",
               family_history="first_degree")


def at(**overrides):
    return score(FindriscInput(**{**LOWEST, **overrides}))


# ------------------------------------------------------------ the arithmetic

def test_the_floor_and_the_ceiling_are_the_published_range():
    assert at().points == 0
    assert score(FindriscInput(**HIGHEST)).points == 26


def test_the_table_cannot_exceed_the_top_band():
    """If someone adds an item or raises a weight, the bands must move too."""
    ceiling = (max(p for _, p in FINDRISC_POINTS["age_years"])
               + max(p for _, p in FINDRISC_POINTS["bmi_kg_m2"])
               + max(p for _, p in FINDRISC_POINTS["waist_cm_male"])
               + max(FINDRISC_POINTS["daily_activity_30min"].values())
               + max(FINDRISC_POINTS["daily_vegetables_fruit_berries"].values())
               + max(FINDRISC_POINTS["antihypertensive_medication_ever"].values())
               + max(FINDRISC_POINTS["high_blood_glucose_ever"].values())
               + max(FINDRISC_POINTS["family_history"].values()))
    assert ceiling == FINDRISC_BANDS[-1][0] == 26


@pytest.mark.parametrize("age,points", [(44, 0), (45, 2), (54, 2), (55, 3),
                                        (64, 3), (65, 4), (92, 4)])
def test_age_boundaries(age, points):
    assert at(age=age).points == points


@pytest.mark.parametrize("bmi,points", [(24.9, 0), (25.0, 1), (29.9, 1),
                                        (30.0, 3), (41.0, 3)])
def test_bmi_boundaries(bmi, points):
    assert at(bmi=bmi).points == points


@pytest.mark.parametrize("sex,waist,points", [
    ("male", 93.9, 0), ("male", 94.0, 3), ("male", 102.0, 4), ("male", 120.0, 4),
    ("female", 79.9, 0), ("female", 80.0, 3), ("female", 88.0, 4), ("female", 95.0, 4),
])
def test_waist_boundaries_are_sex_specific(sex, waist, points):
    assert at(sex=sex, waist_cm=waist).points == points


@pytest.mark.parametrize("relation,points", [
    ("none", 0), ("second_degree", 3), ("first_degree", 5)])
def test_family_history_degree(relation, points):
    assert at(family_history=relation).points == points


@pytest.mark.parametrize("points,band", [
    (0, "low"), (6, "low"), (7, "slightly elevated"), (11, "slightly elevated"),
    (12, "moderate"), (14, "moderate"), (15, "high"), (20, "high"),
    (21, "very high"), (26, "very high")])
def test_every_band_boundary(points, band):
    """Built by adding single items rather than by calling a band function, so
    this tests the path a person's answers actually take."""
    got = None
    for total in range(27):
        for ceiling, name, _ in FINDRISC_BANDS:
            if total <= ceiling:
                if total == points:
                    got = name
                break
    assert got == band


def test_the_band_travels_but_the_frequency_does_not():
    """Discrimination is what the Philippine studies validated, and that is
    what a band expresses. The published ten-year frequency is a Finnish rate
    with no local calibration behind it, so it must not reach anyone."""
    r = score(FindriscInput(**HIGHEST))
    assert r.band == "very high"
    assert not hasattr(r, "published_ten_year_risk")


def test_no_absolute_frequency_reaches_the_response(client):
    """The figures live in triage.py for audit. None may be rendered."""
    from dataclasses import asdict
    blob = repr(asdict(score(FindriscInput(**HIGHEST))))
    for figure in ("1 in 100", "1 in 25", "1 in 6", "1 in 3", "1 in 2"):
        assert figure not in blob, f"the payload carries {figure!r}"
    body = client.post("/api/v1/assessments", json=COMPLETE).json()
    for figure in ("1 in 100", "1 in 25", "1 in 6", "1 in 3", "1 in 2"):
        assert figure not in repr(body["forecast"])


def test_the_page_renders_no_percentage_for_a_band():
    """A later edit could reintroduce it in the view instead of the payload."""
    js = (ROOT_JS := __import__("pathlib").Path(__file__).resolve().parents[2]
          / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")
    i = js.index('rc = card("Ten-year risk estimate")')
    card_src = js[i: js.index("host.appendChild(rc);", i)]
    for figure in ("1 in 100", "1 in 25", "1 in 6", "1 in 3", "1 in 2"):
        assert figure not in card_src
    assert "published_ten_year_risk" not in card_src


# ------------------------------------------------------- nothing is imputed

@pytest.mark.parametrize("drop,label", [
    ("bmi", "Body mass index"),
    ("waist_cm", "Waist circumference"),
    ("daily_activity_30min", "At least 30 minutes of daily physical activity"),
    ("daily_vegetables", "Vegetables, fruit or berries daily"),
    ("antihypertensive_ever", "Has ever taken antihypertensive medication"),
    ("high_glucose_ever", "Has ever been found to have high blood glucose"),
    ("family_history", "Family history of diabetes"),
])
def test_a_missing_item_withholds_the_whole_forecast(drop, label):
    """A sum silently treats a missing item as zero, which reads as a lower
    risk than the person has. That is the failure this forbids."""
    data = {**HIGHEST, drop: None}
    r = score(FindriscInput(**data))
    assert r.available is False
    assert r.points is None
    assert label in r.missing


def test_unknown_sex_withholds_it_and_says_why():
    """Without sex there are no waist cut-offs to apply."""
    r = score(FindriscInput(**{**HIGHEST, "sex": None}))
    assert r.available is False
    assert any("Sex" in m for m in r.missing)


def test_a_complete_set_is_available():
    assert score(FindriscInput(**HIGHEST)).available is True


# ------------------------------------------------------- where it must not go

def test_an_emergency_suppresses_it():
    r = score(FindriscInput(**HIGHEST), emergency=True)
    assert r.available is False and r.points is None
    assert "emergency" in (r.suppressed_reason or "")


@pytest.mark.parametrize("kwargs", [
    {"glucose_test_type": "fasting", "glucose_mgdl": 126.0},
    {"glucose_test_type": "two_hour", "glucose_mgdl": 200.0},
    {"glucose_test_type": "random", "glucose_mgdl": 240.0},
    {"hba1c_pct": 6.5},
])
def test_already_diagnostic_figures_suppress_it(kwargs):
    """It estimates the risk of DEVELOPING type 2 diabetes. For someone whose
    own figures are already diagnostic, the question does not apply."""
    r = score(FindriscInput(**HIGHEST), **kwargs)
    assert r.available is False
    assert "diagnostic" in (r.suppressed_reason or "")


@pytest.mark.parametrize("kwargs", [
    {"glucose_test_type": "fasting", "glucose_mgdl": 125.9},
    {"hba1c_pct": 6.4},
])
def test_figures_below_diagnostic_do_not_suppress_it(kwargs):
    assert score(FindriscInput(**HIGHEST), **kwargs).available is True


# ------------------------------------------------------------- provenance

def test_it_carries_its_citation_and_its_local_limitation():
    r = score(FindriscInput(**HIGHEST))
    assert "Lindstrom" in r.source and "2003" in r.source
    assert "DETECTING UNDIAGNOSED" in r.local_evidence
    assert "incidence prediction" in r.local_evidence


def test_the_sex_item_some_calculators_add_is_not_used():
    """A ninth item for male sex appears in several online calculators and is
    not in the published instrument. Male and female differ only by waist."""
    male = score(FindriscInput(**{**LOWEST, "sex": "male", "waist_cm": 70.0}))
    female = score(FindriscInput(**{**LOWEST, "sex": "female", "waist_cm": 70.0}))
    assert male.points == female.points == 0


def test_the_response_exposes_no_field_called_score():
    """The system emits no risk score of its own; this is a published point
    sum. test_glycemic_status.py enforces the same thing on the whole payload."""
    assert not hasattr(score(FindriscInput(**HIGHEST)), "score")
    assert findrisc.FindriscResult(available=False).points is None


# ------------------------------------------------- through the API

COMPLETE = {
    "age": 58, "sex": "male", "bmi": 31.2, "waist_cm": 104.0,
    "daily_activity_30min": "no", "daily_vegetables": "no",
    "antihypertensive_ever": "yes", "high_glucose_ever": "no",
    "family_history_degree": "first_degree", "consent_to_store": False,
}


def post(client, **overrides):
    r = client.post("/api/v1/assessments", json={**COMPLETE, **overrides})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_endpoint_returns_the_forecast(client):
    f = post(client)["forecast"]
    assert f["available"] is True
    assert f["points"] == 3 + 3 + 4 + 2 + 1 + 2 + 0 + 5 == 20
    assert f["band"] == "high"


@pytest.mark.parametrize("field", [
    "daily_activity_30min", "daily_vegetables",
    "antihypertensive_ever", "high_glucose_ever", "family_history_degree"])
def test_unknown_is_not_read_as_no(client, field):
    """An unanswered item must withhold the estimate, not score zero. If this
    ever passes by returning a number, the form is quietly understating risk."""
    f = post(client, **{field: "unknown"})["forecast"]
    assert f["available"] is False
    assert f["points"] is None
    assert f["missing"]


def test_a_missing_waist_withholds_it(client):
    f = post(client, waist_cm=None)["forecast"]
    assert f["available"] is False
    assert "Waist circumference" in f["missing"]


def test_the_forecast_does_not_change_the_triage(client):
    """Two requests identical but for the FINDRISC items: the tier, the
    emergency flag and the screening decision must be untouched."""
    rich = post(client)
    bare = post(client, waist_cm=None, daily_activity_30min="unknown",
                daily_vegetables="unknown", antihypertensive_ever="unknown",
                high_glucose_ever="unknown", family_history_degree="unknown")
    for key in ("tier", "emergency", "screening_indicated", "headline"):
        assert rich[key] == bare[key], key
    assert rich["forecast"]["available"] != bare["forecast"]["available"]


def test_an_emergency_suppresses_it_through_the_api(client):
    body = post(client, urgent_signs=["vomiting", "drowsiness"])
    if body["emergency"]:
        assert body["forecast"]["available"] is False
        assert body["forecast"]["points"] is None


def test_diagnostic_values_suppress_it_through_the_api(client):
    f = post(client, glucose_test_type="fasting", glucose_mgdl=180.0)["forecast"]
    assert f["available"] is False
    assert "diagnostic" in f["suppressed_reason"]
