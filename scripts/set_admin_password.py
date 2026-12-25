"""Rotate an existing admin account's password hash in the database (never prints plaintext).

Usage:
    python scripts/set_admin_password.py --username admin
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="Rotate password hash for an existing admin user.")
    parser.add_argument("--username", required=True, help="Admin username to update")
    parser.add_argument("--db", default="", help="Optional path to SQLite DB (defaults to DATABASE_URL)")
    args = parser.parse_args()

    if args.db:
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(args.db).resolve().as_posix()}"

    from app.database import SessionLocal
    from app.models.admin import AdminUser
    from app.services.admin_auth import hash_password

    new_pw = getpass.getpass(f"New password for admin '{args.username}': ")
    confirm_pw = getpass.getpass("Confirm new password: ")
    if not new_pw or len(new_pw) < 10:
        print("Error: password must be at least 10 characters.", file=sys.stderr)
        return 2
    if new_pw != confirm_pw:
        print("Error: passwords do not match.", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        user = db.query(AdminUser).filter(AdminUser.username == args.username).first()
        if not user:
            print(f"Error: admin user '{args.username}' not found.", file=sys.stderr)
            return 1
        user.password_hash = hash_password(new_pw)
        db.commit()

    print(f"Updated password hash for admin user '{args.username}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
