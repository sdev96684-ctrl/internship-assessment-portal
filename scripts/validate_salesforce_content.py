"""Validator and review-CSV exporter for Salesforce Developer track content.

Checks:
1. Every DOCX item 1-52 (F01-F52 in docs/salesforce/FACTS.md) is mapped across MCQ/Theory/Coding.
2. Every approved item cites an existing F01-F52 source_fact; external items cite external:<topic> and are pending.
3. MCQ schema, 4 distinct options, no 'all/none of the above', no ungrounded absolutes, no duplicates/near-duplicates.
4. Topic coverage minimums for MCQ, Theory (30 scored + 2 unscored), and Coding (14 problems, unique concept_tag).
5. Coding problems: reference_solution passes all sample+hidden cases (in DockerSandboxRunner or local fallback when --allow-local is used), starter_code fails, 200 random inputs per problem match an independent oracle, and hidden tests never leak into starter_code/statement/sample_cases.
6. Exports reports/salesforce_question_review.csv for human review.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.sandbox import ExecutionResult, get_sandbox_runner
from app.tracks import get_track

FACTS_PATH = ROOT / "docs" / "salesforce" / "FACTS.md"
MCQ_PATH = ROOT / "data" / "salesforce" / "mcq.json"
THEORY_PATH = ROOT / "data" / "salesforce" / "theory.json"
CODING_PATH = ROOT / "data" / "salesforce" / "coding.json"
CSV_OUT_PATH = ROOT / "reports" / "salesforce_question_review.csv"

FORBIDDEN_OPTION_RE = re.compile(r"\b(all|none)\s+of\s+the\s+above\b", re.IGNORECASE)
ABSOLUTE_WORD_RE = re.compile(r"\b(always|never)\b", re.IGNORECASE)

REQUIRED_APPROVED_MCQ_TOPICS = {
    "sf_fundamentals": 12,
    "sf_data_model": 10,
    "sf_security": 10,
    "sf_automation_flow": 8,
    "sf_apex": 10,
    "sf_soql_dml": 8,
    "sf_lwc": 8,
}


def load_facts() -> dict[str, str]:
    text = FACTS_PATH.read_text(encoding="utf-8")
    facts: dict[str, str] = {}
    for m in re.finditer(r"-\s+\*\*(F\d{2})\*\*[^:]*:\s*(.+)", text):
        facts[m.group(1)] = m.group(2).strip()
    return facts


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _token_jaccard(a: str, b: str) -> float:
    sa = set(_norm_text(a).split())
    sb = set(_norm_text(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _run_case(
    problem_type: str,
    code: str,
    case_input: str,
    use_docker: bool,
) -> ExecutionResult:
    if use_docker:
        runner = get_sandbox_runner()
        if problem_type == "sql":
            return runner.run_sql(code, case_input)
        return runner.run_python(code, case_input)

    if problem_type == "sql":
        try:
            conn = sqlite3.connect(":memory:")
            conn.executescript(case_input)
            rows = conn.execute(code).fetchall()
            out = "\n".join(",".join(str(col) for col in row) for row in rows)
            return ExecutionResult(stdout=out.strip(), stderr="", exit_code=0, status="OK")
        except Exception as exc:
            return ExecutionResult(stdout="", stderr=str(exc), exit_code=1, status="RUNTIME_ERROR")

    proc = subprocess.run(
        [sys.executable, "-c", code],
        input=case_input,
        text=True,
        capture_output=True,
        timeout=5,
    )
    return ExecutionResult(
        stdout=proc.stdout.strip(),
        stderr=proc.stderr.strip(),
        exit_code=proc.returncode,
        status="OK" if proc.returncode == 0 else "RUNTIME_ERROR",
    )


def _independent_oracle(concept_tag: str, case_input: str) -> str:
    """Independent reference oracle for 200-input randomized property testing."""
    if concept_tag == "sf_even_sum":
        nums = [int(x) for x in case_input.split()] if case_input.strip() else []
        return str(sum(x for x in nums if x % 2 == 0))
    if concept_tag == "sf_fizzbuzz":
        n = int(case_input.strip())
        return "\n".join(
            "FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else str(i)
            for i in range(1, n + 1)
        )
    if concept_tag == "sf_find_max_no_sort":
        nums = [int(x) for x in case_input.split()]
        return str(max(nums))
    if concept_tag == "sf_factorial_overflow":
        import math
        return str(math.factorial(int(case_input.strip())))
    if concept_tag == "sf_reverse_string":
        return case_input.rstrip("\r\n")[::-1]
    if concept_tag == "sf_palindrome_ignore_case":
        s = case_input.rstrip("\r\n").lower()
        return "YES" if s == s[::-1] else "NO"
    if concept_tag == "sf_dedup_preserve_order":
        return " ".join(dict.fromkeys(case_input.split()))
    if concept_tag == "sf_char_frequency_map":
        from collections import Counter
        c = Counter(case_input.strip())
        return "\n".join(f"{k}:{c[k]}" for k in sorted(c))
    if concept_tag == "sf_account_rating_trigger_logic":
        data = json.loads(case_input)
        return "\n".join(
            f"{a['name']}:{'Hot' if a.get('annual_revenue') is not None and a['annual_revenue'] > 1000000 else a.get('rating')}"
            for a in data
        )
    if concept_tag == "sf_sql_contacts_per_account":
        conn = sqlite3.connect(":memory:")
        conn.executescript(case_input)
        accs = conn.execute("SELECT id, name FROM accounts ORDER BY id ASC").fetchall()
        cnts = dict(conn.execute("SELECT account_id, COUNT(*) FROM contacts WHERE account_id IS NOT NULL GROUP BY account_id").fetchall())
        return "\n".join(f"{aid},{name},{cnts.get(aid, 0)}" for aid, name in accs)
    if concept_tag == "sf_sql_accounts_no_contacts":
        conn = sqlite3.connect(":memory:")
        conn.executescript(case_input)
        accs = conn.execute("SELECT id, name FROM accounts ORDER BY id ASC").fetchall()
        with_contacts = {r[0] for r in conn.execute("SELECT account_id FROM contacts WHERE account_id IS NOT NULL").fetchall()}
        return "\n".join(f"{aid},{name}" for aid, name in accs if aid not in with_contacts)
    if concept_tag == "sf_bulk_contact_dedupe":
        p = json.loads(case_input)
        ex = {e.strip().lower() for e in p["existing_emails"] if isinstance(e, str) and e.strip()}
        seen = set()
        out = []
        for rec in p["batch"]:
            em = rec.get("email")
            norm = em.strip().lower() if isinstance(em, str) else ""
            if not norm:
                out.append(f"{rec['id']}:OK")
            elif norm in ex or norm in seen:
                out.append(f"{rec['id']}:DUPLICATE")
            else:
                seen.add(norm)
                out.append(f"{rec['id']}:OK")
        return "\n".join(out)
    if concept_tag == "sf_group_contacts_by_account":
        data = json.loads(case_input)
        g: dict[str, list[str]] = {}
        for c in data:
            aid = c.get("account_id")
            if aid:
                g.setdefault(aid, []).append(c["name"])
        return "\n".join(f"{aid}:{','.join(g[aid])}" for aid in sorted(g))
    if concept_tag == "sf_lead_validation_dedupe":
        data = json.loads(case_input)
        seen = set()
        out = []
        for l in data:
            phone = l.get("phone")
            pstr = phone.strip() if isinstance(phone, str) else ""
            if (l.get("lead_source") or "") == "Web" and not pstr:
                out.append(f"{l['id']}:MISSING_PHONE")
                continue
            em = l.get("email")
            norm = em.strip().lower() if isinstance(em, str) else ""
            if norm and norm in seen:
                out.append(f"{l['id']}:DUPLICATE_EMAIL")
                continue
            if norm:
                seen.add(norm)
            out.append(f"{l['id']}:VALID")
        return "\n".join(out)
    raise ValueError(f"No oracle for {concept_tag}")


def _random_inputs(concept_tag: str, rng: random.Random, count: int = 200) -> list[str]:
    inputs: list[str] = []
    for i in range(count):
        if concept_tag == "sf_even_sum":
            n = rng.randint(0, 20)
            inputs.append(" ".join(str(rng.randint(-50, 50)) for _ in range(n)))
        elif concept_tag == "sf_fizzbuzz":
            inputs.append(str(rng.randint(1, 50)))
        elif concept_tag == "sf_find_max_no_sort":
            n = rng.randint(1, 20)
            inputs.append(" ".join(str(rng.randint(-100, 100)) for _ in range(n)))
        elif concept_tag == "sf_factorial_overflow":
            inputs.append(str(rng.randint(0, 20)))
        elif concept_tag == "sf_reverse_string":
            inputs.append("".join(rng.choice("abcXYZ123 ") for _ in range(rng.randint(1, 20))).strip() or "a")
        elif concept_tag == "sf_palindrome_ignore_case":
            if i % 2 == 0:
                half = "".join(rng.choice("abcdeABCDE") for _ in range(rng.randint(1, 6)))
                inputs.append(half + "".join(c.swapcase() if rng.random() < 0.5 else c for c in half[::-1]))
            else:
                inputs.append("".join(rng.choice("abcdeABCDE") for _ in range(rng.randint(2, 12))))
        elif concept_tag == "sf_dedup_preserve_order":
            inputs.append(" ".join(rng.choice(["apex", "flow", "lwc", "soql", "Apex", "1", "2"]) for _ in range(rng.randint(0, 15))))
        elif concept_tag == "sf_char_frequency_map":
            inputs.append("".join(rng.choice("abcdefABC123") for _ in range(rng.randint(1, 25))))
        elif concept_tag == "sf_account_rating_trigger_logic":
            accs = []
            for j in range(rng.randint(0, 6)):
                rev = rng.choice([None, 0, 999999, 1000000, 1000001, 2500000, -10])
                accs.append({"name": f"Acc{j}", "annual_revenue": rev, "rating": rng.choice([None, "Warm", "Cold"])})
            inputs.append(json.dumps(accs))
        elif concept_tag in ("sf_sql_contacts_per_account", "sf_sql_accounts_no_contacts"):
            n_acc = rng.randint(0, 5)
            acc_ids = rng.sample(range(1, 20), n_acc)
            stmts = ["CREATE TABLE accounts (id INT, name TEXT); CREATE TABLE contacts (id INT, account_id INT, email TEXT);"]
            if acc_ids:
                vals = ", ".join(f"({aid}, 'Acc{aid}')" for aid in acc_ids)
                stmts.append(f"INSERT INTO accounts VALUES {vals};")
            n_con = rng.randint(0, 8)
            if n_con:
                cvals = []
                for cid in range(1, n_con + 1):
                    aid_choice = rng.choice([None] + (acc_ids if acc_ids else [None]))
                    aid_sql = "NULL" if aid_choice is None else str(aid_choice)
                    cvals.append(f"({cid}, {aid_sql}, 'c{cid}@x.com')")
                stmts.append(f"INSERT INTO contacts VALUES {', '.join(cvals)};")
            inputs.append(" ".join(stmts))
        elif concept_tag == "sf_bulk_contact_dedupe":
            ex = rng.sample(["a@x.com", "B@Y.com", "c@z.com"], rng.randint(0, 3))
            batch = []
            for j in range(rng.randint(0, 8)):
                em = rng.choice([None, "", "  ", "a@x.com", "A@X.COM", "b@y.com", "new1@x.com", "NEW1@x.com", "new2@x.com"])
                batch.append({"id": f"C{j}", "email": em})
            inputs.append(json.dumps({"existing_emails": ex, "batch": batch}))
        elif concept_tag == "sf_group_contacts_by_account":
            cs = []
            for j in range(rng.randint(0, 8)):
                cs.append({"account_id": rng.choice([None, "", "A1", "A2", "A3"]), "name": f"N{j}"})
            inputs.append(json.dumps(cs))
        elif concept_tag == "sf_lead_validation_dedupe":
            ls = []
            for j in range(rng.randint(0, 8)):
                ls.append({
                    "id": f"L{j}",
                    "lead_source": rng.choice(["Web", "Phone", "Referral"]),
                    "phone": rng.choice([None, "", "  ", "12345"]),
                    "email": rng.choice([None, "", "a@x.com", "A@X.COM", "b@y.com"]),
                })
            inputs.append(json.dumps(ls))
    return inputs


def validate_all(use_docker: bool = False, random_oracle_count: int = 200) -> list[str]:
    errors: list[str] = []
    facts = load_facts()
    if len(facts) < 52:
        errors.append(f"Expected 52 facts F01-F52 in FACTS.md, found {len(facts)}")

    track = get_track("salesforce_developer")
    valid_skills = {name for name, _ in track.taxonomy}

    mcqs = json.loads(MCQ_PATH.read_text(encoding="utf-8"))
    theories = json.loads(THEORY_PATH.read_text(encoding="utf-8"))
    codings = json.loads(CODING_PATH.read_text(encoding="utf-8"))

    cited_facts: set[str] = set()
    seen_mcq_hashes: dict[str, int] = {}
    approved_topic_counts: dict[str, int] = {}
    pending_count = 0

    for idx, q in enumerate(mcqs):
        status = q.get("review_status", "approved")
        sf = q.get("source_fact", "")
        if status == "approved":
            if sf not in facts:
                errors.append(f"MCQ[{idx}] approved item has invalid source_fact={sf!r}")
            else:
                cited_facts.add(sf)
            topic = q.get("topic", "")
            approved_topic_counts[topic] = approved_topic_counts.get(topic, 0) + 1
        elif status == "pending":
            pending_count += 1
            if not sf.startswith("external:"):
                errors.append(f"MCQ[{idx}] pending item must have source_fact starting with 'external:', got {sf!r}")
        else:
            errors.append(f"MCQ[{idx}] unknown review_status={status!r}")

        if q.get("primary_skill") not in valid_skills:
            errors.append(f"MCQ[{idx}] invalid primary_skill={q.get('primary_skill')!r}")

        opts = q.get("options", [])
        if len(opts) != 4 or len({_norm_text(o) for o in opts}) != 4:
            errors.append(f"MCQ[{idx}] must have 4 distinct options")
        if q.get("correct_index") not in (0, 1, 2, 3):
            errors.append(f"MCQ[{idx}] invalid correct_index={q.get('correct_index')!r}")
        for o in opts:
            if FORBIDDEN_OPTION_RE.search(o):
                errors.append(f"MCQ[{idx}] option contains forbidden all/none of the above: {o!r}")
        if status == "approved" and sf in facts:
            fact_text = facts[sf]
            for o in opts:
                if ABSOLUTE_WORD_RE.search(o) and not ABSOLUTE_WORD_RE.search(fact_text):
                    errors.append(f"MCQ[{idx}] option uses ungrounded absolute word: {o!r}")

        h = hashlib.sha256(_norm_text(q["question_text"]).encode("utf-8")).hexdigest()
        if h in seen_mcq_hashes:
            errors.append(f"MCQ[{idx}] duplicates MCQ[{seen_mcq_hashes[h]}]")
        seen_mcq_hashes[h] = idx

    # Near-duplicate check
    for i in range(len(mcqs)):
        for j in range(i + 1, len(mcqs)):
            sim = _token_jaccard(mcqs[i]["question_text"], mcqs[j]["question_text"])
            if sim >= 0.90:
                errors.append(f"MCQ[{i}] and MCQ[{j}] near-duplicate (jaccard={sim:.2f})")

    for topic, req in REQUIRED_APPROVED_MCQ_TOPICS.items():
        got = approved_topic_counts.get(topic, 0)
        if got < req:
            errors.append(f"Approved MCQ topic {topic} has {got}, requires >= {req}")
    if pending_count < 26:
        errors.append(f"Pending external MCQs={pending_count}, requires >= 26")

    # Theory validation
    scored_theory = [t for t in theories if t.get("is_scored", True)]
    unscored_theory = [t for t in theories if not t.get("is_scored", True)]
    if len(scored_theory) < 30:
        errors.append(f"Scored theory count={len(scored_theory)}, requires >= 30")
    if len(unscored_theory) < 2:
        errors.append(f"Unscored profile theory count={len(unscored_theory)}, requires >= 2")
    for idx, t in enumerate(theories):
        sf = t.get("source_fact", "")
        if sf in facts:
            cited_facts.add(sf)
        elif not sf.startswith("external:"):
            errors.append(f"Theory[{idx}] missing valid source_fact={sf!r}")
        if t.get("skill") not in valid_skills:
            errors.append(f"Theory[{idx}] invalid skill={t.get('skill')!r}")
        kps = t.get("key_points", [])
        if t.get("is_scored", True) and not (3 <= len(kps) <= 5):
            errors.append(f"Theory[{idx}] scored item must have 3-5 key_points, got {len(kps)}")

    # Coding validation
    if len(codings) < 14:
        errors.append(f"Coding count={len(codings)}, requires >= 14")
    seen_concepts: set[str] = set()
    rng = random.Random(42)

    for idx, c in enumerate(codings):
        tag = c.get("concept_tag", "")
        if tag in seen_concepts:
            errors.append(f"Coding[{idx}] duplicate concept_tag={tag!r}")
        seen_concepts.add(tag)
        sf = c.get("source_fact", "")
        if sf in facts:
            cited_facts.add(sf)
        else:
            errors.append(f"Coding[{idx}] invalid source_fact={sf!r}")
        if c.get("primary_skill") not in valid_skills:
            errors.append(f"Coding[{idx}] invalid primary_skill={c.get('primary_skill')!r}")
        samples = c.get("sample_cases", [])
        hidden = c.get("hidden_cases", [])
        if len(samples) != 2:
            errors.append(f"Coding[{idx}] ({tag}) must have 2 sample_cases, got {len(samples)}")
        if not (5 <= len(hidden) <= 8):
            errors.append(f"Coding[{idx}] ({tag}) must have 5-8 hidden_cases, got {len(hidden)}")

        # Subset-safe leak check
        sample_inputs = {s["input"] for s in samples}
        for hcase in hidden:
            hin = hcase["input"]
            if hin and (hin in sample_inputs or (len(hin) > 5 and (hin in c["starter_code"] or hin in c["statement"]))):
                errors.append(f"Coding[{idx}] ({tag}) hidden test input leaked into sample/starter/statement")

        # Run reference_solution on all sample + hidden cases
        for case_idx, case in enumerate(samples + hidden):
            res = _run_case(c["problem_type"], c["reference_solution"], case["input"], use_docker=use_docker)
            if res.status != "OK" or res.stdout.strip() != case["output"].strip():
                errors.append(
                    f"Coding[{idx}] ({tag}) reference_solution failed case {case_idx}: status={res.status} got={res.stdout!r} expected={case['output']!r} err={res.stderr!r}"
                )

        # Starter must fail at least one case
        starter_passed_all = True
        for case in samples + hidden:
            res = _run_case(c["problem_type"], c["starter_code"], case["input"], use_docker=use_docker)
            if res.status != "OK" or res.stdout.strip() != case["output"].strip():
                starter_passed_all = False
                break
        if starter_passed_all:
            errors.append(f"Coding[{idx}] ({tag}) starter_code unexpectedly passed all cases")

        # 200 random inputs against independent oracle
        if random_oracle_count > 0:
            import contextlib
            import io

            compiled_py = (
                compile(c["reference_solution"], f"<{tag}>", "exec")
                if c["problem_type"] == "python"
                else None
            )
            for r_idx, r_in in enumerate(_random_inputs(tag, rng, count=random_oracle_count)):
                oracle_out = _independent_oracle(tag, r_in).strip()
                if compiled_py is not None:
                    buf_out = io.StringIO()
                    orig_stdin = sys.stdin
                    sys.stdin = io.StringIO(r_in)
                    try:
                        with contextlib.redirect_stdout(buf_out):
                            exec(compiled_py, {"__name__": "__main__"})
                    finally:
                        sys.stdin = orig_stdin
                    actual_out = buf_out.getvalue().strip()
                    if actual_out != oracle_out:
                        errors.append(f"Coding[{idx}] ({tag}) oracle mismatch at random input {r_idx}: {actual_out!r} != {oracle_out!r}")
                        break
                else:
                    res = _run_case(c["problem_type"], c["reference_solution"], r_in, use_docker=False)
                    if res.status != "OK" or res.stdout.strip() != oracle_out:
                        errors.append(f"Coding[{idx}] ({tag}) oracle mismatch at random input {r_idx}: {res.stdout!r} != {oracle_out!r}")
                        break

    # Verify all DOCX 1-52 facts are mapped
    missing_facts = sorted(set(facts.keys()) - cited_facts)
    if missing_facts:
        errors.append(f"Unmapped DOCX facts in content: {missing_facts}")

    # Export review CSV
    CSV_OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_OUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["kind", "index", "topic", "skill", "question_or_title", "options", "correct_answer", "source_fact", "review_status"])
        for idx, q in enumerate(mcqs):
            writer.writerow([
                "mcq",
                idx + 1,
                q["topic"],
                q["primary_skill"],
                q["question_text"],
                " | ".join(q["options"]),
                q["options"][q["correct_index"]],
                q.get("source_fact", ""),
                q.get("review_status", "approved"),
            ])
        for idx, t in enumerate(theories):
            writer.writerow([
                f"theory_{t.get('answer_type', 'text')}",
                idx + 1,
                t["topic"],
                t["skill"],
                t["question_text"],
                "",
                t["model_answer"],
                t.get("source_fact", ""),
                "unscored_profile" if not t.get("is_scored", True) else "approved",
            ])
        for idx, c in enumerate(codings):
            writer.writerow([
                f"coding_{c['problem_type']}",
                idx + 1,
                c["concept_tag"],
                c["primary_skill"],
                c["title"],
                "",
                c["reference_solution"],
                c.get("source_fact", ""),
                c.get("review_status", "approved"),
            ])

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Salesforce Developer content banks.")
    parser.add_argument("--docker-sandbox", action="store_true", help="Execute coding reference/starter in DockerSandboxRunner.")
    parser.add_argument("--random-count", type=int, default=200, help="Random oracle inputs per coding problem.")
    args = parser.parse_args()

    errs = validate_all(use_docker=args.docker_sandbox, random_oracle_count=args.random_count)
    if errs:
        print(f"VALIDATION FAILED ({len(errs)} error(s)):")
        for e in errs:
            print(f"  - {e}")
        return 1
    print(f"VALIDATION PASSED: 0 errors. Review CSV exported to {CSV_OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
