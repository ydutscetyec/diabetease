"""Every glucose test the form offers must have a scale to draw.

The select offered "2-hour value from a glucose tolerance test" and SCALES had
only fasting, random and hba1c. Choosing it crashed renderScale on an
undefined spec, then crashed renderResult on undefined.label -- and because
the rendering ran in the same promise chain as the request, the page reported
"could not reach the DiabetEASE server" with the connection pill showing
Connected. Three rounds of diagnosis went into a missing table entry.

Nothing here checks pixels. It checks that the three lists which have to
agree -- the form's options, the frontend scale table, and the backend
thresholds -- actually do.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "frontend" / "assets" / "app.js").read_text(encoding="utf-8")

from app.services.triage import THRESHOLDS


def _scales_block() -> str:
    start = JS.index("var SCALES = {")
    depth, i = 0, JS.index("{", start)
    while i < len(JS):
        if JS[i] == "{":
            depth += 1
        elif JS[i] == "}":
            depth -= 1
            if depth == 0:
                return JS[start : i + 1]
        i += 1
    raise AssertionError("could not brace-match SCALES")


def scale_keys() -> set[str]:
    return set(re.findall(r"^    ([a-z_0-9]+):\s*\{", _scales_block(), re.M))


def form_glucose_types() -> set[str]:
    sel = HTML[HTML.index('id="gluType"'):]
    sel = sel[: sel.index("</select>")]
    return {v for v in re.findall(r'value="([^"]+)"', sel) if v != "none"}


def test_every_glucose_type_the_form_offers_has_a_scale():
    missing = form_glucose_types() - scale_keys()
    assert not missing, (
        f"the form offers {sorted(missing)} with no entry in SCALES: selecting "
        f"one throws, and the page blames the connection"
    )


def test_no_scale_is_orphaned():
    """A scale for a type the form cannot produce is dead code, or a sign the
    option was removed from one place and not the other."""
    orphans = scale_keys() - form_glucose_types() - {"hba1c"}
    assert not orphans, f"SCALES has {sorted(orphans)} with no option in the form"


def _scale(key: str) -> str:
    blk = _scales_block()
    start = blk.index(f"    {key}: {{")
    depth, i = 0, blk.index("{", start)
    while i < len(blk):
        if blk[i] == "{":
            depth += 1
        elif blk[i] == "}":
            depth -= 1
            if depth == 0:
                return blk[start : i + 1]
        i += 1
    raise AssertionError(key)


@pytest.mark.parametrize("key", sorted(form_glucose_types() | {"hba1c"}))
def test_each_scale_has_the_fields_the_renderer_reads(key):
    """renderScale reads spec.max, spec.min, spec.bands, spec.unit; the result
    card reads spec.label. A scale missing one of those fails the same way the
    absent one did."""
    body = _scale(key)
    for field in ("label:", "unit:", "min:", "max:", "bands:", "read:"):
        assert field in body, f"SCALES.{key} has no {field}"


# The cut-offs drawn on each scale must be the ones the backend decides with.
# A scale that draws a different line from the one the result is computed
# against tells the reader something untrue about their own number.
@pytest.mark.parametrize(
    "key,expected",
    [
        ("fasting", ["fasting_glucose_intermediate_low_mgdl",
                     "fasting_glucose_diagnostic_mgdl"]),
        ("two_hour", ["two_hour_glucose_intermediate_low_mgdl",
                      "two_hour_glucose_diagnostic_mgdl"]),
        ("random", ["random_glucose_diagnostic_mgdl"]),
    ],
)
def test_the_scale_draws_the_backends_own_cut_offs(key, expected):
    body = _scale(key)
    ticks = re.search(r"ticks:\s*\[([^\]]*)\]", body)
    assert ticks, f"SCALES.{key} has no ticks"
    drawn = {float(t.strip()) for t in ticks.group(1).split(",") if t.strip()}
    for name in expected:
        assert THRESHOLDS[name] in drawn, (
            f"SCALES.{key} does not mark {name} ({THRESHOLDS[name]}), which is "
            f"the value the result is actually decided on"
        )


def test_the_two_hour_scale_uses_no_invented_numbers():
    """140 and 200 come from triage.py. If this scale were written from
    memory it would be a new clinical threshold in the system."""
    body = _scale("two_hour")
    assert str(int(THRESHOLDS["two_hour_glucose_intermediate_low_mgdl"])) in body
    assert str(int(THRESHOLDS["two_hour_glucose_diagnostic_mgdl"])) in body
    assert "ADA Standards of Care 2026" in body, "no source on the scale"
