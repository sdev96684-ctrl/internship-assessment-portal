"""
One-time data migration script: copy rows from SQLite to PostgreSQL.

Usage:
    python scripts/migrate_sqlite_to_postgres.py \
        --source sqlite:///./portal.db \
        --target postgresql+psycopg://postgres:postgres@localhost:5432/internship_portal

Before running:
    1. Set DATABASE_URL to the target PostgreSQL URL.
    2. Run `alembic upgrade head` so all target tables exist.
    3. Stop the web server during cutover so no new SQLite writes happen.

Rollback notes:
    - The source SQLite file (portal.db) is opened read-only and never modified.
    - To roll back, point DATABASE_URL back to sqlite:///./portal.db and restart uvicorn.
"""

import argparse
from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401
from app.database import Base

# Ordered parent-before-child so foreign keys always resolve cleanly.
TABLE_ORDER = [
    "admin_users",
    "candidates",
    "mcq_questions",
    "coding_problems",
    "candidate_mcqs",
    "candidate_coding_problems",
    "exam_sessions",
    "tab_switch_events",
    "background_jobs",
]


def _normalize_row(row: dict) -> dict:
    """Ensure naive SQLite datetimes are UTC-aware before inserting into PostgreSQL."""
    cleaned = {}
    for k, v in row.items():
        if isinstance(v, datetime) and v.tzinfo is None:
            cleaned[k] = v.replace(tzinfo=timezone.utc)
        else:
            cleaned[k] = v
    return cleaned


def migrate_data(source_url: str, target_url: str) -> dict[str, int]:
    """Copy all rows from source_url to target_url and reset PostgreSQL sequences."""
    src_engine = create_engine(source_url)
    dst_engine = create_engine(target_url)

    src_inspector = inspect(src_engine)
    existing_src_tables = set(src_inspector.get_table_names())
    counts: dict[str, int] = {}

    with src_engine.connect() as src_conn, dst_engine.begin() as dst_conn:
        for table_name in TABLE_ORDER:
            if table_name not in existing_src_tables:
                counts[table_name] = 0
                continue

            table = Base.metadata.tables[table_name]
            rows = [dict(r._mapping) for r in src_conn.execute(table.select()).fetchall()]
            if rows:
                dst_conn.execute(table.insert(), [_normalize_row(r) for r in rows])

            counts[table_name] = len(rows)

            # Advance PostgreSQL SERIAL/IDENTITY sequence so future inserts don't collide.
            if target_url.startswith("postgresql") and "id" in table.c:
                dst_conn.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), true)"
                    )
                )

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate Internship Portal data from SQLite to PostgreSQL.")
    parser.add_argument("--source", required=True, help="Source SQLite URL (e.g., sqlite:///./portal.db)")
    parser.add_argument("--target", required=True, help="Target PostgreSQL URL")
    args = parser.parse_args()

    counts = migrate_data(args.source, args.target)
    for table_name, count in counts.items():
        print(f"Migrated {count} rows -> {table_name}")


if __name__ == "__main__":
    main()
