"""Phase 0 read-only evidence collector for Bug Sweep defects D1-D13."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodeSnapshot, CodingProblem, CodingRunLog
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.job import BackgroundJob
from app.models.mcq import CandidateMCQ, GenerationAttempt, MCQQuestion
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.sandbox import DockerSandboxRunner


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_@]+", (text or "").lower()))


def main() -> int:
    db = SessionLocal()
    out: list[str] = ["# Phase 0 Bug Sweep Evidence Report", ""]
    try:
        cand = db.query(Candidate).filter(Candidate.id == 3004).first()
        assert cand is not None, "Candidate 3004 not found"
        sess = db.query(ExamSession).filter(ExamSession.candidate_id == cand.id).first()
        assert sess is not None, "ExamSession for 3004 not found"

        out.append(f"## Target Candidate: id={cand.id} ({cand.full_name}, track={cand.track}, status={cand.exam_status})")
        out.append(f"- Created: `{cand.created_at}` | Resume status: `{cand.resume_status}`")
        out.append("")

        # --- D1: Job Timeline & Ollama ---
        out.append("## D1: Job Timeline, Concurrency & Ollama")
        win_start = cand.created_at - timedelta(minutes=10)
        win_end = cand.created_at + timedelta(minutes=45)
        jobs = (
            db.query(BackgroundJob)
            .filter(BackgroundJob.created_at >= win_start, BackgroundJob.created_at <= win_end)
            .order_by(BackgroundJob.id.asc())
            .all()
        )
        out.append("| Job ID | Candidate | Type | Status | Enqueued | Started | Finished | Queue Wait (s) | Run (s) |")
        out.append("| ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: |")
        for j in jobs:
            qw = (j.started_at - j.created_at).total_seconds() if (j.started_at and j.created_at) else None
            rt = (j.finished_at - j.started_at).total_seconds() if (j.finished_at and j.started_at) else None
            out.append(
                f"| {j.id} | {j.candidate_id} | `{j.job_type}` | `{j.status}` | "
                f"`{j.created_at}` | `{j.started_at}` | `{j.finished_at}` | "
                f"{f'{qw:.2f}' if qw is not None else 'N/A'} | {f'{rt:.2f}' if rt is not None else 'N/A'} |"
            )

        ollama_log = Path(os.path.expandvars(r"%LOCALAPPDATA%\Ollama\server.log"))
        out.append(f"\n- Ollama log path: `{ollama_log}` (exists={ollama_log.exists()})")
        if ollama_log.exists():
            lines = ollama_log.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
            model_events = [ln for ln in lines if any(k in ln.lower() for k in ("load", "unload", "runner", "qwen", "nomic", "2026-12-21"))]
            out.append(f"- Recent Ollama log lines matching load/unload/2026-12-21: `{len(model_events)}`")
            for ln in model_events[-12:]:
                out.append(f"  - `{ln[:180]}`")
        out.append("")

        # --- D2: Generation Attempts & 12 Technical MCQ Provenance ---
        out.append("## D2: Resume MCQ Generation & Provenance (12 Technical MCQs)")
        out.append(f"- `mcq_generation_report_json`: `{cand.mcq_generation_report_json}`")
        attempts = db.query(GenerationAttempt).filter(GenerationAttempt.candidate_id == cand.id).order_by(GenerationAttempt.id.asc()).all()
        out.append(f"- `generation_attempts` count: **{len(attempts)}**")
        for a in attempts:
            out.append(f"  - Attempt id={a.id} num={a.attempt_number} strategy=`{a.prompt_strategy}` parse_ok=`{a.parse_ok}` accepted={a.accepted} duration_ms={a.duration_ms} reason=`{a.rejected_reason}` created=`{a.created_at}`")

        parsed = json.loads(cand.parsed_resume_json or "{}")
        resume_skills = [str(s).lower() for s in parsed.get("skills", [])]
        resume_projects = [str(p.get("name", "")).lower() for p in parsed.get("projects", []) if isinstance(p, dict)]
        resume_terms = set(resume_skills)
        for p in parsed.get("projects", []):
            if isinstance(p, dict):
                resume_terms |= _tokens(p.get("name", "")) | _tokens(" ".join(p.get("technologies_used", [])))

        cm_rows = (
            db.query(CandidateMCQ, MCQQuestion)
            .join(MCQQuestion, CandidateMCQ.question_id == MCQQuestion.id)
            .filter(CandidateMCQ.candidate_id == cand.id, CandidateMCQ.section_type == "technical_mcq")
            .order_by(CandidateMCQ.order_index.asc())
            .all()
        )
        bank_texts = [
            (q.id, _tokens(q.question_text))
            for q in db.query(MCQQuestion).filter(MCQQuestion.track == cand.track, MCQQuestion.source_type == "bank").all()
        ]
        out.append("\n| # | CM_ID | Q_ID | source_type | Resume Match | Max Bank Jaccard | Text (truncated) |")
        out.append("| ---: | ---: | ---: | --- | --- | ---: | --- |")
        for cm, q in cm_rows:
            q_toks = _tokens(q.question_text)
            matched_terms = sorted(t for t in resume_terms if len(t) >= 3 and t in q.question_text.lower())
            max_j = 0.0
            for bid, btoks in bank_texts:
                if bid == q.id or not q_toks or not btoks:
                    continue
                j = len(q_toks & btoks) / len(q_toks | btoks)
                if j > max_j:
                    max_j = j
            txt_short = q.question_text.replace("\n", " ").replace("|", "/")[:90]
            out.append(f"| {cm.order_index} | {cm.id} | {q.id} | `{cm.source_type}` / `{q.source_type}` | {matched_terms[:4]} | {max_j:.2f} | {txt_short} |")
        out.append("")

        # --- D3, D4, D5, D6: Theory ---
        out.append("## D3, D4, D5, D6: Theory Rows, Arithmetic, and Deadlines")
        out.append(f"- `ExamSession.theory_target_count`: `{sess.theory_target_count}`")
        out.append(f"- `ExamSession.theory_score`: `{sess.theory_score}` | `theory_max_score`: `{sess.theory_max_score}`")
        out.append(f"- `ExamSession.theory_started_at`: `{sess.theory_started_at}` | `theory_deadline_at`: `{sess.theory_deadline_at}` | `theory_submitted_at`: `{sess.theory_submitted_at}`")
        t_rows = (
            db.query(CandidateTheoryAnswer, TheoryQuestion)
            .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
            .filter(CandidateTheoryAnswer.candidate_id == cand.id)
            .order_by(CandidateTheoryAnswer.order_index.asc())
            .all()
        )
        out.append(f"- Total `CandidateTheoryAnswer` rows: **{len(t_rows)}**")
        out.append("\n| # | AnsID | QID | is_scored | answer_type | status | pass1 | pass2 | final_score | max_score | flags | updated_at | submitted_at |")
        out.append("| ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |")
        scored_sum = 0.0
        scored_max = 0.0
        for ans, tq in t_rows:
            if tq.is_scored:
                scored_sum += float(ans.final_score or 0.0)
                scored_max += float(ans.max_score or 0.0)
            out.append(
                f"| {ans.order_index} | {ans.id} | {tq.id} | `{tq.is_scored}` | `{tq.answer_type}` | `{ans.status}` | "
                f"{ans.pass1_score} | {ans.pass2_score} | {ans.final_score} | {ans.max_score} | `{ans.flags_json}` | `{ans.updated_at}` | `{ans.submitted_at}` |"
            )
        out.append(f"\n- Recomputed sum of scored `final_score`: **{scored_sum:.4f}** / **{scored_max:.4f}** ({(scored_sum / scored_max * 100.0) if scored_max else 0:.2f}%)")
        out.append("")

        # --- D7, D8, D9: Coding & Sandbox Replay ---
        out.append("## D7, D8, D9: Coding Submissions, Test Results & Problem 3 Replay")
        ccps = (
            db.query(CandidateCodingProblem, CodingProblem)
            .join(CodingProblem, CandidateCodingProblem.problem_id == CodingProblem.id)
            .filter(CandidateCodingProblem.candidate_id == cand.id)
            .order_by(CandidateCodingProblem.order_index.asc())
            .all()
        )
        runner = DockerSandboxRunner()
        for ccp, cp in ccps:
            runs = db.query(CodingRunLog).filter(CodingRunLog.candidate_id == cand.id, CodingRunLog.problem_id == cp.id).count()
            snaps = db.query(CodeSnapshot).filter(CodeSnapshot.candidate_id == cand.id, CodeSnapshot.problem_id == cp.id).count()
            out.append(f"### Problem {ccp.order_index}: `{cp.title}` (id={cp.id}, type=`{cp.problem_type}`, concept=`{cp.concept_tag}`)")
            out.append(f"- Stored: `hidden_passed={ccp.hidden_passed}`, `hidden_total={ccp.hidden_total}`, `score_percent={ccp.score_percent}`, `runs={runs}`, `snapshots={snaps}`")
            out.append(f"- `test_results_json` (first 400 chars): `{str(ccp.test_results_json)[:400]}`")
            if ccp.order_index == 3 or "lead" in cp.title.lower():
                cases = json.loads(cp.sample_cases_json or "[]") + json.loads(cp.hidden_cases_json or "[]")
                out.append(f"- **Replay in real DockerSandboxRunner ({len(cases)} cases):**")
                out.append("| Case | Input (trunc) | Expected | Candidate Actual | Cand Status | Ref Actual | Ref Status |")
                out.append("| ---: | --- | --- | --- | --- | --- | --- |")
                for c_idx, case in enumerate(cases):
                    cin = case["input"]
                    cexp = case["output"].strip()
                    if cp.problem_type == "sql":
                        rc = runner.run_sql(ccp.submitted_code or "", cin)
                        rr = runner.run_sql(cp.reference_solution or "", cin)
                    else:
                        rc = runner.run_python(ccp.submitted_code or "", cin)
                        rr = runner.run_python(cp.reference_solution or "", cin)
                    out.append(
                        f"| {c_idx+1} | `{cin[:45].replace('|','/')}` | `{cexp[:30]}` | `{rc.stdout[:30]}` | `{rc.status}` ({rc.stderr[:40]}) | `{rr.stdout[:30]}` | `{rr.status}` |"
                    )
        out.append("")

        # --- D10: Integrity Events ---
        out.append("## D10: Raw Integrity Events (`tab_switch_events`)")
        evs = db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand.id).order_by(TabSwitchEvent.id.asc()).all()
        out.append(f"- Total events: **{len(evs)}**")
        out.append("| ID | round_name | event_type | duration_ms | occurred_at | details |")
        out.append("| ---: | --- | --- | ---: | --- | --- |")
        for ev in evs:
            out.append(f"| {ev.id} | `{ev.round_name}` | `{ev.event_type}` | {ev.duration_ms} | `{ev.occurred_at}` | `{ev.details}` |")
        out.append("")

        # --- Other Tracks Check ---
        out.append("## Other-Track Comparison Exams")
        for tr in ("python", "data_analyst", "ai_data_science"):
            oc = db.query(Candidate).filter(Candidate.track == tr).order_by(Candidate.is_synthetic.asc(), Candidate.id.desc()).first()
            if oc:
                osess = db.query(ExamSession).filter(ExamSession.candidate_id == oc.id).first()
                th_cnt = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == oc.id).count()
                out.append(
                    f"- `{tr}`: id={oc.id} synthetic={oc.is_synthetic} status=`{oc.exam_status}` "
                    f"theory_rows={th_cnt} theory_score={osess.theory_score if osess else None}/{osess.theory_max_score if osess else None}"
                )
            else:
                out.append(f"- `{tr}`: No candidate found in portal.db")

        rep_path = ROOT / "reports" / "bug_sweep" / "phase0_evidence.md"
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"Wrote Phase 0 evidence report to {rep_path}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
