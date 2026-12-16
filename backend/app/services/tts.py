"""Candie's voice, spoken by a Gemini TTS model.

The browser's own speech engine reads Taglish badly unless the device happens
to have a Filipino voice, which most do not. A hosted model gives the same
voice to everyone.

Three constraints shape this module.

*The key stays on the server.* A browser-side call would publish the API key
to anyone who opens the network tab, so the page asks this service and never
Google.

*Only Candie's own reviewed words are sent.* The endpoint refuses any text
that is not already in the corpus, the fixed replies or the greeting. A
patient's question, their answers, and anything a facility record contains
never leave the server. That is a privacy boundary, not a performance one,
so it is enforced here rather than trusted to the page.

*It is optional.* With no key configured the service reports itself
unavailable and the page falls back to the browser voice. Nothing breaks.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import struct
import threading
import time
from pathlib import Path

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# What the model returns: raw little-endian signed 16-bit PCM, mono, 24 kHz.
# A browser will not play that without a RIFF header in front of it.
SAMPLE_RATE = 24_000
CHANNELS = 1
SAMPLE_WIDTH = 2

# Bounded so a long session cannot grow it without limit. Keyed by the exact
# request, so re-reading the same answer costs nothing the second time.
_CACHE: dict[str, bytes] = {}
_CACHE_MAX = 64
_LOCK = threading.Lock()

_SPEAKABLE: frozenset[str] | None = None

# Why the last synthesis failed, so a 502 can say something useful. The key
# never appears in it: it travels in a header, and only the upstream status
# and message are kept.
_LAST_ERROR: str | None = None


def last_error() -> str | None:
    return _LAST_ERROR


def _norm(text: str) -> str:
    return " ".join(str(text).split())


def speakable_texts() -> frozenset[str]:
    """Every string Candie is allowed to have spoken aloud.

    The reviewed corpus answers, the fixed replies, and the greeting. Built
    once from the same files the chat router answers from, so a new corpus
    answer is speakable without anyone remembering to add it here.
    """
    global _SPEAKABLE
    if _SPEAKABLE is not None:
        return _SPEAKABLE

    texts: set[str] = set()
    data = Path(__file__).resolve().parents[1] / "data" / "faq.json"
    try:
        corpus = json.loads(data.read_text(encoding="utf-8"))
        for topic in corpus.get("topics", []):
            texts.add(_norm(topic["answer"]))
    except (OSError, ValueError, KeyError):
        log.warning("tts: could not read the corpus; only fixed replies are speakable")

    from ..routers import chatbot as _chat
    for name in ("DISCLAIMER", "REFUSAL", "NO_MATCH", "CLINICAL_DECLINE",
                 "SUGGEST_LEAD", "GREETING", "THANKS", "GOODBYE"):
        value = getattr(_chat, name, None)
        if isinstance(value, str):
            texts.add(_norm(value))

    # The two lines the page itself speaks.
    texts.add(_norm(
        "Kumusta po! Ako si Candie. Matutulungan ko po kayong intindihin ang "
        "screening, makita ang mga serbisyo malapit sa inyo, at makahanap ng "
        "maaasahang impormasyon tungkol sa Type 2 diabetes. Ano po ang gusto "
        "ninyong malaman?"))
    texts.add(_norm(
        "Bukas na po ang boses ko. Babasahin ko po nang malakas ang mga sagot ko."))

    _SPEAKABLE = frozenset(texts)
    return _SPEAKABLE


def is_speakable(text: str) -> bool:
    return _norm(text) in speakable_texts()


def status() -> dict:
    s = get_settings()
    if not s.tts_api_key:
        return {"available": False,
                "detail": "No TTS key configured; the page uses the browser voice."}
    return {
        "available": True,
        "model": _WORKING_MODEL or s.tts_model,
        "voice": s.tts_voice,
        "language": s.tts_language,
        "detail": "Candie's reviewed answers are spoken by a hosted voice. "
                  "Nothing a patient types is sent.",
        "cooling_off_seconds": round(cooling_off()),
        "last_error": _LAST_ERROR,
        "paused_because": _BLOCKED_WHY if cooling_off() > 0 else None,
    }


def wav_from_pcm(pcm: bytes) -> bytes:
    """Wrap raw PCM in a RIFF/WAVE header so a browser will play it."""
    byte_rate = SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH
    block_align = CHANNELS * SAMPLE_WIDTH
    out = io.BytesIO()
    out.write(b"RIFF")
    out.write(struct.pack("<I", 36 + len(pcm)))
    out.write(b"WAVEfmt ")
    out.write(struct.pack("<IHHIIHH", 16, 1, CHANNELS, SAMPLE_RATE,
                          byte_rate, block_align, SAMPLE_WIDTH * 8))
    out.write(b"data")
    out.write(struct.pack("<I", len(pcm)))
    out.write(pcm)
    return out.getvalue()


_WORKING_MODEL: str | None = None

# When to stop asking. A key with no TTS quota answers 429 to every request,
# so without this each reply pays a round trip to Google before falling back
# to the browser voice -- slower for the reader and billed as usage besides.
_BLOCKED_UNTIL: float = 0.0
_BLOCKED_WHY: str = ""
QUOTA_COOLDOWN_S = 15 * 60          # quota windows are minutes, not seconds
TRANSIENT_COOLDOWN_S = 60           # an outage or a timeout


def _cool_off(seconds: float, why: str) -> None:
    global _BLOCKED_UNTIL, _BLOCKED_WHY
    _BLOCKED_UNTIL = time.monotonic() + seconds
    _BLOCKED_WHY = why


def cooling_off() -> float:
    """Seconds left before the hosted voice is tried again; 0 if it is live."""
    return max(0.0, _BLOCKED_UNTIL - time.monotonic())


def _remember_model(model: str) -> None:
    global _WORKING_MODEL
    _WORKING_MODEL = model


def working_model() -> str | None:
    return _WORKING_MODEL


def _is_unknown_model(exc: httpx.HTTPStatusError) -> bool:
    """Only an unknown or unavailable model is worth retrying with another
    code. A rejected key or an exhausted quota fails the same way whichever
    model is named, and walking the list would just bill three failures."""
    if exc.response.status_code not in (400, 404):
        return False
    try:
        msg = str(exc.response.json().get("error", {}).get("message", ""))
    except Exception:                              # noqa: BLE001
        msg = exc.response.text or ""
    low = msg.lower()
    return "not found" in low or "not supported" in low or "unknown" in low


def _call(model: str, body: dict, s) -> bytes:
    r = httpx.post(
        ENDPOINT.format(model=model),
        headers={"x-goog-api-key": s.tts_api_key, "Content-Type": "application/json"},
        json=body, timeout=s.tts_timeout,
    )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    inline = next(p["inlineData"] for p in parts if "inlineData" in p)
    return base64.b64decode(inline["data"])


def _set_error(msg: str | None) -> None:
    global _LAST_ERROR
    _LAST_ERROR = msg
    if msg:
        log.warning("tts: synthesis failed (%s); the page uses the browser voice", msg)


def _cache_key(text: str, s) -> str:
    raw = "\x00".join([_norm(text), s.tts_model, s.tts_voice, s.tts_language, s.tts_style])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def synthesize(text: str) -> bytes | None:
    """Return playable WAV bytes, or None if speech is unavailable.

    None is not an error the caller should surface: the page falls back to the
    browser voice, which is worse but works.
    """
    s = get_settings()
    if not s.tts_api_key or not is_speakable(text):
        return None

    key = _cache_key(text, s)
    with _LOCK:
        hit = _CACHE.get(key)
    if hit is not None:
        return hit                   # cached audio is free, cooldown or not
    if cooling_off() > 0:
        return None

    # The style line steers delivery; the model reads what follows it.
    prompt = f"{s.tts_style}\n\n{_norm(text)}" if s.tts_style else _norm(text)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": s.tts_voice}},
                "languageCode": s.tts_language,
            },
        },
    }
    # Model codes move between previews, and a code that is valid for one key
    # may not be enabled for another. Try the configured one, then the
    # documented fallbacks, and remember whichever answered so the next call
    # goes straight there.
    candidates = [_WORKING_MODEL] if _WORKING_MODEL else []
    candidates += [m for m in [s.tts_model, *s.tts_model_fallbacks] if m not in candidates]

    pcm = None
    last: Exception | None = None
    for model in candidates:
        try:
            pcm = _call(model, body, s)
            _remember_model(model)
            last = None
            break
        except httpx.HTTPStatusError as exc:
            last = exc
            if _is_unknown_model(exc):
                continue        # try the next code
            break               # a real failure: a bad key, a quota, an outage
        except Exception as exc:                  # noqa: BLE001
            last = exc
            break

    try:
        if last is not None:
            raise last
    except httpx.HTTPStatusError as exc:
        # Google puts the actionable part in the body: an unknown model, a
        # rejected key, a quota. A bare "502" sent the last report round in
        # circles, so keep the reason.
        reason = ""
        try:
            reason = str(exc.response.json().get("error", {}).get("message", ""))[:300]
        except Exception:                          # noqa: BLE001
            reason = (exc.response.text or "")[:300]
        code = exc.response.status_code
        _set_error(f"HTTP {code}: {reason}".strip())
        # 429 is a quota window, 401/403 a key that will not start working on
        # its own, and 5xx an outage. None of them is worth retrying on the
        # next sentence.
        if code == 429:
            _cool_off(QUOTA_COOLDOWN_S, f"quota exceeded ({reason[:120]})")
        elif code in (401, 403):
            _cool_off(QUOTA_COOLDOWN_S, f"the key was rejected ({reason[:120]})")
        elif code >= 500:
            _cool_off(TRANSIENT_COOLDOWN_S, f"upstream {code}")
        return None
    except Exception as exc:                      # noqa: BLE001 - never break the reply
        _set_error(f"{type(exc).__name__}: {exc}"[:300])
        _cool_off(TRANSIENT_COOLDOWN_S, type(exc).__name__)
        return None

    if not pcm:
        _set_error("the service returned no audio")
        return None
    # No _cool_off(0) here: synthesize() returns early while paused, so
    # reaching this line already means the window had expired. Clearing it
    # again was a no-op that no test could distinguish.
    _set_error(None)
    wav = wav_from_pcm(pcm)
    with _LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = wav
    return wav
