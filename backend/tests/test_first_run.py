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


def test_boot_gates_every_view_not_just_the_hashless_one():
    """A gate with the rail and top bar still on screen is one you walk
    around: the menu sat one tap from the dashboard."""
    boot = JS[JS.index("var gated ="):][:400]
    assert "var gated = !Gate.passed();" in boot, "the gate condition is wrong"
    assert "Gate.engage(" in boot


def test_the_gate_cannot_be_stepped_around_with_the_hash():
    """Typing #dashboard, or pressing back, must not get past it."""
    router = JS[JS.index('window.addEventListener("hashchange"'):][:600]
    assert "Gate.isEngaged()" in router, "the router does not consult the gate"
    assert 'location.replace("#account")' in router, (
        "use replace, not assign: assign leaves a history entry to go back to"
    )


def test_a_deep_link_is_remembered_and_restored_after_the_gate():
    """Someone following a link to the map still came for the map. Gating it
    is right; losing it is not."""
    gate = _gate()
    assert "intended" in gate, "the intended destination is not kept"
    engage = gate[gate.index("engage: function"):]
    assert 'intended !== "account"' in engage, (
        "the sign-in screen itself must not become the destination"
    )
    release = gate[gate.index("release: function"):]
    assert "this.intended || fallback" in release, (
        "release must prefer where they were heading"
    )


def test_onboarding_does_not_open_over_the_sign_in_screen():
    """Two first-run surfaces stacked is worse than either alone."""
    boot = JS[JS.index("var gated ="):][:800]
    cond = boot[boot.index("if (Onboard.shouldShow()"):]
    cond = cond[: cond.index("}")]
    assert "!gated" in cond, "onboarding must wait until the gate is passed"


def test_continuing_as_a_guest_releases_the_gate_and_starts_onboarding():
    handler = JS[JS.index('$("guestBtn").addEventListener'):][:420]
    assert 'Gate.release("dashboard")' in handler, "guests would stay gated"
    assert "Onboard.open(0)" in handler, "the guest never gets the tour otherwise"


def test_signing_in_releases_the_gate():
    submit = JS[JS.index('$("authForm").addEventListener("submit"'):][:1500]
    success = submit[submit.index("Auth.set(b.token"):]
    assert "Gate.release(" in success[:400] or "Gate.markPassed()" in success[:400], (
        "a signed-in visitor would stay on the sign-in screen"
    )


CSS = (Path(__file__).resolve().parents[2] / "frontend" / "assets" / "styles.css").read_text(
    encoding="utf-8"
)


def test_the_gated_page_hides_every_way_out():
    """The screenshot that prompted this: the sign-in screen with the rail,
    the top bar and the chat button all still on it."""
    block = CSS[CSS.index('gated first run'):]
    for selector in (".rail", ".topbar", ".chatfab", ".sitefoot"):
        assert f':root[data-gate="on"] {selector}' in block, f"{selector} is still reachable"
    assert ':root[data-gate="on"] .account-cols > :not(.auth-screen)' in block, (
        "the role table is not part of signing in"
    )
    assert ':root[data-gate="on"] #v-account > :not(.account-cols)' in block, (
        "the admin panel is not part of signing in"
    )
