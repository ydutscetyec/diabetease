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


# --------------------------------------------------------------- pronunciation

def say(text):
    """Run the real Voice.speechText over a string."""
    body = _extract("speechText")
    harness = (
        "const speechText = function (text) " + body + ";\n"
        "process.stdout.write(speechText(JSON.parse(process.argv[1])));\n"
    )
    out = subprocess.run(["node", "-e", harness, json.dumps(text)],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.mark.parametrize(
    "written,spoken_contains,not_spoken",
    [
        # The two that gave the game away: camel-caps and all-caps are spelled
        # out letter by letter by every engine tested.
        ("Ang DiabetEASE server", "Diabet Ease", "DiabetEASE"),
        ("ang YAKAP (Konsulta)", "Yakap", "YAKAP"),
        # "m g slash d L"
        ("126 mg/dL pataas", "milligrams per deciliter", "mg/dL"),
        # "130 slash 80"
        ("blood pressure na 130/80 pataas", "130 over 80", "130/80"),
        ("ISO/IEC 25010", "ISO IEC 25010", "ISO/IEC"),
        ("Ang HbA1c po ay average", "H B A 1 C", "HbA1c"),
        ("sakop po ng PhilHealth", "Phil Health", "PhilHealth"),
        ("Lake Sebu, T'boli, Banga", "Tboli", "T'boli"),
        ("2-hour value na 140", "2 hour value", "2-hour"),
    ],
)
def test_terms_that_an_engine_would_spell_are_made_pronounceable(
    written, spoken_contains, not_spoken
):
    spoken = say(written)
    assert spoken_contains in spoken, spoken
    assert not_spoken not in spoken, spoken


def test_an_em_dash_becomes_a_pause_not_the_word_dash():
    spoken = say("Emergency po iyon — pumunta na kayo")
    assert "—" not in spoken
    assert "iyon, pumunta" in spoken, spoken


@pytest.mark.parametrize("term", ["ADA", "BMI", "HDL"])
def test_real_initialisms_are_left_alone(term):
    """Spelling these out IS the pronunciation. Rewriting them would be the
    same error in the other direction."""
    assert term in say(f"ang {term} po ay")


def test_numbers_and_decimals_survive():
    """The figures are the part a listener acts on."""
    spoken = say("fasting glucose na 100 hanggang 125 mg/dL, o HbA1c na 5.7 "
                 "hanggang 6.4 percent, at 130/80")
    for n in ("100", "125", "5.7", "6.4", "130", "80"):
        assert n in spoken, f"{n} lost: {spoken}"


def test_markdown_characters_are_still_stripped():
    assert "*" not in say("ang **blood sugar** po")


def test_every_corpus_answer_is_speakable():
    """No answer may reach the engine still carrying a slash-unit, an em dash
    or a camel-cap term. Runs over the real corpus, so a new answer written in
    the old style fails here rather than on someone's phone."""
    corpus = json.loads(
        (ROOT / "backend" / "app" / "data" / "faq.json").read_text(encoding="utf-8")
    )
    bad = []
    for t in corpus["topics"]:
        spoken = say(t["answer"])
        for token in ("—", "mg/dL", "HbA1c", "DiabetEASE", "YAKAP", "ISO/IEC", "T'boli"):
            if token in spoken:
                bad.append(f"{t['id']}: {token}")
    assert not bad, bad


# ------------------------------------------------- fallback tiers

SPANISH_ONLY = [
    V("Microsoft David - English (United States)", "en-US"),
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft Helena - Spanish (Spain)", "es-ES"),
    V("Microsoft Sabina - Spanish (Mexico)", "es-MX"),
]
PH_AND_SPANISH = [
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft Helena - Spanish (Spain)", "es-ES"),
    V("Microsoft Rosa - English (Philippines)", "en-PH"),
]
ALL_FOUR = [
    V("Microsoft Zira - English (United States)", "en-US"),
    V("Microsoft Helena - Spanish (Spain)", "es-ES"),
    V("Microsoft Rosa - English (Philippines)", "en-PH"),
    V("Microsoft Angelo - Filipino (Philippines)", "fil-PH"),
]


def test_spanish_beats_english_when_there_is_no_filipino_or_ph_english():
    """Filipino orthography is Spanish-derived -- the same five pure vowels,
    largely the same consonants -- so a Spanish engine produces close to the
    right sounds for Tagalog. An English one applies English spelling rules to
    words that do not follow them, which is what "she spells it out" is."""
    assert choose(SPANISH_ONLY)["lang"].lower().startswith("es")


def test_philippine_english_beats_spanish():
    """A Filipino speaker's vowels, and it still says the English clinical
    terms correctly. The corpus is Taglish, so that matters."""
    assert choose(PH_AND_SPANISH)["lang"].lower() == "en-ph"


def test_the_full_preference_order_holds():
    assert choose(ALL_FOUR)["lang"].lower() == "fil-ph"
    assert choose([v for v in ALL_FOUR if v["lang"] != "fil-PH"])["lang"].lower() == "en-ph"
    assert choose([v for v in ALL_FOUR
                   if v["lang"] not in ("fil-PH", "en-PH")])["lang"].lower().startswith("es")


def test_english_is_still_used_when_it_is_all_there_is():
    assert choose(NO_PH)["lang"].lower().startswith("en")


# ------------------------------------------------- the honest note

def test_the_app_tells_the_reader_when_no_filipino_voice_exists():
    """Silently sounding wrong reads as a broken app. The note names the fix."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "noteVoiceTier" in js
    note = js[js.index("noteVoiceTier: function"):]
    note = note[: note.index("send: function")]
    assert 'tier === "filipino"' in note, "it must stay quiet when the voice is right"
    assert "Text-to-speech" in note, "the note must say how to fix it"
    for tier in ("ph-english", "spanish"):
        assert tier in note, f"no message for the {tier} fallback"
    assert "voiceTierNoted" in note, "the note must not repeat every time"


def test_the_voice_toggle_actually_calls_the_note():
    """Defining it is not the same as running it. A mutation that deleted the
    call passed every other test in this file."""
    js = APP_JS.read_text(encoding="utf-8")
    toggle = js[js.index('var vbtn = $("chatVoice");'):][:900]
    assert "Chat.noteVoiceTier()" in toggle, (
        "turning the voice on must check which tier was picked"
    )
