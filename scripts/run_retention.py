"""
CLI runner for data retention cleanup (supports cron / Task Scheduler / manual dry-run).

Usage:
    python scripts/run_retention.py --dry-run
    python scripts/run_retention.py --days 90
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.retention import run_retention_job  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Run data retention cleanup.")
    parser.add_argument("--dry-run", action="store_true", help="Preview deletions without modifying data.")
    parser.add_argument("--days", type=int, default=None, help="Override DATA_RETENTION_DAYS.")
    args = parser.parse_args()

    result = run_retention_job(dry_run=args.dry_run, retention_days=args.days)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
