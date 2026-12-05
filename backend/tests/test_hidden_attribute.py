"""The `hidden` attribute has to actually hide things.

The browser's own rule for [hidden] is display:none at specificity (0,0,0), so
any author rule that sets display outranks it. This stylesheet has
`.btn{display:inline-flex}`, which meant every button carrying `hidden` stayed
on screen -- "Sign out" was offered to signed-out visitors, and "Delete my
account and data" to people with no account.

Nothing caught it because the cascade was working exactly as specified. The
app set .hidden = true in JavaScript, the attribute appeared in the DOM, and
the element rendered anyway.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "frontend"
CSS = (ROOT / "assets" / "styles.css").read_text(encoding="utf-8")
HTML = (ROOT / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")

GLOBAL_RULE = re.compile(r"(?<![\w.#\[-])\[hidden\]\s*\{[^}]*display\s*:\s*none\s*!important")


def test_a_global_hidden_rule_outranks_every_display_rule():
    assert GLOBAL_RULE.search(CSS), (
        "no unscoped [hidden]{display:none !important} rule: any class that sets "
        "display will keep hidden elements on screen"
    )


def test_the_rule_is_not_scoped_to_one_component():
    """`.onboard[hidden]` already existed and fixed exactly one overlay. The
    point of the global rule is that nobody has to remember to add the next
    one."""
    m = GLOBAL_RULE.search(CSS)
    assert m, "rule missing"
    head = re.sub(r"/\*.*?\*/", "", CSS[: m.start()], flags=re.S)
    before = head.rsplit("}", 1)[-1].strip()
    assert not before, f"the rule is scoped by {before!r}; it must stand alone"


# Elements the app toggles that must START hidden, with why. An element that
# starts visible and is hidden later (the auth form once you sign in, the map
# card when there is nothing to plot) is not in this list and does not belong
# in it. A new one fails the test below until someone decides which it is.
MUST_START_HIDDEN = {
    "signOutBtn": "offered to signed-out visitors",
    "deleteAccount": "offers to delete an account the visitor does not have",
    "adminPanel": "account management, admin only",
    "authNameField": "only collected when registering",
    "dkaAlert": "an emergency banner, shown only when the answers warrant it",
    "gluWrap": "a follow-up field, shown only once its trigger is answered",
    "locator": "a result panel with nothing in it until a search runs",
    "obField": "an onboarding input, revealed at its own step",
    "scrim": "the modal backdrop",
}
# Visible on load and hidden later. Not a defect, and not a list to grow
# casually: the auth form goes once you sign in, the map card when there is
# nothing to plot, the onboarding overlay shows on a first visit by design.
STARTS_VISIBLE = {
    "authForm", "guestBtn", "guestNote", "authFoot", "leafmap", "mapCard", "onboard",
}


def test_elements_that_must_start_hidden_are_hidden_in_the_markup():
    """Otherwise they flash on load, before the first render runs."""
    wrong = []
    for element_id, why in MUST_START_HIDDEN.items():
        m = re.search(rf'<[^>]*\bid="{re.escape(element_id)}"[^>]*>', HTML)
        assert m, f"{element_id} is gone from the markup"
        if " hidden" not in m.group(0):
            wrong.append(f"{element_id} ({why})")
    assert not wrong, f"must start hidden: {wrong}"


def test_every_toggled_element_has_been_classified():
    """Forces the decision rather than letting it be discovered on the site."""
    toggled = {
        e for e in re.findall(r'\$\("([A-Za-z0-9_]+)"\)\.hidden\s*=', JS)
        if re.search(rf'<[^>]*\bid="{re.escape(e)}"', HTML)
    }
    unclassified = toggled - set(MUST_START_HIDDEN) - STARTS_VISIBLE
    assert not unclassified, (
        f"new toggled elements: {sorted(unclassified)}. Add each to "
        f"MUST_START_HIDDEN or STARTS_VISIBLE."
    )


def test_sign_out_is_hidden_in_the_markup():
    """The specific element that was showing. Named on its own so the failure
    says what broke rather than pointing at a list."""
    tag = re.search(r'<[^>]*\bid="signOutBtn"[^>]*>', HTML)
    assert tag, "signOutBtn is gone from the markup"
    assert " hidden" in tag.group(0), "signOutBtn must start hidden"
