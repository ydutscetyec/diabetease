from __future__ import annotations
from fastapi import APIRouter
from sqlalchemy import text
from ..config import get_settings
from ..database import engine
from ..services import inference, tts

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    # Whether an account survives a restart. A file-backed SQLite database is
    # durable on a machine with a real disk and not on a host that rebuilds
    # the filesystem on every deploy, which is the default on most PaaS free
    # tiers. The app cannot tell which it is on, so it reports the backend and
    # says plainly that the answer depends on the host -- better than implying
    # accounts are safe when a deploy may be about to erase them.
    url = settings.database_url
    if url.startswith("sqlite"):
        storage = "sqlite-file"
        durable = "depends on the host: durable only if this path is on a persistent disk"
        if ":memory:" in url:
            storage, durable = "sqlite-memory", "no: erased when the process stops"
    else:
        storage = url.split("://", 1)[0] or "unknown"
        durable = "yes: an external database server"

    return {
        "status": "ok" if db_ok else "degraded",
        "build": settings.build,
        "database": "reachable" if db_ok else "unreachable",
        "model": inference.status()["status"],
        "admin_configured": settings.admin_configured,
        "accounts_enabled": bool(settings.secret_key),
        "account_storage": storage,
        "accounts_survive_restart": durable,
        "assessments_stored": settings.store_assessments,
        "tts": tts.status(),
    }
