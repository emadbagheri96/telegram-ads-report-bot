"""Configuration loader for Telegram Ads Report Bot."""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


ENV_FILE: Path = Path(os.environ.get("ADS_BOT_ENV_FILE", str(BASE_DIR / ".env")))
_load_dotenv(ENV_FILE)

TELEGRAM_ADS_TOKEN: str = os.environ.get("TELEGRAM_ADS_TOKEN", "").strip()
TELEGRAM_ADS_BOT_TOKEN: str = os.environ.get("TELEGRAM_ADS_BOT_TOKEN", "").strip()
ADS_API_BASE_URL: str = os.environ.get("ADS_API_BASE_URL", "https://promoteapi.telegram.org").strip().rstrip("/")
TIMEZONE_NAME: str = os.environ.get("TIMEZONE_NAME", "Asia/Tehran").strip() or "UTC"

try:
    TZ = ZoneInfo(TIMEZONE_NAME)
except Exception:
    TZ = ZoneInfo("UTC")


def _parse_allowed_user_ids() -> set[int]:
    raw = os.environ.get("ALLOWED_USER_IDS", "") or os.environ.get("ALLOWED_USER_ID", "")
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


ALLOWED_USER_IDS: set[int] = _parse_allowed_user_ids()

_raw_lang = os.environ.get("DEFAULT_LANG", "en").strip().lower()
DEFAULT_LANG: str = _raw_lang if _raw_lang in {"en", "fa"} else "en"
PREFS_PATH: Path = BASE_DIR / "user_prefs.json"


def validate_config(require_bot: bool = True) -> None:
    missing: list[str] = []
    if not TELEGRAM_ADS_TOKEN:
        missing.append("TELEGRAM_ADS_TOKEN")
    if require_bot and not TELEGRAM_ADS_BOT_TOKEN:
        missing.append("TELEGRAM_ADS_BOT_TOKEN")
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")
