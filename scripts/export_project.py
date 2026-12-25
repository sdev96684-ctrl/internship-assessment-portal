"""Create a shareable project zip excluding secrets, databases, uploads, vectors, and caches."""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

EXCLUDED_DIRS = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "uploads", "chroma_db", "logs"}
EXCLUDED_PREFIXES = ("data/chroma_db",)
EXCLUDED_NAMES = {".env", "portal.db", "portal.db-shm", "portal.db-wal"}
EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".zip")


def build_shareable_zip(output_path: Path) -> tuple[Path, int]:
    """Write a clean zip archive of the repository without secrets or runtime state."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    added = 0
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(BASE_DIR.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(BASE_DIR).as_posix()
            if set(p.parts) & EXCLUDED_DIRS:
                continue
            if any(rel.startswith(pref) for pref in EXCLUDED_PREFIXES):
                continue
            if p.name in EXCLUDED_NAMES or p.name.startswith(".env.") or p.name.startswith("portal.db.bak") or p.name.startswith("test_"):
                if p.name != ".env.example":
                    continue
            if p.suffix.lower() in EXCLUDED_SUFFIXES or p.resolve() == output_path.resolve():
                continue
            zf.write(p, rel)
            added += 1
    return output_path, added


def main() -> int:
    parser = argparse.ArgumentParser(description="Export shareable project archive without secrets or DBs")
    parser.add_argument("--output", default=str(BASE_DIR / "Internship_portal_clean.zip"))
    args = parser.parse_args()
    out, count = build_shareable_zip(Path(args.output))
    print(f"Exported {count} files to {out} ({round(out.stat().st_size / (1024 * 1024), 2)} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
