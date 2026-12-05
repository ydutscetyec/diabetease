"""The landing page may only promise what the project can deliver.

The reference layout this was built from ends on testimonials, doctor profiles
and blog posts. None of those exist here, and inventing them would put
fabricated evidence inside a research instrument. What replaced them has to
stay real, which is what these tests hold in place.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")
CORPUS = json.loads(
    (ROOT / "backend" / "app" / "data" / "faq.json").read_text(encoding="utf-8")
)


def ask(client, message):
    r = client.post("/api/v1/chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def _dash_topics():
    """The question/topic pairs the landing cards claim, read from app.js."""
    block = JS[JS.index("var DASH_TOPICS = ["):]
    block = block[: block.index("];")]
    return re.findall(r'q:\s*"([^"]+)".*?topic:\s*"([^"]+)"', block, re.S)


def test_the_landing_cards_declare_three_questions():
    pairs = _dash_topics()
    assert len(pairs) == 3, pairs


@pytest.mark.parametrize("question,topic", _dash_topics())
def test_each_landing_card_reaches_the_answer_it_promises(client, question, topic):
    """The cards ask Candie rather than restating an answer, so the only way
    they can lie is by routing somewhere else. Retrieval is keyword-scored and
    shifts whenever keywords change, so this is checked rather than assumed."""
    body = ask(client, question)
    assert body["matched_topic"] == topic, f"{question!r} -> {body['matched_topic']}"
    assert body["grounded"] is True


def test_those_topics_exist_in_the_reviewed_corpus():
    ids = {t["id"] for t in CORPUS["topics"]}
    for _, topic in _dash_topics():
        assert topic in ids, f"{topic} is not a reviewed topic"


# ---------------------------------------------------------------- no invention

FABRICATION = [
    ("testimonial", "patient quotes for a system with no users"),
    ("Testimonials", "patient quotes for a system with no users"),
    ("Meet our Doctors", "DiabetEASE has no clinicians"),
    ("Our Doctors", "DiabetEASE has no clinicians"),
    ("Blog Post", "there is no blog; the corpus is the real version"),
]


@pytest.mark.parametrize("needle,why", FABRICATION)
def test_the_landing_page_invents_nothing(needle, why):
    assert needle not in HTML, f"{needle!r}: {why}"


def test_the_footer_states_what_the_system_is_not():
    """A screening tool that does not say this plainly is the failure mode the
    whole project is built to avoid."""
    foot = HTML[HTML.index('class="sitefoot"'):]
    assert "Not a medical device" in foot
    assert "does not diagnose" in foot
    assert "not clinically validated" in foot
    assert "911" in foot, "no emergency route in the footer"


def test_the_claims_list_keeps_both_halves():
    """"What this does" without "what it does not" is marketing."""
    assert "What this does" in HTML
    assert "What it does not do" in HTML
    does_not = HTML[HTML.index("What it does not do"):][:900]
    for promise in ("Diagnose", "risk score", "treatment"):
        assert promise in does_not, f"{promise} dropped from the limits list"


def test_the_find_band_reuses_the_real_facility_filter():
    """A second search that queried something else would drift from the map it
    sends people to."""
    assert 'id="findForm"' in HTML and 'id="findMuni"' in HTML
    handler = JS[JS.index('$("findForm").addEventListener'):][:420]
    assert '$("fMuni").value' in handler, "the band must drive the centres filter"
    assert "renderFacilities()" in handler


def test_the_philhealth_band_matches_the_reviewed_answer():
    """The band restates a corpus answer, so the facts in it must be the ones
    that were reviewed -- not a looser marketing version."""
    band = HTML[HTML.index('class="promo"'):]
    band = " ".join(band[: band.index("</section>")].split())   # markup wraps lines
    answer = next(t["answer"] for t in CORPUS["topics"] if t["id"] == "philhealth")
    for fact in ("YAKAP", "Konsulta", "2025", "fasting blood sugar",
                 "glucose tolerance test", "HbA1c"):
        assert fact in band, f"{fact} missing from the band"
        assert fact in answer, f"{fact} is not in the reviewed answer"
    assert "free" not in band.lower(), "the band must not promise the tests are free"


# ------------------------------------------------- class collisions

CSS = (ROOT / "frontend" / "assets" / "styles.css").read_text(encoding="utf-8")

def _landing_classes():
    """Every class used in the landing sections, read from the markup.

    Derived rather than listed: a hardcoded list goes stale the moment someone
    renames a class, which is exactly the mistake this guards against.
    """
    start = HTML.index('class="findband"')
    end = HTML.index('id="dashTopics"')
    classes = set()
    for attr in re.findall(r'class="([^"]+)"', HTML[start:end]):
        classes.update(attr.split())
    return sorted(classes)


# Classes that are legitimately display:none somewhere and are not the
# landing page's to own. Each needs a reason.
ALLOWED_HIDDEN = {
    "eyebrow": ":empty only, so an unused eyebrow collapses",
}


@pytest.mark.parametrize("cls", _landing_classes())
def test_no_landing_class_is_hidden_by_an_existing_rule(cls):
    """The bug this catches: the step cards were given class "step", which the
    assessment wizard already owns and sets to display:none for every inactive
    step. The markup was right, the CSS was right, and the section rendered as
    a heading with nothing under it.

    A computed-style check would need a browser and the suite has none.
    Scanning declarations finds the same thing, because the collision always
    shows up as a display:none somebody else wrote.
    """
    if cls in ALLOWED_HIDDEN:
        pytest.skip(ALLOWED_HIDDEN[cls])
    offenders = []
    for m in re.finditer(r"([^{}]+)\{([^}]*)\}", CSS):
        selector, body = m.group(1).strip(), m.group(2)
        if not re.search(rf"\.{re.escape(cls)}(?![\w-])", selector):
            continue
        if re.search(r"display\s*:\s*none", body):
            offenders.append(" ".join(selector.split())[-90:])
    assert not offenders, (
        f".{cls} is set to display:none by: {offenders}. Either the class "
        f"collides with an existing component or that rule is wrong."
    )


def test_the_three_how_it_works_cards_are_in_the_markup():
    assert HTML.count('class="card howstep"') == 3, "the numbered steps are missing"


# Utility classes the whole app shares on purpose. Anything in the landing
# markup that is NOT one of these is the landing page's own, and reusing a
# name another component already owns is what the test below catches.
SHARED_UTILITIES = {
    "card", "card-head", "grid", "g2", "g3", "g4", "btn", "btn-sm", "btn-primary",
    "btn-ghost", "btn-light", "eyebrow", "section-label", "textlink", "spacer",
    "tag", "note", "sr-only", "hint", "field", "fl",
}


def test_no_landing_class_reuses_a_name_another_component_owns():
    """The bug this catches, and the display:none test above did not.

    The step cards were first written as `class="grid g3 steps"` holding
    `class="card step"`. Both names were already taken -- `.steps` is the
    assessment progress bar, a 2px-gap flex row with list styling -- and the
    section rendered at zero height. No rule said display:none, so scanning
    for that found nothing; the collision was the whole mechanism.

    Checking reuse directly catches it whatever the other component's CSS
    happens to do.
    """
    start = HTML.index('class="findband"')
    end = HTML.index('id="dashTopics"')
    inside, outside = HTML[start:end], HTML[:start] + HTML[end:]

    own = set()
    for attr in re.findall(r'class="([^"]+)"', inside):
        own.update(attr.split())
    own -= SHARED_UTILITIES

    elsewhere = set()
    for attr in re.findall(r'class="([^"]+)"', outside):
        elsewhere.update(attr.split())

    clash = sorted(own & elsewhere)
    assert not clash, (
        f"landing classes also used by other components: {clash}. Rename them, "
        f"or add them to SHARED_UTILITIES if the sharing is deliberate."
    )
