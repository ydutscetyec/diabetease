"""Submitting an assessment has to survive a host that sleeps when idle.

A patient filled in all five steps and got "Could not reach the DiabetEASE
server. Confirm it is running on the expected address." -- while the header
still read "Connected". The server was fine. Three separate faults:

  * the free tier sleeps after a quiet spell and takes 30-60s to answer its
    first request, against a 20s client timeout
  * the connection pill was set at page load and never re-checked, so it kept
    saying Connected while the page said the opposite
  * the failure text was written for whoever runs the backend, and a patient
    cannot act on "confirm it is running on the expected address"

The suite has no browser, so these read the source. The flow itself was
exercised in one: five steps through to a result, then again with the server
killed mid-flow to confirm the new copy and the pill flipping to offline.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "frontend" / "assets" / "app.js").read_text(
    encoding="utf-8"
)


def _describe() -> str:
    """The describe() body with comments stripped.

    Without stripping, a comment explaining why the old developer-facing
    wording was wrong made the test fail on the wording it had just removed.
    What matters is the strings a reader is shown.
    """
    body = JS[JS.index("describe: function"):]
    body = body[: body.index("\n    }")]
    return re.sub(r"//[^\n]*", "", body)


def _submit() -> str:
    start = JS.index("function submitAssessment()")
    return JS[start : start + 2600]


def test_the_server_is_woken_before_the_submission():
    """So the cold start is spent on a throwaway GET, not on the one request
    carrying the patient's answers."""
    body = _submit()
    assert 'Api.call("/health"' in body, "nothing wakes the host before submitting"
    warm = re.search(r'Api\.call\("/health",\s*\{\},\s*(\d+)\)', body)
    assert warm, "the warm-up call has no explicit timeout"
    assert int(warm.group(1)) >= 45000, (
        f"a cold start can take 30-60s; {warm.group(1)}ms is not enough"
    )


def test_the_submission_itself_allows_for_a_slow_host():
    body = _submit()
    post = re.search(r'Api\.call\("/api/v1/assessments",[^;]*?,\s*(\d+)\)', body, re.S)
    assert post, "the submission uses the default timeout"
    assert int(post.group(1)) >= 30000, f"{post.group(1)}ms is too short"


def test_the_submission_is_not_retried_automatically():
    """With storage enabled a blind retry files the assessment twice. Waking
    the host first is the safe way to avoid the cold-start failure."""
    body = _submit()
    assert "deliberately not" in body or "not automatic" in body, (
        "the no-retry decision should be recorded where someone would add one"
    )


def test_a_failed_submission_rechecks_the_connection_pill():
    """The pill said Connected on the same screen that said it could not
    reach the server. One of them was stale."""
    catch = JS[JS.index("renderResultError(err);"):][:400]
    assert "pingHealth()" in catch, "the pill is never re-checked after a failure"


def test_the_failure_text_is_written_for_a_patient():
    describe = _describe()
    assert "expected address" not in describe, (
        "developer instructions in front of a patient"
    )
    assert "nothing you entered was lost" in describe.lower(), (
        "the one thing a patient needs to know is that their answers survived"
    )
    assert "waking up" in describe or "starting up" in describe, (
        "a sleeping host is the likeliest cause and should be named"
    )


def test_being_offline_is_reported_as_being_offline():
    describe = _describe()
    assert "navigator.onLine" in describe, (
        "a device with no connection is told the server is at fault"
    )


def test_a_timeout_is_not_described_as_the_server_being_down():
    describe = _describe()
    assert "TimeoutError" in describe, (
        "some in-app browsers raise TimeoutError rather than AbortError, and "
        "it would fall through to the generic unreachable message"
    )


def test_the_reassurance_is_not_printed_twice():
    """Both the describe() text and the error panel carried it."""
    render = JS[JS.index("function renderResultError"):][:1400]
    assert 'indexOf("nothing you entered was lost")' in render, (
        "the panel must not repeat what describe() already said"
    )


def test_a_display_failure_is_not_reported_as_a_network_failure():
    """Everything after the reply arrives -- history, rendering -- used to sit
    in the same promise chain as the request, so a TypeError in rendering
    surfaced as "the connection dropped". Two screenshots were diagnosed by
    guesswork because of it."""
    body = _submit()
    # the assignment specifically: the word also appears in the catch below,
    # so a looser check passed with the marking removed
    assert re.search(r"\.displayFailure\s*=\s*true", body), (
        "render errors are not marked, so they are indistinguishable again"
    )
    assert "try {" in body and "catch (e)" in body, (
        "the local work after the reply must be wrapped separately"
    )
    describe = _describe()
    assert "displayFailure" in describe, "describe() does not know about the case"
    assert "could not display it" in describe


def test_a_display_failure_does_not_blame_the_connection_pill():
    """The server answered. Re-pinging health and flipping to offline would
    tell the reader the opposite of what happened."""
    catch = JS[JS.index("renderResultError(err);"):][:400]
    assert "!err.displayFailure" in catch, (
        "a rendering bug would mark the backend offline"
    )


def test_the_panel_shows_the_underlying_error():
    """Without this, every failure looks identical in a screenshot."""
    render = JS[JS.index("function renderResultError"):][:1400]
    assert "Technical detail" in render
    assert "err.name" in render and "err.message" in render
    assert "console.error" in render, "nothing lands in the console for a developer"


def test_the_model_field_is_read_defensively():
    """body.model.available threw if the field were ever absent, and the
    thrown TypeError was then reported as a connection problem."""
    body = _submit()
    assert "body.model || {}" in body, "an absent model field would throw"
