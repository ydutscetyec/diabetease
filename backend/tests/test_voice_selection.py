"""Candie speaks Taglish, so she must not be read aloud in an American accent.

The selector filtered the device's voice list to /^en/ before ranking, which
discarded fil-PH and tl-PH outright. On a phone with a Filipino voice
installed, Candie still spoke through "Zira" or "Samantha" -- the words were
Taglish and the accent was not.

Voice.choose is pure, so the real function is lifted out of app.js and run in
node against the voice lists Windows, Android and macOS actually ship. The
suite has no browser dependency and this does not add one. Lifting the source
rather than restating the logic is the point: a copy here would keep passing
after app.js changed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP_JS = ROOT / "frontend" / "assets" / "app.js"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is needed to run the ranking"
)


def _extract(name: str) -> str:
    """Lift `name: function (...) { ... }` out of app.js by brace matching.

    Counting braces rather than regex-matching: the body contains regex
    literals with braces in them, and a lazy match stopped at the first one.
    """
    src = APP_JS.read_text(encoding="utf-8")
    start = src.index(f"{name}: function (")
    open_brace = src.index("{", src.index(")", start))
    depth, i, in_re = 0, open_brace, False
    while i < len(src):
        c = src[i]
        if in_re:
            if c == "\\":
                i += 2
                continue
            if c == "/":
                in_re = False
        elif c == "/" and src[i - 1] in "(=,| " and src[i + 1] not in "/*":
            in_re = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return src[open_brace : i + 1]
        i += 1
    raise AssertionError(f"could not brace-match {name} in app.js")


def choose(voices):
    """Run the real Voice.choose over a voice list and return the pick."""
    body = _extract("choose")
    harness = (
        "const choose = function (voices) " + body + ";\n"
        "const input = JSON.parse(process.argv[1]);\n"
        "const v = choose(input);\n"
        "process.stdout.write(JSON.stringify("
        "v ? {name: v.name, lang: v.lang} : null));\n"
    )
    out = subprocess.run(
        ["node", "-e", harness, json.dumps(voices)],
        capture_output=True, text=True, timeout=30,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def V(name, lang, local=True):
    return {"name": name, "lang": lang, "localService": local}


ANDROID_PH = [
    V("Google US English", "en-US"),
    V("Google UK English Female", "en-GB"),
    V("Filipino Philippines", "fil-PH"),
]
WINDOWS_PH = [
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft David - English (United States)", "en-US"),
    V("Microsoft Angelo - Filipino (Philippines)", "fil-PH"),
]
MACOS_PH = [V("Samantha", "en-US"), V("Alex", "en-US"), V("Angelo", "fil-PH")]
TL_LEGACY = [V("Google US English", "en-US"), V("Tagalog", "tl-PH")]
UNDERSCORE = [V("Google US English", "en-US"), V("Filipino", "fil_PH")]
EN_PH_ONLY = [
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft James - English (Philippines)", "en-PH"),
    V("Microsoft Rosa - English (Philippines)", "en-PH"),
]
NO_PH = [
    V("Microsoft David - English (United States)", "en-US"),
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft Andrew Online (Natural) - English (United States)", "en-US"),
]


@pytest.mark.parametrize(
    "voices,label",
    [(ANDROID_PH, "android"), (WINDOWS_PH, "windows"), (MACOS_PH, "macos"),
     (TL_LEGACY, "tl-PH legacy tag"), (UNDERSCORE, "fil_PH underscore tag")],
)
def test_a_filipino_voice_wins_whenever_the_device_has_one(voices, label):
    picked = choose(voices)
    assert picked is not None, label
    tag = picked["lang"].replace("_", "-").lower()
    assert tag.startswith(("fil", "tl")), f"{label}: picked {picked}"


def test_a_filipino_voice_beats_the_female_english_preference():
    """Zira scores +15 for being female, Angelo -15 for being male. The locale
    pool has to be chosen before that ranking runs, or the American wins."""
    assert choose(WINDOWS_PH)["name"] == "Microsoft Angelo - Filipino (Philippines)"


def test_philippine_english_is_next_when_no_filipino_voice_exists():
    assert choose(EN_PH_ONLY)["lang"].lower() == "en-ph"


def test_it_still_returns_a_voice_when_nothing_philippine_is_installed():
    """Most machines are this case. Falling back is right; falling silent is
    not, and the female preference still applies inside the fallback pool."""
    picked = choose(NO_PH)
    assert picked is not None
    assert "Zira" in picked["name"], picked


def test_an_empty_voice_list_yields_no_voice():
    assert choose([]) is None


def test_a_device_with_no_english_voices_at_all_still_speaks():
    assert choose([V("Kyoko", "ja-JP"), V("Luciana", "pt-BR")]) is not None


def test_the_filipino_pool_is_built_before_the_english_one():
    """Guards the specific line that caused this. Pool order carries the whole
    behaviour, and a reinstated /^en/ filter ahead of it would be invisible in
    a computed-value check."""
    body = _extract("choose")
    assert body.index("fil|tl") < body.index("/^en/i"), (
        "the English pool is being built before the Filipino one"
    )


def test_the_spoken_confirmation_is_in_candies_register():
    """The one sentence Candie speaks that is not from the reviewed corpus, so
    it is the one that silently stays English."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "Voice is on. I will read my answers aloud." not in src
    assert "Bukas na po ang boses ko" in src
