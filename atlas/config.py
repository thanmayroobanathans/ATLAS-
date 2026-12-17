"""Central configuration. Everything comes from environment variables (or a .env file).

No paid service is required for anything here. Optional integrations (Ollama, SMTP/IMAP)
are simply disabled until configured.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ATLAS_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _secret_key() -> str:
    """Return the signing/encryption secret. Generated once and stored with 0600 perms if unset."""
    env = os.getenv("ATLAS_SECRET_KEY")
    if env:
        return env
    f = DATA_DIR / ".secret_key"
    if f.exists():
        return f.read_text().strip()
    key = secrets.token_urlsafe(48)
    f.write_text(key)
    f.chmod(0o600)
    return key


class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://atlas:atlas_dev_pw@127.0.0.1:5433/atlas",
    )
    secret_key: str = _secret_key()
    token_ttl_minutes: int = int(os.getenv("ATLAS_TOKEN_TTL_MINUTES", "720"))
    allow_registration: bool = os.getenv("ATLAS_ALLOW_REGISTRATION", "true").lower() == "true"

    # Crawling politeness
    user_agent: str = os.getenv(
        "ATLAS_USER_AGENT", "ATLAS-InternshipBot/0.1 (+personal research tool; respects robots.txt)"
    )
    crawl_delay_seconds: float = float(os.getenv("ATLAS_CRAWL_DELAY", "2.0"))
    http_timeout: float = float(os.getenv("ATLAS_HTTP_TIMEOUT", "20"))
    http_retries: int = int(os.getenv("ATLAS_HTTP_RETRIES", "2"))
    max_board_bytes: int = int(os.getenv("ATLAS_MAX_BOARD_BYTES", str(60_000_000)))   # job-board APIs return every posting of a company (real boards: 3.7-4 MB)
    max_response_bytes: int = int(os.getenv("ATLAS_MAX_RESPONSE_BYTES", str(3_000_000)))

    # Local LLM (optional). Everything works deterministically without it.
    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2")
    llm_enabled: bool = os.getenv("ATLAS_LLM", "auto").lower() != "off"

    # Email safety limits (provider limits are the user's; these are conservative caps)
    max_emails_per_day: int = int(os.getenv("ATLAS_MAX_EMAILS_PER_DAY", "20"))
    max_emails_per_company: int = int(os.getenv("ATLAS_MAX_EMAILS_PER_COMPANY", "2"))

    # Background work
    worker_poll_seconds: int = int(os.getenv("ATLAS_WORKER_POLL", "5"))
    task_stale_seconds: int = int(os.getenv("ATLAS_TASK_STALE_SECONDS", "300"))
    task_max_attempts: int = int(os.getenv("ATLAS_TASK_MAX_ATTEMPTS", "3"))
    topic_expansion: bool = os.getenv("ATLAS_TOPIC_EXPANSION", "true").lower() == "true"   # topic -> organisations -> their official careers pages
    run_scheduler: bool = os.getenv("ATLAS_SCHEDULER", "true").lower() == "true"

    # API rate limiting (per client IP, sliding window)
    login_rate_per_minute: int = int(os.getenv("ATLAS_LOGIN_RATE", "10"))
    api_rate_per_minute: int = int(os.getenv("ATLAS_API_RATE", "240"))


settings = Settings()
