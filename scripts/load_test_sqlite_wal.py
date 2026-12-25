"""100-concurrent-candidate SQLite WAL save load test (isolated temp DB, zero lost answers, reports p50/p95/max)."""

from __future__ import annotations

import concurrent.futures
import contextlib
import os
import sqlite3
import tempfile
import time
from pathlib import Path


def _write_answer(db_path: Path, candidate_idx: int, question_idx: int, chosen: int) -> float:
    t0 = time.perf_counter()
    for attempt in range(10):
        try:
            with contextlib.closing(sqlite3.connect(str(db_path), timeout=15.0)) as conn:
                conn.execute("PRAGMA busy_timeout=15000")
                conn.execute(
                    "INSERT INTO candidate_answers (candidate_id, question_id, chosen) VALUES (?, ?, ?) "
                    "ON CONFLICT(candidate_id, question_id) DO UPDATE SET chosen=excluded.chosen",
                    (candidate_idx, question_idx, chosen),
                )
                conn.commit()
            return (time.perf_counter() - t0) * 1000.0
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() and attempt < 9:
                time.sleep(0.02 * (attempt + 1))
                continue
            raise
    return (time.perf_counter() - t0) * 1000.0


def main() -> int:
    num_candidates = 100
    questions_per_candidate = 5
    total_writes = num_candidates * questions_per_candidate

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "wal_load_test.db"
        with contextlib.closing(sqlite3.connect(str(db_path), timeout=15.0)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute(
                "CREATE TABLE candidate_answers ("
                "candidate_id INTEGER NOT NULL, "
                "question_id INTEGER NOT NULL, "
                "chosen INTEGER NOT NULL, "
                "PRIMARY KEY (candidate_id, question_id))"
            )
            conn.commit()

        tasks = [
            (cid, qid, (cid + qid) % 4)
            for cid in range(1, num_candidates + 1)
            for qid in range(1, questions_per_candidate + 1)
        ]

        latencies: list[float] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=25) as pool:
            futs = [pool.submit(_write_answer, db_path, cid, qid, ch) for cid, qid, ch in tasks]
            for fut in concurrent.futures.as_completed(futs):
                latencies.append(fut.result())

        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            stored = conn.execute("SELECT COUNT(*) FROM candidate_answers").fetchone()[0]
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]

        latencies.sort()
        p50 = latencies[int(len(latencies) * 0.50)]
        p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
        pmax = latencies[-1]

        print(f"journal_mode : {journal}")
        print(f"candidates   : {num_candidates}")
        print(f"sent         : {total_writes}")
        print(f"stored       : {stored}")
        print(f"lost         : {total_writes - stored}")
        print(f"latency p50  : {p50:.1f} ms")
        print(f"latency p95  : {p95:.1f} ms")
        print(f"latency max  : {pmax:.1f} ms")

        return 0 if stored == total_writes else 1


if __name__ == "__main__":
    raise SystemExit(main())
