"""Distribution of the synthetic cohort, counted from the file.

The manuscript carries a table of this shape. This builds the same thing from
backend/app/data/synthetic_cohort.csv at request time, so the figures on the
page are counts of the rows that are actually there rather than numbers typed
into a template.

Two rules shape what is here. Band edges are imported from triage.py and never
restated, including in the labels -- a band whose label says one number while
its counting uses another is the failure this avoids. And age is reported as
minimum, median and maximum rather than in bands, because any band boundary
would be invented here, and this module invents nothing.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from .triage import THRESHOLDS

COHORT = Path(__file__).resolve().parents[1] / "data" / "synthetic_cohort.csv"

_FPG_LOW = THRESHOLDS["fasting_glucose_intermediate_low_mgdl"]
_FPG_DIAGNOSTIC = THRESHOLDS["fasting_glucose_diagnostic_mgdl"]
_A1C_LOW = THRESHOLDS["hba1c_intermediate_low_pct"]
_A1C_DIAGNOSTIC = THRESHOLDS["hba1c_diagnostic_pct"]


def _num(text: str) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _band(value: float | None, low: float, diagnostic: float, unit: str) -> str:
    """Label built from the same constants used to compare, so the two cannot
    disagree. `unit` only trims the trailing zero on the HbA1c figures."""
    def show(x: float) -> str:
        return f"{x:g}"

    if value is None:
        return "not recorded"
    if value < low:
        return f"below {show(low)}{unit}"
    if value < diagnostic:
        return f"{show(low)} to below {show(diagnostic)}{unit}"
    return f"{show(diagnostic)}{unit} and above"


def _rows(counts: dict[str, int], n: int) -> list[dict]:
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"label": k, "count": v, "percent": round(v * 100 / n, 1)}
            for k, v in ordered]


@lru_cache(maxsize=1)
def profile() -> dict | None:
    """None when the cohort file is absent, which is the deployed default for
    a checkout without it. The page then shows nothing rather than a zero."""
    if not COHORT.exists():
        return None
    with COHORT.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None

    n = len(rows)
    ages = sorted(a for a in (_num(r.get("Age_Years", "")) for r in rows) if a is not None)

    def tally(column: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in rows:
            key = (r.get(column) or "").strip() or "not recorded"
            counts[key] = counts.get(key, 0) + 1
        return counts

    def banded(column: str, low: float, diagnostic: float, unit: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in rows:
            key = _band(_num(r.get(column, "")), low, diagnostic, unit)
            counts[key] = counts.get(key, 0) + 1
        return counts

    median = None
    if ages:
        mid = len(ages) // 2
        median = ages[mid] if len(ages) % 2 else (ages[mid - 1] + ages[mid]) / 2

    return {
        "n": n,
        "age_years": ({"minimum": ages[0], "median": median, "maximum": ages[-1]}
                      if ages else None),
        "band_source": "app/services/triage.py THRESHOLDS",
        "groups": [
            {"name": "Sex", "rows": _rows(tally("Sex"), n)},
            {"name": "Municipality", "rows": _rows(tally("Municipality"), n)},
            {"name": "Family history of T2D", "rows": _rows(tally("Family_History_of_T2D"), n)},
            {"name": "Physical activity", "rows": _rows(tally("Physical_Activity"), n)},
            {"name": "Hypertension history", "rows": _rows(tally("Hypertension_History"), n)},
            {"name": "Fasting blood glucose (mg/dL)",
             "rows": _rows(banded("Fasting_Blood_Glucose_mg_dL",
                                  _FPG_LOW, _FPG_DIAGNOSTIC, ""), n)},
            {"name": "HbA1c (%)",
             "rows": _rows(banded("HbA1c_Percent", _A1C_LOW, _A1C_DIAGNOSTIC, ""), n)},
        ],
    }
