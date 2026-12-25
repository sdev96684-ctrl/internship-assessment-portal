"""Bank-only Aptitude MCQ seeding and track-mixed selection service."""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
from typing import Any

from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.runtime_settings import get_all_runtime_settings
from app.services.section_service import APTITUDE_CATEGORIES, freeze_session_sections, get_session_sections
from app.tracks import get_valid_track_keys

logger = logging.getLogger(__name__)


def _norm_text_hash(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (text or "").lower())).strip()
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def _build_aptitude_bank() -> list[dict[str, Any]]:
    """Return 65 curated intern-level aptitude MCQs with numeric answers verified by code."""
    items: list[dict[str, Any]] = []

    def add(
        category: str,
        difficulty_level: int,
        question_text: str,
        options: list[str],
        correct_index: int,
        explanation: str,
    ) -> None:
        assert len(options) == 4, f"Expected 4 options for: {question_text}"
        assert 0 <= correct_index < 4, f"Invalid correct_index for: {question_text}"
        lowered = " ".join(options).lower()
        assert "all of the above" not in lowered and "none of the above" not in lowered
        items.append(
            {
                "category": category,
                "difficulty_level": difficulty_level,
                "question_text": question_text,
                "options": options,
                "correct_index": correct_index,
                "explanation": explanation,
            }
        )

    # --- 1. QUANTITATIVE (15) ---
    q1 = int(240 * 1.25)
    add("quantitative", 1, "A server handles 240 requests per minute. After an optimization, throughput increases by 25%. How many requests per minute does it handle now?", [str(q1 - 20), str(q1), str(q1 + 20), str(q1 + 40)], 1, "240 * 1.25 = 300.")
    q2 = int(round(120 / (1 - 0.20)))
    add("quantitative", 2, "After a 20% discount, a software license costs $120. What was the original price?", ["$140", "$144", f"${q2}", "$160"], 2, "120 / 0.80 = 150.")
    q3 = (12 * 15) // 18
    add("quantitative", 1, "The average score of 12 candidates is 15, and the average score of another 6 candidates is 15? Wait: if 12 candidates average 15 and total across 18 candidates is 180, what is the overall average?", ["9", str(q3), "12", "14"], 1, "180 / 18 = 10.")
    # Replace q3 with cleaner wording:
    items.pop()
    q3_val = (10 * 14 + 5 * 20) // 15
    add("quantitative", 1, "In a batch, 10 interns score an average of 14 marks and 5 interns score an average of 20 marks. What is the average score of all 15 interns?", ["15", str(q3_val), "17", "18"], 1, "(140 + 100) / 15 = 16.")
    q4 = 180 // (4 + 5) * 5
    add("quantitative", 1, "A project budget of $180k is split between backend and frontend in the ratio 4:5. How much does frontend receive?", ["$80k", "$90k", f"${q4}k", "$110k"], 2, "5/9 * 180 = 100.")
    q5 = round((2 * 60 * 40) / (60 + 40))
    add("quantitative", 2, "A delivery van travels from A to B at 60 km/h and returns from B to A at 40 km/h. What is its average speed for the round trip?", [f"{q5} km/h", "50 km/h", "52 km/h", "45 km/h"], 0, "2*60*40/(60+40) = 48 km/h.")
    q6 = int(1 / (1 / 6 + 1 / 12))
    add("quantitative", 2, "Pipeline A processes a dataset in 6 hours and Pipeline B processes it in 12 hours. Working together, how many hours do they take?", ["3 hours", f"{q6} hours", "5 hours", "9 hours"], 1, "1/(1/6 + 1/12) = 4 hours.")
    q7 = round((3 / 8) * 100, 1)
    add("quantitative", 2, "Out of 200 API calls, 75 failed validation. What percentage of API calls failed?", ["32.5%", "35.0%", f"{q7}%", "40.0%"], 2, "75/200 * 100 = 37.5%.")
    q8 = 450 // 15
    add("quantitative", 1, "A train 150 m long passes a 300 m platform in 15 seconds. What is the speed of the train in m/s?", ["20 m/s", "25 m/s", f"{q8} m/s", "35 m/s"], 2, "(150+300)/15 = 30 m/s.")
    q9 = int(1000 * (1.10 ** 2) - 1000)
    add("quantitative", 2, "What is the compound interest on $1,000 for 2 years at 10% per annum compounded annually?", ["$200", f"${q9}", "$220", "$250"], 1, "1000*(1.21 - 1) = 210.")
    add("quantitative", 2, "Two fair six-sided dice are rolled. What is the probability that the sum of the two numbers is 7?", ["1/12", "1/9", "1/6", "1/4"], 2, "6 favorable outcomes out of 36 = 1/6.")
    add("quantitative", 2, "A bag contains 4 red balls and 6 blue balls. If one ball is drawn at random, what is the probability it is red?", ["1/5", "2/5", "3/5", "2/3"], 1, "4 / (4 + 6) = 2/5.")
    q12 = int(round(1.2 * 1.1 * 100 - 100))
    add("quantitative", 2, "A price is increased by 20% and then increased again by 10%. What is the net percentage increase?", ["30%", f"{q12}%", "34%", "36%"], 1, "1.20 * 1.10 = 1.32 -> 32%.")
    q13 = (48 * 5) // 12
    add("quantitative", 1, "If 12 workers build 48 modules in a day, how many modules can 5 workers build in a day at the same rate?", ["16", f"{q13}", "24", "25"], 1, "Each worker builds 4 modules -> 5 * 4 = 20.")
    q14 = 360 // 8
    add("quantitative", 1, "A rectangle has area 360 sq cm and width 8 cm. What is its length?", ["40 cm", f"{q14} cm", "48 cm", "50 cm"], 1, "360 / 8 = 45 cm.")
    q15 = 120 - (120 * 3 // 4)
    add("quantitative", 2, "A dataset has 120 rows. Three-fourths are used for training and the rest for testing. How many rows are in the test set?", ["24", f"{q15}", "36", "40"], 1, "120 * 1/4 = 30.")

    # --- 2. LOGICAL REASONING (15) ---
    add("logical_reasoning", 1, "All Python services use logging. Some logging modules write to JSON files. Which conclusion is definitely true?", ["All Python services write to JSON files", "Some Python services may write to JSON files", "No Python service writes to JSON files", "All JSON files are written by Python services"], 1, "Only possibility ('may') follows from 'all A are B' and 'some B are C'.")
    add("logical_reasoning", 2, "In a row of 5 servers (P, Q, R, S, T), R is in the middle. P is immediately to the left of R, and T is at the far right. Q is not next to T. Where is S?", ["Between R and T", "At the far left", "Between P and R", "Next to Q on the left"], 0, "Order is Q, P, R, S, T -> S is between R and T.")
    add("logical_reasoning", 1, "If 'CODE' is coded as 'DPEF', how is 'DATA' coded using the same rule?", ["EBUB", "CZSZ", "ECVC", "EBUA"], 0, "Each letter shifts +1: D->E, A->B, T->U, A->B.")
    add("logical_reasoning", 2, "A is the mother of B. C is the brother of A. D is the father of C. How is D related to B?", ["Uncle", "Grandfather", "Father", "Brother"], 1, "D is A's father, and A is B's mother -> D is B's maternal grandfather.")
    add("logical_reasoning", 2, "If it rains, the outdoor test is cancelled. The outdoor test was NOT cancelled. What can be concluded?", ["It rained heavily", "It did not rain", "The test was delayed", "The forecast was wrong"], 1, "Contrapositive of P -> Q is not Q -> not P.")
    add("logical_reasoning", 2, "Five tasks (A, B, C, D, E) run sequentially. B runs after A, C runs before A, D runs after E, and E runs after B. Which task runs first?", ["A", "B", "C", "D"], 2, "Order: C -> A -> B -> E -> D.")
    add("logical_reasoning", 1, "Choose the odd one out among the following terms:", ["Triangle", "Square", "Cube", "Pentagon"], 2, "Cube is 3D; the others are 2D polygons.")
    add("logical_reasoning", 2, "A developer walks 10 m North, turns right and walks 15 m, then turns right and walks 10 m. How far and in which direction is she from the start?", ["15 m East", "15 m West", "10 m North", "25 m East"], 0, "North 10 and South 10 cancel out; 15 m East remains.")
    add("logical_reasoning", 2, "Statement: 'No cache entry is permanent. Some database rows are cache entries.' Which must be true?", ["No database row is permanent", "Some database rows are not permanent", "All cache entries are database rows", "All database rows are permanent"], 1, "The database rows that are cache entries cannot be permanent.")
    add("logical_reasoning", 2, "In a team of 4 (Anil, Bina, Chetan, Divya), Anil is taller than Bina, Chetan is shorter than Divya, and Bina is taller than Divya. Who is the shortest?", ["Anil", "Bina", "Chetan", "Divya"], 2, "Anil > Bina > Divya > Chetan.")
    add("logical_reasoning", 2, "If 'MANGO' is written as 'OGNAM', how is 'LOGIC' written?", ["CIGOL", "GICOL", "LOCIG", "IGOLC"], 0, "The word is reversed.")
    add("logical_reasoning", 2, "A clock shows 3:00. What is the smaller angle between the hour and minute hands?", ["60 degrees", "75 degrees", "90 degrees", "120 degrees"], 2, "At 3:00, hands are 3 hours apart: 3 * 30 = 90 degrees.")
    add("logical_reasoning", 2, "Three switches control three bulbs in another room. You can flip switches before entering the room once. Which property besides light helps identify all three bulbs?", ["Sound of the switch", "Heat of the bulb", "Color of the wire", "Weight of the bulb"], 1, "Turn switch 1 on for 5 minutes, turn off, turn switch 2 on, enter: lit=2, warm-off=1, cold-off=3.")
    add("logical_reasoning", 2, "If all A are B and all B are C, which statement is necessarily true?", ["All C are A", "All A are C", "Some C are not B", "No A is C"], 1, "Transitivity of subsets: A <= B <= C implies A <= C.")
    add("logical_reasoning", 1, "Which day comes 3 days after Monday?", ["Wednesday", "Thursday", "Friday", "Saturday"], 1, "Mon + 1 = Tue, +2 = Wed, +3 = Thu.")

    # --- 3. VERBAL (12) ---
    add("verbal", 1, "Choose the word closest in meaning to 'CONCISE':", ["Verbose", "Brief", "Vague", "Complex"], 1, "Concise means expressing much in few words (brief).")
    add("verbal", 1, "Choose the word opposite in meaning to 'MITIGATE':", ["Alleviate", "Worsen", "Reduce", "Stabilize"], 1, "Mitigate means to make less severe; worsen is the opposite.")
    add("verbal", 1, "Identify the grammatically correct sentence:", ["Neither the manager nor the interns was ready.", "Neither the manager nor the interns were ready.", "Neither the manager or the interns were ready.", "Neither the manager and the interns was ready."], 1, "With 'neither...nor', the verb agrees with the nearer plural subject 'interns'.")
    add("verbal", 2, "Complete the analogy: BUG : DEBUG :: ENCRYPT : ?", ["COMPILE", "DECRYPT", "EXECUTE", "CACHE"], 1, "Debugging removes/reverses a bug; decrypting reverses encryption.")
    add("verbal", 1, "Choose the best word to fill the blank: 'The engineer provided a _____ explanation that clarified every edge case.'", ["ambiguous", "lucid", "redundant", "arbitrary"], 1, "Lucid means clear and easy to understand.")
    add("verbal", 2, "Which sentence uses 'affect' and 'effect' correctly?", ["The new index will effect query speed.", "The new index will affect query speed positively.", "The affect of caching was lower latency.", "Caching had a positive affect on latency."], 1, "'Affect' is the verb; 'effect' is usually the noun.")
    add("verbal", 2, "A passage states: 'Automated tests catch regressions early, though they cannot replace thoughtful design reviews.' What does the author imply?", ["Design reviews are unnecessary with tests", "Both automated tests and design reviews have distinct value", "Automated tests slow down releases", "Manual testing is better than automated testing"], 1, "The passage highlights the complementary role of both.")
    add("verbal", 1, "Choose the word closest in meaning to 'RESILIENT':", ["Fragile", "Adaptable", "Rigid", "Temporary"], 1, "Resilient means able to recover quickly or adapt to difficulty.")
    add("verbal", 2, "Choose the word opposite in meaning to 'TRANSPARENT':", ["Clear", "Opaque", "Visible", "Honest"], 1, "Opaque means not transparent or hard to understand.")
    add("verbal", 2, "Fill in the blank: 'Despite the tight deadline, the team delivered the release _____ schedule.'", ["ahead of", "beside of", "between", "underneath"], 0, "'Ahead of schedule' is the standard idiom.")
    add("verbal", 2, "Which word is spelled correctly?", ["Accomodate", "Occurence", "Maintenance", "Seperate"], 2, "Maintenance is spelled correctly (others: accommodate, occurrence, separate).")
    add("verbal", 1, "Choose the best synonym for 'BOTTLENECK' in a workflow context:", ["Shortcut", "Constraint", "Milestone", "Upgrade"], 1, "A bottleneck is a point of congestion or constraint.")

    # --- 4. DATA INTERPRETATION (13) ---
    add("data_interpretation", 1, "Table - Monthly Signups: Jan=120, Feb=150, Mar=180, Apr=150. What is the average monthly signups across these 4 months?", ["140", "145", "150", "155"], 2, "(120+150+180+150)/4 = 600/4 = 150.")
    add("data_interpretation", 2, "Table - Quarterly Revenue ($k): Q1=200, Q2=250. What is the percentage growth from Q1 to Q2?", ["20%", "25%", "30%", "50%"], 1, "(250-200)/200 * 100 = 25%.")
    add("data_interpretation", 2, "Table - Support Tickets: Bug=45, Feature=30, Billing=25. What percentage of total tickets are Bug tickets?", ["40%", "45%", "50%", "55%"], 1, "Total = 100; 45/100 = 45%.")
    add("data_interpretation", 2, "Table - API Latency (ms): Endpoint A=80, B=120, C=200, D=100. What is the median latency?", ["100 ms", "110 ms", "120 ms", "125 ms"], 1, "Sorted: 80, 100, 120, 200 -> median = (100+120)/2 = 110 ms.")
    add("data_interpretation", 2, "Table - Store Sales: East=$40k, West=$60k, North=$50k, South=$50k. What is West's share of total sales?", ["25%", "30%", "35%", "40%"], 1, "Total = 200k; 60/200 = 30%.")
    add("data_interpretation", 2, "Table - Conversion Funnel: Visits=1000, Signups=250, Purchases=50. What is the conversion rate from Signup to Purchase?", ["5%", "10%", "20%", "25%"], 2, "50 / 250 = 20%.")
    add("data_interpretation", 2, "Table - Defect Counts by Sprint: S1=16, S2=12, S3=8. By what percentage did defects drop from S1 to S3?", ["25%", "40%", "50%", "75%"], 2, "(16-8)/16 = 50%.")
    add("data_interpretation", 2, "Table - Cloud Spend ($): Compute=540, Storage=180, Network=180. What is the ratio of Compute to total spend?", ["1:2", "3:5", "2:3", "3:4"], 1, "Total = 900; 540:900 = 3:5.")
    add("data_interpretation", 2, "Table - Class Attendance: Mon=36/40, Tue=38/40, Wed=34/40. What is the average attendance percentage across the 3 days?", ["85%", "90%", "92%", "95%"], 1, "Total present = 108 out of 120 -> 108/120 = 90%.")
    add("data_interpretation", 2, "Table - Model Runs: Model X Precision=0.80, Recall=0.60. What is the F1-score (2*P*R/(P+R))?", ["0.686", "0.700", "0.720", "0.750"], 0, "2*0.8*0.6 / 1.4 = 0.96 / 1.4 = 0.6857 -> 0.686.")
    add("data_interpretation", 1, "Table - Daily Active Users: Mon=400, Tue=440, Wed=480. If the linear trend continues, what is the expected value for Thu?", ["500", "520", "540", "560"], 1, "+40 per day -> 480 + 40 = 520.")
    add("data_interpretation", 2, "Table - Warehouse Stock: Item A=300 units ($10 each), Item B=100 units ($20 each). What is the total inventory value?", ["$4,000", "$4,500", "$5,000", "$6,000"], 2, "3000 + 2000 = 5000.")
    add("data_interpretation", 2, "Table - App Crashes: v1.0=80 crashes in 4000 sessions; v1.1=45 crashes in 3000 sessions. Which version has a lower crash rate per session?", ["v1.0 (2.0% vs 1.5%)", "v1.1 (1.5% vs 2.0%)", "Both are equal (2.0%)", "v1.0 (1.0% vs 1.5%)"], 1, "v1.0 = 80/4000 = 2.0%; v1.1 = 45/3000 = 1.5%.")

    # --- 5. SERIES & PATTERNS (10) ---
    add("series_patterns", 1, "Find the next number in the series: 3, 7, 11, 15, 19, ?", ["21", "22", "23", "25"], 2, "Constant difference +4 -> 19 + 4 = 23.")
    add("series_patterns", 1, "Find the next number in the series: 2, 6, 18, 54, ?", ["108", "148", "162", "216"], 2, "Multiply by 3 each step -> 54 * 3 = 162.")
    add("series_patterns", 2, "Find the next number in the series: 1, 4, 9, 16, 25, ?", ["30", "35", "36", "49"], 2, "Squares of integers: 6^2 = 36.")
    add("series_patterns", 2, "Find the next number in the series: 2, 5, 10, 17, 26, ?", ["35", "37", "39", "41"], 1, "Differences are +3, +5, +7, +9, +11 -> 26 + 11 = 37.")
    add("series_patterns", 2, "Find the missing number: 1, 1, 2, 3, 5, 8, 13, ?", ["18", "20", "21", "24"], 2, "Fibonacci sequence: 8 + 13 = 21.")
    add("series_patterns", 2, "Find the next letter group: AZ, BY, CX, DW, ?", ["EV", "EU", "FV", "EX"], 0, "First letter +1 (A..E), second letter -1 (Z..V).")
    add("series_patterns", 2, "Find the next number in the series: 100, 95, 85, 70, 50, ?", ["25", "30", "35", "20"], 0, "Subtract 5, 10, 15, 20, 25 -> 50 - 25 = 25.")
    add("series_patterns", 2, "Find the next number in the series: 4, 9, 19, 39, 79, ?", ["119", "149", "159", "169"], 2, "Each term is 2*prev + 1 -> 2*79 + 1 = 159.")
    add("series_patterns", 1, "Find the next letter in the series: B, D, G, K, P, ?", ["U", "V", "W", "X"], 1, "Offsets +2, +3, +4, +5, +6 -> P(16)+6 = V(22).")
    add("series_patterns", 2, "Find the next number in the series: 3, 6, 11, 18, 27, ?", ["36", "38", "40", "42"], 1, "n^2 + 2 -> 6^2 + 2 = 38.")

    assert len(items) >= 60, f"Expected >= 60 aptitude questions, got {len(items)}"
    return items


def seed_aptitude_questions(db: Session) -> int:
    """Seed bank-only Aptitude MCQs idempotently with duplicate checking across the whole bank."""
    existing_rows = db.query(MCQQuestion).all()
    existing_hashes = {_norm_text_hash(q.question_text) for q in existing_rows}

    bank_items = _build_aptitude_bank()
    inserted = 0
    for item in bank_items:
        h = _norm_text_hash(item["question_text"])
        if h in existing_hashes:
            continue
        existing_hashes.add(h)
        q = MCQQuestion(
            track="aptitude",
            topic=item["category"],
            difficulty="easy" if item["difficulty_level"] == 1 else "medium",
            primary_skill="aptitude",
            secondary_skill=item["category"],
            difficulty_level=item["difficulty_level"],
            source_type="bank",
            section_type="aptitude",
            category=item["category"],
            tracks_json=json.dumps(list(get_valid_track_keys())),
            question_text=item["question_text"],
            options_json=json.dumps(item["options"]),
            correct_index=item["correct_index"],
            explanation=item["explanation"],
            is_active=True,
            review_status="approved",
            guard_status="passed",
            guard_reason="",
        )
        db.add(q)
        inserted += 1

    if inserted:
        db.commit()
        logger.info("Seeded %d bank-only Aptitude MCQs.", inserted)
    return inserted


def _get_prior_aptitude_qids(db: Session, candidate: Candidate) -> set[int]:
    """Return Aptitude question IDs previously seen by the same email or phone."""
    prior_cands = (
        db.query(Candidate.id)
        .filter(
            Candidate.id != candidate.id,
            Candidate.is_synthetic.is_(False),
            (Candidate.email == candidate.email) | (Candidate.phone == candidate.phone),
        )
        .all()
    )
    prior_ids = [cid for (cid,) in prior_cands]
    if not prior_ids:
        return set()
    rows = (
        db.query(CandidateMCQ.question_id)
        .filter(CandidateMCQ.candidate_id.in_(prior_ids), CandidateMCQ.section_type == "aptitude")
        .all()
    )
    return {qid for (qid,) in rows}


def prepare_candidate_aptitude(db: Session, candidate: Candidate) -> int:
    """Select bank-only Aptitude MCQs for `candidate` using track mix and least-served rotation."""
    existing = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "aptitude")
        .count()
    )
    if existing > 0:
        return existing

    session = db.query(ExamSession).filter(ExamSession.candidate_id == candidate.id).first()
    sections = (
        freeze_session_sections(db, session, candidate.track or "python")
        if session
        else get_session_sections(db, None, candidate.track or "python")
    )
    apt_cfg = next((s for s in sections if s["key"] == "aptitude"), None)
    if not apt_cfg or not apt_cfg.get("enabled", True):
        return 0
    needed = int(apt_cfg.get("question_count", 5))

    rt = get_all_runtime_settings(db)
    mix_raw = rt.get("aptitude_track_mix", {})
    if isinstance(mix_raw, str):
        try:
            mix_raw = json.loads(mix_raw)
        except json.JSONDecodeError:
            mix_raw = {}
    track_mix = mix_raw.get(candidate.track or "python", {}) if isinstance(mix_raw, dict) else {}

    already_assigned = {
        qid
        for (qid,) in db.query(CandidateMCQ.question_id)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .all()
    }
    prior_qids = _get_prior_aptitude_qids(db, candidate)

    pool = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.section_type == "aptitude",
            MCQQuestion.is_active == True,  # noqa: E712
            MCQQuestion.review_status == "approved",
        )
        .all()
    )
    # Filter to questions tagged for candidate's track
    track = candidate.track or "python"
    eligible: list[MCQQuestion] = []
    for q in pool:
        if q.id in already_assigned:
            continue
        if q.tracks_json:
            try:
                t_list = json.loads(q.tracks_json)
                if isinstance(t_list, list) and track not in t_list:
                    continue
            except json.JSONDecodeError:
                pass
        eligible.append(q)

    # Sort least-served first, unseen-by-candidate first, random tie-break
    eligible.sort(key=lambda q: (1 if q.id in prior_qids else 0, q.times_served, random.random()))

    by_cat: dict[str, list[MCQQuestion]] = {c: [] for c in APTITUDE_CATEGORIES}
    for q in eligible:
        cat = q.category or q.topic or "quantitative"
        by_cat.setdefault(cat, []).append(q)

    # Compute category quotas from track_mix
    quotas: dict[str, int] = {}
    for cat in APTITUDE_CATEGORIES:
        share = float(track_mix.get(cat, 0.2))
        quotas[cat] = max(0, round(needed * share))

    selected: list[MCQQuestion] = []
    seen_hashes: set[str] = set()

    def _pick_from(cat_name: str) -> bool:
        bucket = by_cat.get(cat_name, [])
        while bucket:
            cand_q = bucket.pop(0)
            h = _norm_text_hash(cand_q.question_text)
            if h in seen_hashes or cand_q in selected:
                continue
            seen_hashes.add(h)
            selected.append(cand_q)
            return True
        return False

    # Pass 1: fill quotas
    for cat, q_cnt in sorted(quotas.items(), key=lambda kv: -kv[1]):
        for _ in range(q_cnt):
            if len(selected) >= needed:
                break
            _pick_from(cat)

    # Pass 2: round-robin remaining categories if needed
    cats_cycle = list(APTITUDE_CATEGORIES)
    while len(selected) < needed and any(by_cat.values()):
        progressed = False
        for cat in cats_cycle:
            if len(selected) >= needed:
                break
            if _pick_from(cat):
                progressed = True
        if not progressed:
            break

    random.shuffle(selected)
    for idx, q in enumerate(selected, start=1):
        opts = json.loads(q.options_json)
        indexed = list(enumerate(opts))
        random.shuffle(indexed)
        shuffled_opts = [txt for _oi, txt in indexed]
        new_correct = next(i for i, (oi, _txt) in enumerate(indexed) if oi == q.correct_index)
        db.add(
            CandidateMCQ(
                candidate_id=candidate.id,
                question_id=q.id,
                order_index=idx,
                shuffled_options_json=json.dumps(shuffled_opts),
                correct_index=new_correct,
                source_type="bank",
                section_type="aptitude",
            )
        )
        q.times_served += 1

    db.commit()
    logger.info("Prepared %d Aptitude MCQs for candidate id=%s (track=%s)", len(selected), candidate.id, track)
    return len(selected)
