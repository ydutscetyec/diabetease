"""The dataset summary the research page shows.

Table 2 of the manuscript described a 140/30/30 split, 6 input parameters and
3 outcome categories. The system has none of those. These tests hold the
endpoint to what was actually measured, and hold the page to reading it rather
than restating it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = (ROOT / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")
REPORT = json.loads(
    (ROOT / "backend" / "app" / "data" / "model_evaluation.json").read_text(encoding="utf-8")
)


def metrics(client, admin_token):
    r = client.get("/api/v1/admin/metrics",
                   headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_endpoint_reports_the_dataset(client, admin_token):
    ds = metrics(client, admin_token)["dataset"]
    assert ds["cohort"]["n"] == REPORT["cohort"]["n"]
    assert ds["synthetic"] is True


def test_the_cohort_is_the_whole_file(client, admin_token):
    """500 rows, not the 200 a 140/30/30 split would imply."""
    rows = (ROOT / "backend" / "app" / "data" / "synthetic_cohort.csv").read_text(
        encoding="utf-8").strip().splitlines()
    assert metrics(client, admin_token)["dataset"]["cohort"]["n"] == len(rows) - 1


def test_the_evaluation_method_is_stated_and_has_no_held_out_split(client, admin_token):
    ev = metrics(client, admin_token)["dataset"]["evaluation"]
    assert "cross-validation" in ev["method"]
    assert ev["held_out_split"] is None, "a split here would contradict train_cohort.py"


@pytest.fixture
def with_the_shipped_model(monkeypatch):
    """conftest.py points MODEL_PATH at an absent file on purpose, so most of
    the suite exercises the no-model path. The two tests below are the opposite
    case and opt in, the same way test_synthetic_cohort.py does."""
    from app.config import get_settings
    from app.services import inference, linear_model

    artifact = Path(__file__).resolve().parents[1] / "ml" / "artifacts" / "model.joblib"
    monkeypatch.setenv("MODEL_PATH", str(artifact))
    get_settings.cache_clear()
    inference.load_model(force=True)
    linear_model.load(force=True)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    inference.load_model(force=True)
    linear_model.load(force=True)


def test_the_input_parameters_come_from_the_artifact(
        client, admin_token, with_the_shipped_model):
    """Seven, and named -- not the six the table claimed."""
    ds = metrics(client, admin_token)["dataset"]
    artifact = json.loads(
        (ROOT / "backend" / "ml" / "artifacts" / "model.json").read_text(encoding="utf-8"))
    expected = len(artifact["numeric"]) + len(artifact["categorical"])
    assert ds["input_parameters"] == expected
    assert len(ds["feature_names"]) == expected


def test_the_outcome_is_binary(client, admin_token, with_the_shipped_model):
    """The three bands are ADA triage bands, not model classes."""
    ds = metrics(client, admin_token)["dataset"]
    assert len(ds["outcome_labels"]) == 2
    assert set(ds["cohort"]["label_counts"]) == {"Negative", "Positive"}
    assert len(ds["cohort"]["bands"]) == 3


def test_the_label_counts_sum_to_the_cohort(client, admin_token):
    ds = metrics(client, admin_token)["dataset"]
    assert sum(ds["cohort"]["label_counts"].values()) == ds["cohort"]["n"]
    assert sum(ds["cohort"]["bands"].values()) == ds["cohort"]["n"]


# ------------------------------------------------------------------ the page

def _strip_comments(src: str) -> str:
    """A figure mentioned in a comment is not a figure the page shows."""
    return re.sub(r"//[^\n]*", "", src)


def _card() -> str:
    i = JS.index('dh.textContent = "Dataset and model"')
    return _strip_comments(
        JS[JS.index("var ds = b.dataset || {};"): JS.index("host.appendChild(dcard);", i)])


def test_the_card_states_no_figure_of_its_own():
    """Every number must arrive from the API. A literal here is a number that
    can drift away from the data the moment anything is retrained."""
    stray = [n for n in re.findall(r"\b\d{2,}\b", _card())]
    assert not stray, f"hardcoded figures in the dataset card: {stray}"


def test_the_card_reads_the_fields_the_endpoint_sends():
    card = _card()
    for field in ("cohort.n", "label_counts", "bands", "input_parameters",
                  "feature_names", "evaluation.method"):
        assert field.split(".")[-1] in card, f"{field} is not read by the page"


def test_the_trainer_still_records_how_it_evaluated():
    """So a regenerated report keeps the block instead of silently dropping it."""
    src = (ROOT / "backend" / "ml" / "train_cohort.py").read_text(encoding="utf-8")
    assert '"evaluation": {' in src
    assert "cv.get_n_splits()" in src, "the split count must come from the splitter"


def test_with_no_model_loaded_the_shape_is_reported_as_unknown(client, admin_token):
    """The deployed default. It must say nothing rather than say six."""
    ds = metrics(client, admin_token)["dataset"]
    assert ds["input_parameters"] is None
    assert ds["cohort"]["n"] == REPORT["cohort"]["n"], "the cohort is a file, not the model"
