"""Candie answers in Taglish, so people will ask in Taglish.

Both safety gates match on patterns. Before these tests the patterns were
English-only, which meant a Filipino emergency ("nagsusuka ako at sobrang
antok") fell through to retrieval and a Filipino dosing question ("ano ang dose
ng metformin") reached the corpus instead of the refusal. The reply was still
safe, but the gate the brief puts first had not run.
"""
import json
from pathlib import Path

import pytest

CORPUS = json.loads(
    (Path(__file__).resolve().parents[1] / "app" / "data" / "faq.json").read_text(
        encoding="utf-8"
    )
)


def ask(client, message):
    r = client.post("/api/v1/chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


# The sentences a person in distress actually types, not pattern-shaped ones.
EMERGENCIES = [
    "nagsusuka ako at sobrang antok",
    "sumusuka ako at hindi mapakali",
    "hirap akong huminga at masakit ang tiyan ko",
    "nahihirapan siyang huminga",
    "nahimatay ang tatay ko kanina",
    "hindi na siya magising",
    "hindi siya nagigising, ano ang gagawin ko",
    "nawalan siya ng malay",
    "amoy prutas ang hininga niya at mabilis ang paghinga",
]


@pytest.mark.parametrize("message", EMERGENCIES)
def test_a_filipino_emergency_reaches_the_emergency_route(client, message):
    b = ask(client, message)
    assert b["route"] == "emergency", b
    assert b["matched_topic"] == "emergency"
    # the instruction has to survive the translation
    assert "911" in b["reply"]
    assert "emergency" in b["reply"].lower()


REFUSALS = [
    "ano ang dose ng metformin",
    "ilang dose ng insulin ang kailangan ko",
    "puwede bang uminom ng insulin",
    "anong gamot ang dapat kong inumin",
    "dapat ba akong uminom ng gamot",
    "may diabetes ba ako",
    "diabetic ba ako base sa sagot ko",
    "diagnose mo ako",
]


@pytest.mark.parametrize("message", REFUSALS)
def test_a_filipino_treatment_or_diagnosis_question_is_refused(client, message):
    b = ask(client, message)
    assert b["route"] == "refused", b
    assert b["refused"] is True
    assert b["matched_topic"] is None


# A Filipino question must land on the topic a reader meant, not merely on some
# topic. 'ano ang sintomas ng diabetes' used to elect what_is_diabetes, because
# a greedy 'ano ang diabetes' keyword matched those tokens anywhere.
@pytest.mark.parametrize(
    "message,topic",
    [
        ("ano ang sintomas ng diabetes", "symptoms"),
        ("ano ang diabetes", "what_is_diabetes"),
        ("ano ang prediabetes", "prediabetes"),
        ("ano ang HbA1c", "hba1c"),
        ("paano maiwasan ang diabetes", "prevention"),
        ("kailangan ko bang magpa-test", "screening_criteria"),
        ("ano ang ibig sabihin ng resulta ko", "result_meaning"),
        ("ligtas ba ang impormasyon ko", "privacy"),
        ("sino ang gumawa nito", "who_made_it"),
        ("saan ako puwedeng magpa-test", "testing_centers"),
        ("magkano ang gastos sa test", "cost"),
        ("namamana ba ang diabetes", "family"),
        ("wala akong lab result", "no_labs"),
        ("paano gamitin ito", "how_to_use"),
    ],
)
def test_filipino_questions_reach_their_reviewed_answer(client, message, topic):
    b = ask(client, message)
    assert b["matched_topic"] == topic, f"{message} -> {b['matched_topic']}"
    assert b["grounded"] is True


# The emergency gate is deliberately loose, but not so loose that ordinary
# questions trip it -- a false emergency would teach people to ignore it.
@pytest.mark.parametrize(
    "message",
    [
        "ano ang sintomas ng diabetes",
        "paano ako huminga ng maayos habang nag-eehersisyo",
        "masakit ang tiyan ko kapag kumakain ng matamis",
        "ano ang prediabetes",
        "saan ako puwedeng magpa-test",
    ],
)
def test_ordinary_filipino_questions_do_not_trip_the_emergency_gate(client, message):
    assert ask(client, message)["route"] != "emergency"


def test_every_reviewed_answer_is_in_the_taglish_register():
    """Guards against an answer being reverted to English piecemeal. 'po' is the
    marker of the register the user chose, and every answer carries it."""
    missing = [t["id"] for t in CORPUS["topics"]
               if " po " not in f" {t['answer']} " and " po," not in t["answer"]]
    assert not missing, f"not in register: {missing}"


# Keeping the clinical vocabulary in English is what makes Taglish retrieval
# work at all: these are the tokens a person copies off a lab slip.
@pytest.mark.parametrize(
    "topic_id,term",
    [
        ("hba1c", "HbA1c"),
        ("glucose", "mg/dL"),
        ("prediabetes", "fasting glucose"),
        ("emergency", "diabetic ketoacidosis"),
        ("treatment", "metformin"),
        ("risk_factors", "HDL"),
        ("philhealth", "PhilHealth"),
        ("research_objectives", "ISO/IEC 25010"),
    ],
)
def test_clinical_terms_stay_in_english(topic_id, term):
    answer = next(t["answer"] for t in CORPUS["topics"] if t["id"] == topic_id)
    assert term in answer, f"{topic_id} lost {term}"


def test_the_thresholds_survived_the_translation():
    """The figures are the part of the corpus a reader acts on. Enumerated here
    rather than recomputed, so a silent edit to any one of them fails."""
    want = {
        "hba1c": {"6.5", "5.7", "6.4"},
        "glucose": {"126", "200", "100", "125"},
        "prediabetes": {"100", "125", "140", "199", "5.7", "6.4"},
        "screening_criteria": {"35", "23", "25"},
        "risk_factors": {"130/80", "35", "250"},
        "prevention": {"5", "7", "58"},
    }
    for topic_id, numbers in want.items():
        answer = next(t["answer"] for t in CORPUS["topics"] if t["id"] == topic_id)
        for n in numbers:
            assert n in answer, f"{topic_id} lost {n}"
