"""WAL-safe SQLite database backup utility using the native sqlite3 backup API.

Usage:
    python scripts/backup_db.py --src portal.db --dst portal.db.bak.my-tag
"""

from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
from pathlib import Path


def backup_sqlite(src: Path, dst: Path) -> Path:
    if not src.exists():
        raise FileNotFoundError(f"Source database not found: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(src)) as src_conn:
        with sqlite3.connect(str(dst)) as dst_conn:
            src_conn.backup(dst_conn)
    return dst


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a WAL-safe backup of a SQLite database.")
    parser.add_argument("--src", default="portal.db", help="Source SQLite DB path")
    parser.add_argument("--dst", default="", help="Destination backup path")
    args = parser.parse_args()

    src = Path(args.src)
    if args.dst:
        dst = Path(args.dst)
    else:
        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = src.with_name(f"{src.name}.bak.{ts}")

    out = backup_sqlite(src, dst)
    print(f"WAL-safe backup written: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
