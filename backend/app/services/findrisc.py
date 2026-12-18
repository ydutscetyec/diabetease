"""FINDRISC: the one forecast this system makes, and it is not ours.

Everything else here answers "does this person have diabetes now", from the
ADA thresholds, as a rule check. This answers "what is this person's risk of
developing it", and it can do that only because Lindstrom and Tuomilehto
derived it on a real cohort followed over time. We apply their published
instrument. We did not fit it, tune it or validate it, and the project's own
model takes no part in it.

Three rules hold the claim honest.

Nothing is imputed. The instrument is a sum, so a missing item silently scores
zero and the total comes out too low -- the one failure mode that looks like a
working answer. If any of the eight is absent, this returns no score and names
what is missing.

It is suppressed where it does not apply. The instrument estimates risk of
DEVELOPING diabetes, so it is meaningless for someone whose own figures are
already diagnostic, and an irrelevance for someone being told to go to an
emergency department. In both cases the caller gets a reason instead.

It never speaks for the triage. The result is a separate block. It cannot
change a tier, raise or lower an emergency, or alter what triage.py decided.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .triage import (
    FINDRISC_BANDS,
    FINDRISC_LOCAL_EVIDENCE,
    FINDRISC_POINTS,
    FINDRISC_SOURCE,
    THRESHOLDS,
)

# The eight items, in the published order, with the label shown to a person.
ITEMS = (
    ("age", "Age"),
    ("bmi", "Body mass index"),
    ("waist", "Waist circumference"),
    ("activity", "At least 30 minutes of daily physical activity"),
    ("diet", "Vegetables, fruit or berries daily"),
    ("bp_medication", "Has ever taken antihypertensive medication"),
    ("high_glucose_ever", "Has ever been found to have high blood glucose"),
    ("family_history", "Family history of diabetes"),
)


@dataclass
class FindriscInput:
    age: int | None = None
    sex: str | None = None                      # "female" | "male"
    bmi: float | None = None
    waist_cm: float | None = None
    daily_activity_30min: str | None = None     # "yes" | "no"
    daily_vegetables: str | None = None         # "yes" | "no"
    antihypertensive_ever: str | None = None    # "yes" | "no"
    high_glucose_ever: str | None = None        # "yes" | "no"
    family_history: str | None = None           # none | second_degree | first_degree


@dataclass
class FindriscResult:
    available: bool
    # "points", not "score". The response must expose no field called score,
    # and the guard in test_glycemic_status.py is right to insist: this system
    # emits no risk score of its own. What this holds is an additive point sum
    # from a published instrument, which is a different kind of thing.
    points: int | None = None
    band: str | None = None
    breakdown: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    suppressed_reason: str | None = None
    source: str = FINDRISC_SOURCE
    local_evidence: str = FINDRISC_LOCAL_EVIDENCE


def _graded(value: float | None, table: tuple) -> int | None:
    """Points for a value against an ascending (upper_bound, points) table.

    The final entry's bound is None, meaning everything above. Written once so
    the age, BMI and waist items cannot drift apart.
    """
    if value is None:
        return None
    for bound, points in table:
        if bound is None or value < bound:
            return points
    return table[-1][1]


def _choice(value: str | None, table: dict[str, int]) -> int | None:
    if value is None:
        return None
    return table.get(value)


def _already_diagnostic(glucose_test_type: str | None, glucose_mgdl: float | None,
                        hba1c_pct: float | None) -> bool:
    """Whether the person's own figures already meet a diagnostic threshold.

    Uses the same THRESHOLDS the triage uses, so the two cannot disagree about
    what diagnostic means.
    """
    if hba1c_pct is not None and hba1c_pct >= THRESHOLDS["hba1c_diagnostic_pct"]:
        return True
    if glucose_mgdl is None:
        return False
    key = {
        "fasting": "fasting_glucose_diagnostic_mgdl",
        "two_hour": "two_hour_glucose_diagnostic_mgdl",
        "random": "random_glucose_diagnostic_mgdl",
    }.get(glucose_test_type or "")
    return key is not None and glucose_mgdl >= THRESHOLDS[key]


def score(data: FindriscInput, *, emergency: bool = False,
          glucose_test_type: str | None = None, glucose_mgdl: float | None = None,
          hba1c_pct: float | None = None) -> FindriscResult:
    if emergency:
        return FindriscResult(
            available=False,
            suppressed_reason="Not shown during an emergency result. The "
                              "instrument estimates risk over years and has "
                              "nothing to say about what to do now.")

    if _already_diagnostic(glucose_test_type, glucose_mgdl, hba1c_pct):
        return FindriscResult(
            available=False,
            suppressed_reason="Not shown, because the figures entered already "
                              "meet a diagnostic threshold. FINDRISC estimates "
                              "the risk of developing type 2 diabetes and does "
                              "not apply to someone who may already have it.")

    waist_table = None
    if data.sex in ("male", "female"):
        waist_table = FINDRISC_POINTS[f"waist_cm_{data.sex}"]

    points: dict[str, int | None] = {
        "age": _graded(data.age, FINDRISC_POINTS["age_years"]),
        "bmi": _graded(data.bmi, FINDRISC_POINTS["bmi_kg_m2"]),
        "waist": _graded(data.waist_cm, waist_table) if waist_table else None,
        "activity": _choice(data.daily_activity_30min,
                            FINDRISC_POINTS["daily_activity_30min"]),
        "diet": _choice(data.daily_vegetables,
                        FINDRISC_POINTS["daily_vegetables_fruit_berries"]),
        "bp_medication": _choice(data.antihypertensive_ever,
                                 FINDRISC_POINTS["antihypertensive_medication_ever"]),
        "high_glucose_ever": _choice(data.high_glucose_ever,
                                     FINDRISC_POINTS["high_blood_glucose_ever"]),
        "family_history": _choice(data.family_history,
                                  FINDRISC_POINTS["family_history"]),
    }

    missing = [label for key, label in ITEMS if points[key] is None]
    if missing:
        if data.waist_cm is not None and waist_table is None:
            missing = [m for m in missing if m != "Waist circumference"]
            missing.append("Sex, which sets the waist circumference cut-offs")
        return FindriscResult(available=False, missing=missing)

    total = sum(int(p) for p in points.values())  # type: ignore[arg-type]
    band = None
    for ceiling, name, _published in FINDRISC_BANDS:
        if total <= ceiling:
            band = name
            break

    # The band travels; the published frequency behind it does not. The two
    # rest on different evidence. Discrimination -- putting people in the right
    # order -- is what the Philippine validations measured, at ROC-AUC 0.738 to
    # 0.752, and it is what the band expresses. Calibration, which is what makes
    # an absolute frequency mean anything in a given population, has never been
    # done here, and "about 1 in 3" is a Finnish ten-year rate. Showing it would
    # carry Finland's base rate into South Cotabato under a local label.
    return FindriscResult(
        available=True,
        points=total,
        band=band,
        breakdown=[{"item": label, "points": points[key]} for key, label in ITEMS],
    )
