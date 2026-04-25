"""Audio Converter Bot configuration — loaded from environment variables."""

from __future__ import annotations

import os
from typing import Optional

import dotenv

dotenv.load_dotenv()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name, default)
    return value if value else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(
            f"Environment variable {name!r} must be an int, got {raw!r}"
        ) from exc


def _env_int_list(name: str) -> list[int]:
    raw = os.environ.get(name, "")
    if not raw:
        return []
    return [int(x) for x in raw.replace(",", " ").split() if x.strip()]


# ---------------------------------------------------------------------------
# Main config object
# ---------------------------------------------------------------------------

class BotConfig:
    """All bot settings, read once at import time."""

    API_ID: int = _env_int("API_ID", 14604313)
    API_HASH: str = _env("API_HASH", "a8ee65e5057b3f05cf9f28b71667203a") or ""
    BOT_TOKEN: str = _env("BOT_TOKEN", "8569978995:AAFkJHcSkMG3xAgb4t1hPIF02d0-0S-iu6w") or ""
    AUTH_USERS: list[int] = _env_int_list("AUTH_USERS", "1103164730")
    DOWNLOAD_PATH: str = _env("DOWN_PATH", "./downloads") or "./downloads"
    MAX_FILE_SIZE: int = _env_int("MAX_FILE_SIZE", 2_000_000_000)  # 2 GB
    WORKERS: int = _env_int("WORKERS", 8)
    MAX_CONCURRENT_TRANSMISSIONS: int = _env_int(
        "MAX_CONCURRENT_TRANSMISSIONS", 4,
    )
    BOT_NAME: str = "Audio Converter Bot"
    SAMPLE_DURATION: int = _env_int("SAMPLE_DURATION", 30)
    SPLIT_SIZE: str = _env("SPLIT_SIZE", "2GB") or "2GB"
    URL_MODE: str = _env("URL_MODE", "Default") or "Default"
    YTDL_FILTER: str = _env("YTDL_FILTER", "mp4") or "mp4"
