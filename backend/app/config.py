"""Environment-driven configuration. No secrets live in source."""
from __future__ import annotations
import os
from functools import lru_cache
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:          # python-dotenv missing: environment variables still work
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
REPO_DIR = BASE_DIR.parent                                  # project root

# Load backend/.env before any Settings object reads the environment. Without
# this, .env was written but never read, and SECRET_KEY stayed empty.
if load_dotenv is not None:
    load_dotenv(BASE_DIR / ".env", override=False)


class Settings:
    def __init__(self) -> None:
        self.app_name = "DiabetEASE API"
        self.api_version = "v1"
        self.build = os.getenv("DIABETEASE_BUILD", "0.2.0-prototype")
        self.database_url = (os.getenv("DATABASE_URL") or "").strip()
        self.database_url = self.database_url or f"sqlite:///{BASE_DIR / 'diabetease.db'}"
        self.secret_key = os.getenv("SECRET_KEY", "")
        self.admin_username = os.getenv("ADMIN_USERNAME", "")
        self.admin_password_hash = os.getenv("ADMIN_PASSWORD_HASH", "")
        self.cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
        self.model_path = os.getenv("MODEL_PATH", str(BASE_DIR / "ml" / "artifacts" / "model.joblib"))
        # Data minimisation: assessments are NOT persisted unless explicitly enabled.
        self.store_assessments = os.getenv("STORE_ASSESSMENTS", "false").lower() == "true"
        self.assessment_retention_days = int(os.getenv("ASSESSMENT_RETENTION_DAYS", "90"))
        self.rate_limit_per_minute = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
        # Candie's spoken voice. Optional: with no key the page falls back to
        # the browser's own engine, which reads Taglish badly on a device with
        # no Filipino voice but costs nothing and needs no network.
        self.tts_api_key = os.getenv("TTS_API_KEY", "") or os.getenv("GEMINI_API_KEY", "")
        # Google's TTS model codes end in "-preview-tts", not "-tts-preview".
        # The first guess here had the suffix reversed, which the API rejects
        # as an unknown model -- the 502 on /api/v1/chat/speech.
        self.tts_model = os.getenv("TTS_MODEL", "gemini-3.1-flash-preview-tts")
        # Tried in order if the configured model is rejected as unknown. 2.5
        # Flash is the documented, generally available TTS code, so it is the
        # floor: a newer preview may not be enabled for a given key.
        self.tts_model_fallbacks = [
            m.strip() for m in os.getenv(
                "TTS_MODEL_FALLBACKS",
                "gemini-2.5-flash-preview-tts,gemini-2.5-pro-preview-tts"
            ).split(",") if m.strip()
        ]
        self.tts_voice = os.getenv("TTS_VOICE", "Zephyr")
        self.tts_language = os.getenv("TTS_LANGUAGE", "en-US")
        self.tts_style = os.getenv("TTS_STYLE", "Read aloud in a warm, welcoming tone.")
        self.tts_timeout = float(os.getenv("TTS_TIMEOUT", "20"))
        self.serve_frontend = os.getenv("SERVE_FRONTEND", "true").lower() == "true"
        self.frontend_dir = Path(os.getenv("FRONTEND_DIR", str(REPO_DIR / "frontend")))
        self.llm_api_key = os.getenv("LLM_API_KEY", "")
        # Lets the assistant answer medical questions that are not in the
        # reviewed corpus, using the connected model's own knowledge.
        # ON by default in this build, at the project owner's request.
        # Set CLINICAL_OPEN_ANSWERS=false in .env to restrict it again.
        self.clinical_open_answers = os.getenv("CLINICAL_OPEN_ANSWERS", "true").lower() == "true"
        # On a fresh deployment the database starts empty, so the app seeds
        # itself from the bundled CSVs at startup. Tests turn this off: a
        # suite that asserts on an empty facility list cannot share a
        # database that seeds 58 records before the first test runs.
        self.auto_seed = os.getenv("AUTO_SEED", "true").lower() == "true"
        self.llm_base_url = os.getenv("LLM_BASE_URL", "")
        self.llm_model = os.getenv("LLM_MODEL", "")

    @property
    def admin_configured(self) -> bool:
        return bool(self.admin_username and self.admin_password_hash and self.secret_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
