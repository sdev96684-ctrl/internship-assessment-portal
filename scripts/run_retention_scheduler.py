"""Dedicated retention cleanup scheduler entrypoint for Docker scheduler service."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.config import get_settings  # noqa: E402
from app.services.retention import run_retention_job  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("retention-scheduler")


def main() -> None:
    settings = get_settings()
    interval_seconds = max(60, settings.retention_check_interval_minutes * 60)
    logger.info(
        "Retention scheduler container started (retention=%d days, interval=%d min).",
        settings.data_retention_days,
        settings.retention_check_interval_minutes,
    )
    while True:
        try:
            res = run_retention_job(dry_run=False)
            logger.info("Retention run complete: %s", res)
        except Exception as exc:
            logger.exception("Retention run failed: %s", exc)
        time.sleep(interval_seconds)


if __name__ == "__main__":
    main()
