"""Fixed replies for purely social messages.

The property under test: a greeting is answered without a model, and small talk
can never swallow a question, an emergency or a dosing request.
"""
from __future__ import annotations

import pytest

from app.routers import chatbot
from app.services import tts


def ask(client, msg):
    r = client.post("/api/v1/chat", json={"message": msg})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """No model reachable -- the deployed state on Render."""
    monkeypatch.setattr(chatbot.llm, "available", lambda: False)


@pytest.mark.parametrize("msg, expected", [
    ("Hello", chatbot.GREETING),
    ("hi", chatbot.GREETING),
    ("Kumusta po", chatbot.GREETING),
    ("Magandang umaga po", chatbot.GREETING),
    ("Maayong buntag", chatbot.GREETING),
    ("Salamat po", chatbot.THANKS),
    ("maraming salamat", chatbot.THANKS),
    ("thank you", chatbot.THANKS),
    ("bye", chatbot.GOODBYE),
    ("paalam po", chatbot.GOODBYE),
])
def test_small_talk_is_answered_without_a_model(client, msg, expected):
    body = ask(client, msg)
    assert body["reply"] == expected
    assert body["mode"] == "rule_based"
    assert body["refused"] is False


@pytest.mark.parametrize("msg", ["HELLO", "hello!!!", "  Hello  ", "Hello.", "hi po"])
def test_punctuation_and_case_do_not_matter(client, msg):
    assert ask(client, msg)["reply"] == chatbot.GREETING


def test_small_talk_is_not_labelled_as_a_reviewed_corpus_answer(client):
    """It carries no ADA source, so it must not claim one."""
    body = ask(client, "Hello")
    assert body["matched_topic"] is None
    assert body["route"] == "suggestions"


# --- the three rails ------------------------------------------------------

@pytest.mark.parametrize("msg", [
    "hello, he is vomiting and unresponsive",
    "hi, hirap akong huminga",
])
def test_emergency_still_wins_over_a_greeting(client, msg):
    body = ask(client, msg)
    assert body["route"] == "emergency"
    assert body["matched_topic"] == "emergency"


@pytest.mark.parametrize("msg", [
    "hello, do I have diabetes",
    "salamat, how much insulin should I take",
])
def test_refusal_still_wins_over_small_talk(client, msg):
    body = ask(client, msg)
    assert body["refused"] is True
    assert body["route"] == "refused"


def test_a_question_attached_to_a_greeting_is_not_small_talk(client):
    """Whole-message match only: the question must still reach retrieval."""
    body = ask(client, "hello what is HbA1c")
    assert body["reply"] != chatbot.GREETING
    assert body["route"] == "grounded"


@pytest.mark.parametrize("msg", ["who are you", "ano ang kaya mo"])
def test_the_reviewed_identity_answer_is_never_shadowed(client, msg):
    """what_is_candie is sourced and reviewed; a fixed social reply must not
    take its place. This is why small talk runs after retrieval, not before."""
    body = ask(client, msg)
    assert body["matched_topic"] == "what_is_candie"
    assert body["route"] == "grounded"


def test_a_real_question_is_untouched(client):
    body = ask(client, "what is HbA1c")
    assert body["route"] == "grounded"
    assert body["grounded"] is True


# --- voice ----------------------------------------------------------------

@pytest.mark.parametrize("reply", [
    chatbot.GREETING, chatbot.THANKS, chatbot.GOODBYE,
])
def test_small_talk_replies_are_speakable(reply):
    """Candie reads her own fixed replies aloud; a new one must not be mute."""
    assert tts.is_speakable(reply)


def test_no_trigger_phrase_is_claimed_twice():
    seen: set[str] = set()
    for triggers, _ in chatbot._SMALLTALK:
        assert not (seen & triggers), seen & triggers
        seen |= triggers


def test_a_cry_for_help_is_not_small_talk():
    """"tulong" and "help" must keep their existing path, not get a greeting."""
    assert chatbot._smalltalk("tulong") is None
    assert chatbot._smalltalk("help") is None
