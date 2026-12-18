"""The service worker that makes the app open without a connection.

A worker in front of a screening tool is a liability as much as a feature: it
can serve a months-old copy of the clinical logic to a phone and nobody finds
out. These hold the two properties that keep it safe -- it never caches the
API, and it never prefers the cache to the network.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
SW = (FRONTEND / "sw.js").read_text(encoding="utf-8")
APP = (FRONTEND / "assets" / "app.js").read_text(encoding="utf-8")


def test_the_worker_exists_and_is_registered():
    assert (FRONTEND / "sw.js").is_file()
    assert 'navigator.serviceWorker.register("/sw.js")' in APP


def test_registration_failure_is_survivable():
    """A phone that refuses the worker must still get a working online app."""
    i = APP.index('navigator.serviceWorker.register("/sw.js")')
    assert ".catch(" in APP[i:i + 120]


def test_it_sits_at_the_root_so_its_scope_covers_the_app():
    """A worker only controls its own directory and below."""
    assert (FRONTEND / "sw.js").parent == FRONTEND


def test_the_api_is_never_intercepted():
    """A cached assessment or facility list shown as a live one is the whole
    hazard. The worker must bail out before it can answer for the server."""
    assert 'url.pathname.startsWith("/api/")' in SW
    i = SW.index('url.pathname.startsWith("/api/")')
    assert "return" in SW[i:i + 80], "matching /api/ must return, not fall through"


def test_post_is_never_intercepted():
    assert 'request.method !== "GET"' in SW


def test_it_is_network_first_not_cache_first():
    """Cache-first would pin old clinical logic on a device indefinitely."""
    net = SW.index("fromNetwork(request)")
    cache = SW.index("caches.match(request)")
    assert net < cache, "the cache must be the fallback, not the first choice"
    assert "NETWORK_TIMEOUT_MS" in SW


def test_a_successful_fetch_refreshes_the_cache():
    """So a stale entry heals itself rather than waiting for a version bump."""
    assert "cache.put(request, copy)" in SW


def test_old_caches_are_deleted_on_activate():
    assert "caches.delete" in SW
    assert "self.clients.claim" in SW


@pytest.mark.parametrize("asset", [
    "index.html", "assets/app.js", "assets/styles.css", "assets/charts.js",
    "manifest.webmanifest",
])
def test_every_precached_path_exists(asset):
    """A renamed file would otherwise be a silent hole in the offline shell."""
    assert "/" + asset in SW, f"{asset} is not in the precache list"
    assert (FRONTEND / asset).is_file()


def test_the_precache_list_names_nothing_that_is_missing():
    listed = re.findall(r'"(/[^"]*\.(?:html|js|css|png|svg|ico|webmanifest))"', SW)
    assert listed
    for path in listed:
        assert (FRONTEND / path.lstrip("/")).is_file(), f"{path} is precached but absent"


def test_one_missing_asset_does_not_abort_the_install():
    """cache.addAll rejects the whole install on a single 404, leaving no
    worker at all; each entry is added separately for that reason."""
    assert "cache.addAll" not in SW
    assert "cache.add(url).catch" in SW
