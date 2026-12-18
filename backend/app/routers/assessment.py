from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import AssessmentSession
from ..schemas import AssessmentRequest, AssessmentResponse
from ..services import inference
from ..services import findrisc as findrisc_service
from ..services.triage import TriageInput, evaluate, glycemic_assessment

router = APIRouter(prefix="/api/v1", tags=["assessment"])


def _age_band(age: int) -> str:
    for lo, hi in ((0, 4), (5, 9), (10, 14), (15, 19), (20, 29), (30, 44), (45, 64)):
        if lo <= age <= hi:
            return f"{lo}-{hi}"
    return "65+"


@router.post("/assessments", response_model=AssessmentResponse)
def create_assessment(payload: AssessmentRequest, db: Session = Depends(get_db)) -> AssessmentResponse:
    settings = get_settings()
    triage_input = TriageInput(
        age=payload.age,
        family_history_t2d=payload.family_history_t2d,
        asian_ancestry=payload.asian_ancestry,
        bmi=payload.bmi,
        risk_factors=payload.risk_factors,
        symptoms=payload.symptoms,
        urgent_signs=payload.urgent_signs,
        glucose_test_type=payload.glucose_test_type,
        glucose_mgdl=payload.glucose_mgdl,
        hba1c_pct=payload.hba1c_pct,
    )
    result = evaluate(triage_input)
    glycemic = glycemic_assessment(triage_input)

    # "unknown" means not answered, and must not become a zero-point "no".
    def answered(value: str) -> str | None:
        return None if value == "unknown" else value

    forecast = findrisc_service.score(
        findrisc_service.FindriscInput(
            age=payload.age,
            sex=payload.sex if payload.sex in ("female", "male") else None,
            bmi=payload.bmi,
            waist_cm=payload.waist_cm,
            daily_activity_30min=answered(payload.daily_activity_30min),
            daily_vegetables=answered(payload.daily_vegetables),
            antihypertensive_ever=answered(payload.antihypertensive_ever),
            high_glucose_ever=answered(payload.high_glucose_ever),
            family_history=answered(payload.family_history_degree),
        ),
        emergency=result.emergency,
        glucose_test_type=payload.glucose_test_type,
        glucose_mgdl=payload.glucose_mgdl,
        hba1c_pct=payload.hba1c_pct,
    )

    model_status = inference.status()

    stored = False
    # Storage requires BOTH an operator setting and the respondent's consent, and is
    # skipped entirely for emergency results so nobody is delayed by a database write.
    if settings.store_assessments and payload.consent_to_store and not result.emergency:
        db.add(AssessmentSession(
            age_band=_age_band(payload.age),
            municipality=payload.municipality,
            n_symptoms=len(payload.symptoms),
            n_urgent_signs=len(payload.urgent_signs),
            had_glucose=payload.glucose_mgdl is not None,
            had_hba1c=payload.hba1c_pct is not None,
            had_bmi=payload.bmi is not None,
            n_risk_factors=len(payload.risk_factors),
            screening_indicated=result.screening_indicated,
            triage_tier=result.tier,
            model_version=model_status.get("version"),
            purge_after=date.today() + timedelta(days=settings.assessment_retention_days),
        ))
        db.commit()
        stored = True

    return AssessmentResponse(
        tier=result.tier,
        emergency=result.emergency,
        headline=result.headline,
        explanation=result.explanation,
        reasons=result.reasons,
        screening_indicated=result.screening_indicated,
        screening_reason=result.screening_reason,
        glycemic=glycemic,
        forecast=asdict(forecast),
        threshold_source=result.threshold_source,
        model=model_status,
        stored=stored,
        api_version=settings.api_version,
    )


@router.get("/assessments/thresholds")
def thresholds() -> dict:
    from ..services.triage import THRESHOLD_SOURCE, THRESHOLDS
    return {"thresholds": THRESHOLDS, "source": THRESHOLD_SOURCE}
