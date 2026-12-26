"""Entrypoint for the Telegram Ads Report Bot."""

from __future__ import annotations

import logging
import sys

from bot import build_application
from config import ALLOWED_USER_IDS, TIMEZONE_NAME, validate_config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("telegram_ads_bot")


def main() -> None:
    validate_config(require_bot=True)
    logger.info(
        "Starting Telegram Ads Report Bot (tz=%s, allowed_users=%s)",
        TIMEZONE_NAME,
        sorted(ALLOWED_USER_IDS) if ALLOWED_USER_IDS else "ALL",
    )
    app = build_application()
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
