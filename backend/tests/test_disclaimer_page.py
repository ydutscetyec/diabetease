"""The disclaimer moved off the landing footer onto its own page.

The footer still carries the core statement, so test_landing_sections.py's
footer guard is unchanged. What these hold is the half that moved: it has to
exist somewhere reachable, not just be gone.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "frontend"
HTML = (ROOT / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")


def _view() -> str:
    """The section's markup with runs of whitespace collapsed, so an assertion
    about a sentence does not depend on where the source happens to wrap."""
    i = HTML.index('id="v-disclaimer"')
    return re.sub(r"\s+", " ", HTML[i: HTML.index("</section>", i)])


def test_the_page_exists():
    assert 'id="v-disclaimer"' in HTML


def test_the_router_knows_the_route():
    """A view the router has never heard of falls back to the dashboard."""
    ids = JS[JS.index("var VIEW_IDS = ["):]
    ids = ids[: ids.index("];")]
    assert '"disclaimer"' in ids
    crumbs = JS[JS.index("var CRUMBS = {"):]
    crumbs = crumbs[: crumbs.index("};")]
    assert "disclaimer:" in crumbs, "no breadcrumb, so the page title would be the raw id"


@pytest.mark.parametrize("needle,why", [
    ("does not diagnose", "the core statement"),
    ("not clinically validated", "the core statement"),
    ("No university, government agency or medical body endorses it",
     "the endorsement disclaimer moved here from the footer"),
    ("911", "the emergency route"),
    ("Libertad National High", "who made it"),
    ("Standards of Care", "where the thresholds come from"),
    ("Data Privacy Act of 2012", "RA 10173 notice to data subjects"),
])
def test_the_page_carries_what_moved_off_the_footer(needle, why):
    assert needle in _view(), f"{needle!r} is on no page at all now: {why}"


def test_the_footer_links_to_it():
    """Text nobody can reach is text that was removed."""
    foot = HTML[HTML.index('class="sitefoot"'):]
    assert 'href="#disclaimer"' in foot


def test_the_footer_no_longer_repeats_the_whole_thing():
    """The point of the move: the landing page carries the statement, not the
    full text. If this fails the footer has grown back."""
    foot = HTML[HTML.index('class="sitefoot-base"'):]
    assert "Data Privacy Act" not in foot
    assert "Libertad National High" not in foot
