"""Dry-run script to list (and optionally fix with --apply) historic D4 theory_max_score mismatches.

By default this script is strictly read-only. Pass --apply only after explicit user approval
and after backing up the database.
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def find_mismatches(db_path: Path) -> list[dict[str, object]]:
    """Return sessions where stored theory_score/theory_max_score differs from scored-only recomputation."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT es.candidate_id, c.full_name, es.theory_score, es.theory_max_score
            FROM exam_sessions es
            JOIN candidates c ON c.id = es.candidate_id
            WHERE es.theory_started_at IS NOT NULL
            ORDER BY es.candidate_id
            """
        ).fetchall()
        mismatches: list[dict[str, object]] = []
        for r in rows:
            cid = int(r["candidate_id"])
            stored_score = round(float(r["theory_score"] or 0.0), 2)
            stored_max = round(float(r["theory_max_score"] or 0.0), 2)

            ans_rows = conn.execute(
                """
                SELECT max_score, final_score, override_score
                FROM candidate_theory_answers
                WHERE candidate_id = ?
                """,
                (cid,),
            ).fetchall()
            if not ans_rows:
                continue

            recomp_score = 0.0
            recomp_max = 0.0
            unscored_count = 0
            for a in ans_rows:
                q_max = float(a["max_score"]) if a["max_score"] is not None else 5.0
                if q_max <= 0:
                    unscored_count += 1
                    continue
                eff = a["override_score"] if a["override_score"] is not None else (a["final_score"] or 0.0)
                recomp_score += float(eff)
                recomp_max += q_max

            recomp_score = round(recomp_score, 2)
            recomp_max = round(recomp_max, 2)
            if abs(stored_score - recomp_score) > 0.005 or abs(stored_max - recomp_max) > 0.005:
                stored_pct = round((stored_score / stored_max) * 100.0, 1) if stored_max > 0 else 0.0
                recomp_pct = round((recomp_score / recomp_max) * 100.0, 1) if recomp_max > 0 else 0.0
                mismatches.append(
                    {
                        "candidate_id": cid,
                        "full_name": r["full_name"],
                        "stored_score": stored_score,
                        "stored_max": stored_max,
                        "stored_pct": stored_pct,
                        "recomp_score": recomp_score,
                        "recomp_max": recomp_max,
                        "recomp_pct": recomp_pct,
                        "unscored_rows": unscored_count,
                    }
                )
        return mismatches
    finally:
        conn.close()


def apply_fixes(db_path: Path, mismatches: list[dict[str, object]]) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        for m in mismatches:
            conn.execute(
                """
                UPDATE exam_sessions
                SET theory_score = ?, theory_max_score = ?
                WHERE candidate_id = ?
                """,
                (m["recomp_score"], m["recomp_max"], m["candidate_id"]),
            )
        conn.commit()
        return len(mismatches)
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Find/fix historic D4 theory_max_score mismatches.")
    parser.add_argument("--db", default="portal.db", help="Path to SQLite database (default: portal.db)")
    parser.add_argument("--apply", action="store_true", help="Apply fixes (default is dry-run only)")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Database not found: {db_path}")
        return 1

    mismatches = find_mismatches(db_path)
    print(f"Found {len(mismatches)} session(s) with theory score/max mismatch in {db_path}:")
    for m in mismatches:
        print(
            f"  candidate_id={m['candidate_id']} ({m['full_name']}): "
            f"stored={m['stored_score']}/{m['stored_max']} ({m['stored_pct']}%) -> "
            f"recomputed={m['recomp_score']}/{m['recomp_max']} ({m['recomp_pct']}%) "
            f"[unscored_rows={m['unscored_rows']}]"
        )

    if args.apply and mismatches:
        updated = apply_fixes(db_path, mismatches)
        print(f"Applied fixes to {updated} session(s).")
    elif not args.apply:
        print("Dry-run only. No database changes made. Pass --apply to update.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
