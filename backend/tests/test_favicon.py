"""The browser asks for an icon whether or not one exists.

With no icon links in the head, every page load ended in a 404 for
/favicon.ico -- harmless, but it sat in the console next to real errors and
was noise during three rounds of debugging a different fault.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
HTML = (FRONTEND / "index.html").read_text(encoding="utf-8")

ICONS = {
    "favicon.ico": FRONTEND / "favicon.ico",
    "favicon.svg": FRONTEND / "assets" / "favicon.svg",
    "apple-touch-icon.png": FRONTEND / "assets" / "apple-touch-icon.png",
}


@pytest.mark.parametrize("name,path", sorted(ICONS.items()))
def test_the_icon_file_exists(name, path):
    assert path.is_file(), f"{name} is missing"
    assert path.stat().st_size > 0


def test_favicon_ico_sits_at_the_web_root():
    """A browser requests /favicon.ico regardless of the link tags, so the
    file has to be where the static mount serves that path."""
    assert (FRONTEND / "favicon.ico").is_file()


@pytest.mark.parametrize(
    "rel,href",
    [("icon", "/favicon.ico"),
     ("icon", "/assets/favicon.svg"),
     ("apple-touch-icon", "/assets/apple-touch-icon.png")],
)
def test_the_head_links_the_icon(rel, href):
    assert re.search(rf'<link[^>]*rel="{rel}"[^>]*href="{re.escape(href)}"', HTML) or \
           re.search(rf'<link[^>]*href="{re.escape(href)}"[^>]*rel="{rel}"', HTML), \
           f"no <link rel={rel}> for {href}"


def test_the_ico_carries_several_sizes():
    """Bookmark bars, tab strips and in-app webviews each pick a different
    one; a lone 16px entry is mushy wherever something larger is wanted."""
    data = (FRONTEND / "favicon.ico").read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1), "not an ICO file"
    assert count >= 3, f"only {count} size(s) in the icon"
    sizes = {data[6 + i * 16] or 256 for i in range(count)}
    assert {16, 32} <= sizes, f"missing a common tab size: {sorted(sizes)}"


def test_the_svg_uses_the_brand_mark_and_colour():
    """So the tab, the rail and the installed app are the same mark. The
    droplet path is the one in index.html's rail brand."""
    svg = ICONS["favicon.svg"].read_text(encoding="utf-8")
    rail = re.search(r'<span class="logo-drop".*?<path d="([^"]+)"', HTML, re.S)
    assert rail, "the rail brand mark moved; this test cannot compare"
    assert rail.group(1) in svg, "the favicon draws a different shape from the rail"
    assert "#0C6E5A" in svg, "not the brand green"


def test_every_icon_href_in_the_head_resolves_to_a_real_file():
    """The test client cannot answer this -- conftest sets SERVE_FRONTEND=false
    so API routes are exercised in isolation -- so the mapping is checked
    against the directory the static mount serves from. A link to a file that
    is not there is the 404 this whole change was about.
    """
    hrefs = re.findall(r'<link[^>]*rel="(?:icon|apple-touch-icon)"[^>]*href="([^"]+)"', HTML)
    hrefs += re.findall(r'<link[^>]*href="([^"]+)"[^>]*rel="(?:icon|apple-touch-icon)"', HTML)
    assert hrefs, "no icon links in the head at all"
    for href in set(hrefs):
        target = FRONTEND / href.lstrip("/")
        assert target.is_file(), f'the head links {href} and {target} does not exist'
        assert target.stat().st_size > 0, f"{href} is empty"
