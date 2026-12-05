"""A new visitor meets the sign-in screen first.

They can sign in or continue as a guest -- nothing here except the staff tools
needs an account -- and either choice is remembered so the gate appears once.
A link pointing at a particular view is honoured, because that person came for
it.

The suite has no browser, so these read the source. The four behaviours were
checked in a real browser when written: first open lands on v-account with no
onboarding overlay, guest goes to v-dashboard and then onboarding, a revisit
goes straight to v-dashboard, and a deep link to #centers in a fresh profile
opens v-centers.
"""
from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "frontend" / "assets" / "app.js").read_text(
    encoding="utf-8"
)


def _gate() -> str:
    start = JS.index("var Gate = {")
    return JS[start : JS.index("};", start)]


def test_the_gate_exists_and_remembers_the_choice():
    gate = _gate()
    assert "diabetease.entered" in gate, "no storage key: the gate would reappear every visit"
    assert "markPassed" in gate and "passed" in gate


def test_a_signed_in_visitor_is_never_gated():
    assert "if (Auth.token) return true;" in _gate()


def test_storage_failure_lets_the_visitor_through():
    """Private browsing can throw on localStorage. Failing closed would lock
    someone out of a screening tool over a storage quirk."""
    gate = _gate()
    assert re.search(r"catch\s*\(e\)\s*\{\s*return true;\s*\}", gate), (
        "the gate must fail open"
    )


def test_boot_sends_a_new_visitor_to_the_sign_in_screen():
    boot = JS[JS.index("var gated ="):][:400]
    assert '!location.hash && !Gate.passed()' in boot, "the gate condition is wrong"
    assert 'location.hash = "#account"' in boot


def test_a_deep_link_is_honoured_over_the_gate():
    """Someone following a link to the map came for the map."""
    boot = JS[JS.index("var gated ="):][:200]
    assert "!location.hash" in boot, "a hash must disable the gate"


def test_onboarding_does_not_open_over_the_sign_in_screen():
    """Two first-run surfaces stacked is worse than either alone."""
    boot = JS[JS.index("var gated ="):][:800]
    cond = boot[boot.index("if (Onboard.shouldShow()"):]
    cond = cond[: cond.index("}")]
    assert "!gated" in cond, "onboarding must wait until the gate is passed"


def test_continuing_as_a_guest_passes_the_gate_and_starts_onboarding():
    handler = JS[JS.index('$("guestBtn").addEventListener'):][:420]
    assert "Gate.markPassed()" in handler, "guests would be gated again next visit"
    assert 'location.hash = "#dashboard"' in handler
    assert "Onboard.open(0)" in handler, "the guest never gets the tour otherwise"


def test_signing_in_passes_the_gate():
    submit = JS[JS.index('$("authForm").addEventListener("submit"'):][:1400]
    success = submit[submit.index("Auth.set(b.token"):]
    assert "Gate.markPassed()" in success[:300], (
        "a signed-in visitor who signs out would meet the gate again"
    )
