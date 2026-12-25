"""Question bank seeding, embedding-based de-duplication, and balanced exam assembly."""

import hashlib
import json
import logging
import math
import random
import re
from pathlib import Path
import time

import chromadb
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import BASE_DIR, get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.schemas.mcq import GeneratedMCQ
from app.schemas.resume import ParsedResume
from app.services.llm_client import OllamaClient, OllamaError
from app.services.mcq_generator import generate_resume_mcqs
from app.services.track_guard import (
    GEN_AI_TOPICS,
    check_mcq_rules_and_keywords,
    normalize_topic,
    validate_mcq_exam_assembly,
)
from app.services.track_scope_service import get_track_exam_blueprint, get_track_scope_dict

logger = logging.getLogger(__name__)

AI_DS_TOPICS = (
    "python_numpy_pandas",
    "statistics_probability",
    "ml_fundamentals",
    "ai_concepts",
)


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length numeric vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _token_jaccard_similarity(text_a: str, text_b: str) -> float:
    """Lightweight lexical fallback if Ollama embeddings are unavailable."""
    tokens_a = set(text_a.lower().split())
    tokens_b = set(text_b.lower().split())
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def normalized_text_hash(text: str) -> str:
    """Compute a deterministic SHA-256 hash of normalized alphanumeric tokens."""
    normalized = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def strip_question_template(text: str) -> str:
    """Strip shared project-prefix templates, stock openers, and option letters before embedding."""
    s = (text or "").strip()
    s = re.sub(
        r"^(?:in|for|inside|within|when building|while working on)\s+(?:your|the)\s+[^,?.:]{2,70}?(?:project|service|pipeline|app|application|system|tool|platform)?\s*,\s*",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\s+(?:in|for|within)\s+(?:your|the)\s+[^?.]{2,60}?(?:project|service|pipeline|app|application|system|tool|platform)\??$",
        "?",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"^(?:which of the following|what is the main purpose of|why would you prefer|why use)\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b[A-D]\)\s*", "", s)
    return re.sub(r"\s+", " ", s).strip() or (text or "").strip()


class EmbeddingDeduplicator:
    """
    Two-signal duplicate detector:
      1. Normalized text hash (catches exact/punctuation/casing duplicates in O(1))
      2. Persistent ChromaDB cosine similarity via Ollama nomic-embed-text
    Keeps token Jaccard similarity strictly as a last-resort offline fallback.
    """

    def __init__(
        self,
        threshold: float | None = None,
        client: OllamaClient | None = None,
        persist_dir: Path | None = None,
        ephemeral: bool = False,
    ):
        settings = get_settings()
        self.threshold = threshold if threshold is not None else settings.similarity_threshold
        self.llm = client or OllamaClient()
        self._session_texts: list[str] = []
        self._session_hashes: set[str] = set()
        self._session_qids: set[int] = set()

        if ephemeral:
            self._chroma_client = chromadb.Client()
            self._collection = self._chroma_client.create_collection(
                name=f"exam_dedup_{random.randint(100000, 999999)}",
                metadata={"hnsw:space": "cosine"},
            )
        else:
            target_dir = persist_dir or settings.resolved_chroma_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            self._chroma_client = chromadb.PersistentClient(path=str(target_dir))
            self._collection = self._chroma_client.get_or_create_collection(
                name="accepted_questions",
                metadata={"hnsw:space": "cosine"},
            )
        self._embeddings_available = True

    def is_duplicate_and_add(
        self,
        question_text: str,
        question_id: int | None = None,
        check_global: bool = False,
    ) -> bool:
        """
        Check if `question_text` duplicates any question in the current exam session
        (and across all historical accepted questions when `check_global=True`).
        """
        text_hash = normalized_text_hash(question_text)
        if text_hash in self._session_hashes:
            return True

        if question_id is not None and question_id in self._session_qids:
            return True

        if self._embeddings_available:
            try:
                doc_id = f"q_{question_id}" if question_id is not None else text_hash
                vec = None
                already_cached = False
                if question_id is not None:
                    got = self._collection.get(ids=[doc_id], include=["embeddings"])
                    embs = got.get("embeddings") if got else None
                    if embs is not None and len(embs) > 0 and len(embs[0]) > 0:
                        vec = [float(x) for x in embs[0]]
                        already_cached = True

                if vec is None:
                    vec = self.llm.embed(strip_question_template(question_text))

                existing_count = self._collection.count()
                if existing_count > 0:
                    n_res = min(5, existing_count)
                    result = self._collection.query(query_embeddings=[vec], n_results=n_res)
                    ids = result.get("ids", [[]])[0]
                    distances = result.get("distances", [[]])[0]
                    metas = result.get("metadatas", [[]])[0]
                    for res_doc_id, dist, meta in zip(ids, distances, metas):
                        # Never reject a curated bank question as a duplicate of itself across sessions.
                        meta_qid = (meta or {}).get("question_id")
                        if question_id is not None and meta_qid == question_id:
                            continue
                        is_in_session = res_doc_id in self._session_hashes or (
                            meta_qid is not None and meta_qid in self._session_qids
                        )
                        if not check_global and not is_in_session:
                            continue
                        similarity = 1.0 - float(dist)
                        if similarity > self.threshold:
                            return True

                if not already_cached:
                    self._collection.upsert(
                        ids=[doc_id],
                        embeddings=[vec],
                        documents=[question_text],
                        metadatas=[{"question_id": question_id or -1, "text_hash": text_hash}],
                    )
                self._session_texts.append(question_text)
                self._session_hashes.add(text_hash)
                if question_id is not None:
                    self._session_qids.add(question_id)
                return False
            except OllamaError as exc:
                logger.warning("Embedding service unavailable, switching to lexical fallback: %s", exc)
                self._embeddings_available = False

        # Last-resort lexical fallback
        for existing in self._session_texts:
            if _token_jaccard_similarity(question_text, existing) > self.threshold:
                return True
        self._session_texts.append(question_text)
        self._session_hashes.add(text_hash)
        if question_id is not None:
            self._session_qids.add(question_id)
        return False

    def filter_duplicates_batch(self, question_texts: list[str], threshold_override: float | None = None) -> list[bool]:
        """
        Check a batch of candidate texts in ONE batched Ollama embedding call (template-stripped),
        returning a boolean list (`True` = duplicate, `False` = unique and added to session).
        """
        if not question_texts:
            return []
        eff_threshold = threshold_override if threshold_override is not None else self.threshold
        hashes = [normalized_text_hash(t) for t in question_texts]
        stripped = [strip_question_template(t) for t in question_texts]
        vecs: list[list[float] | None] = [None] * len(question_texts)
        need_idx = [i for i, h in enumerate(hashes) if h not in self._session_hashes]
        if need_idx and self._embeddings_available:
            try:
                batch_vecs = self.llm.embed_batch([stripped[i] for i in need_idx])
                for i, v in zip(need_idx, batch_vecs):
                    vecs[i] = v
            except OllamaError as exc:
                logger.warning("Batch embedding failed, falling back to per-item/lexical: %s", exc)
                self._embeddings_available = False

        results: list[bool] = []
        session_vecs: list[list[float]] = []
        for idx, (text, h, vec) in enumerate(zip(question_texts, hashes, vecs)):
            if h in self._session_hashes:
                results.append(True)
                continue
            is_dup = False
            if vec is not None:
                # Check against already-accepted vectors in this batch via cosine
                norm_v = sum(x * x for x in vec) ** 0.5
                for sv in session_vecs:
                    norm_s = sum(x * x for x in sv) ** 0.5
                    sim = (sum(a * b for a, b in zip(vec, sv)) / (norm_v * norm_s)) if (norm_v and norm_s) else 0.0
                    if sim > eff_threshold:
                        is_dup = True
                        break
                if not is_dup and self._collection.count() > 0:
                    n_res = min(5, self._collection.count())
                    res = self._collection.query(query_embeddings=[vec], n_results=n_res)
                    for res_doc_id, dist, meta in zip(res.get("ids", [[]])[0], res.get("distances", [[]])[0], res.get("metadatas", [[]])[0]):
                        meta_qid = (meta or {}).get("question_id")
                        if res_doc_id in self._session_hashes or (meta_qid is not None and meta_qid in self._session_qids):
                            if (1.0 - float(dist)) > eff_threshold:
                                is_dup = True
                                break
                if not is_dup:
                    session_vecs.append(vec)
                    self._collection.upsert(
                        ids=[h],
                        embeddings=[vec],
                        documents=[text],
                        metadatas=[{"question_id": -1, "text_hash": h}],
                    )
            else:
                for existing in self._session_texts:
                    if _token_jaccard_similarity(text, existing) > eff_threshold:
                        is_dup = True
                        break
            if is_dup:
                results.append(True)
            else:
                self._session_texts.append(text)
                self._session_hashes.add(h)
                results.append(False)
        return results


def precompute_bank_embeddings(db: Session, max_items: int = 250) -> int:
    """Pre-index active bank MCQs in persistent ChromaDB so exam assembly uses cached vectors."""
    dedup = EmbeddingDeduplicator()
    rows = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.source_type == "bank",
            MCQQuestion.is_active.is_(True),
            MCQQuestion.review_status == "approved",
        )
        .order_by(MCQQuestion.id.asc())
        .limit(max_items)
        .all()
    )
    if not rows:
        return 0

    existing_ids: set[str] = set()
    try:
        got = dedup._collection.get(ids=[f"q_{q.id}" for q in rows], include=[])
        existing_ids = set(got.get("ids") or [])
    except Exception:
        existing_ids = set()

    indexed = 0
    for q in rows:
        doc_id = f"q_{q.id}"
        if doc_id in existing_ids:
            continue
        try:
            vec = dedup.llm.embed(q.question_text)
            dedup._collection.upsert(
                ids=[doc_id],
                embeddings=[vec],
                documents=[q.question_text],
                metadatas=[{"question_id": q.id, "text_hash": normalized_text_hash(q.question_text)}],
            )
            indexed += 1
        except OllamaError:
            break
    if indexed:
        logger.info("Precomputed and cached %d bank MCQ embeddings in ChromaDB.", indexed)
    return indexed


def _mcq_seed_key(track: str, text: str) -> tuple[str, str]:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (text or "").lower())).strip()
    return track, hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def seed_mcq_bank(db: Session, seed_path: Path | None = None) -> int:
    """
    Idempotently load curated MCQs from data/seed_mcq.json into mcq_questions by
    (track, normalized_text_hash). Inserts only missing items and returns count inserted.
    """
    path = seed_path or (BASE_DIR / "data" / "seed_mcq.json")
    if not path.exists():
        logger.warning("Seed MCQ file not found at %s", path)
        return 0

    existing_keys = {
        _mcq_seed_key(q.track, q.question_text)
        for q in db.query(MCQQuestion)
        .filter(MCQQuestion.source_type == "bank", MCQQuestion.section_type == "technical_mcq")
        .all()
    }

    raw_items = json.loads(path.read_text(encoding="utf-8"))
    if seed_path is None:
        manifest_path = BASE_DIR / "data" / "seed_manifest.json"
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for extra_rel in manifest.get("extra_mcq_banks", []):
                    extra_p = BASE_DIR / str(extra_rel)
                    if extra_p.exists():
                        raw_items.extend(json.loads(extra_p.read_text(encoding="utf-8")))
            except Exception as exc:
                logger.warning("Failed reading extra_mcq_banks from seed_manifest.json: %s", exc)
    inserted = 0
    skipped = 0
    for item in raw_items:
        validated = GeneratedMCQ.model_validate(item)
        key = _mcq_seed_key(item["track"], validated.question_text)
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        canonical_topic = normalize_topic(item["track"], validated.topic)
        guard_res = check_mcq_rules_and_keywords(
            db,
            track=item["track"],
            topic=canonical_topic,
            primary_skill=validated.primary_skill,
            question_text=validated.question_text,
            options=validated.options,
            correct_index=validated.correct_index,
            difficulty_level=validated.difficulty_level,
            explanation=validated.explanation,
            source_type="bank",
        )
        review_status = item.get("review_status", "approved")
        from app.services.skill_service import canonicalize_skill_name

        sec_type = item.get("section_type", "technical_mcq")
        c_primary = (
            "Aptitude"
            if sec_type == "aptitude"
            else canonicalize_skill_name(item["track"], validated.primary_skill, db=db, strict=True)
        )
        c_secondary = (
            canonicalize_skill_name(item["track"], validated.secondary_skill, db=db, strict=True)
            if validated.secondary_skill and sec_type != "aptitude"
            else validated.secondary_skill
        )
        row = MCQQuestion(
            track=item["track"],
            topic=canonical_topic,
            difficulty=validated.difficulty,
            primary_skill=c_primary,
            secondary_skill=c_secondary,
            difficulty_level=validated.difficulty_level,
            source_type="bank",
            question_text=validated.question_text,
            options_json=json.dumps(validated.options),
            correct_index=validated.correct_index,
            explanation=validated.explanation,
            is_active=guard_res.passed,
            review_status=review_status,
            source_fact=item.get("source_fact"),
            guard_status="passed" if guard_res.passed else "failed",
            guard_reason="; ".join(guard_res.reasons),
            needs_admin_review=not guard_res.passed,
        )
        db.add(row)
        inserted += 1

    if inserted:
        db.commit()
    logger.info("MCQ seed complete: inserted=%d, skipped=%d.", inserted, skipped)
    return inserted


def _get_prior_candidate_question_ids(db: Session, candidate: Candidate) -> set[int]:
    """Collect MCQ question IDs previously served to the same email or phone."""
    filters = []
    if candidate.email:
        filters.append(Candidate.email == candidate.email.strip().lower())
    if candidate.phone:
        filters.append(Candidate.phone == candidate.phone.strip())
    if not filters:
        return set()
    other_ids = [
        row[0]
        for row in db.query(Candidate.id)
        .filter(Candidate.id != candidate.id, Candidate.is_synthetic.is_(False), or_(*filters))
        .all()
    ]
    if not other_ids:
        return set()
    return {
        row[0]
        for row in db.query(CandidateMCQ.question_id)
        .filter(CandidateMCQ.candidate_id.in_(other_ids))
        .all()
    }


def _select_balanced_bank_questions(
    db: Session,
    track: str,
    needed: int,
    dedup: EmbeddingDeduplicator,
    exclude_qids: set[int] | None = None,
    prior_qids: set[int] | None = None,
    initial_topic_counts: dict[str, int] | None = None,
) -> list[MCQQuestion]:
    """
    Select `needed` bank questions for `track` following topic_shares in track_scopes,
    capping per-topic count at `mcq_max_per_topic` and SQL in ai_data_science at `ai_ds_max_sql_mcqs`,
    ordered by not-previously-seen-by-candidate, lowest `times_served`, and random jitter.
    """
    from app.services.runtime_settings import get_runtime_setting

    settings = get_settings()
    exclude_qids = set(exclude_qids or ())
    prior_qids = set(prior_qids or ())
    allow_unreviewed = (
        track == "salesforce_developer"
        and bool(get_runtime_setting(db, "salesforce_allow_unreviewed", False))
    )
    allowed_reviews = ["approved", "pending"] if allow_unreviewed else ["approved"]
    pool = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.track == track,
            MCQQuestion.section_type == "technical_mcq",
            MCQQuestion.source_type == "bank",
            MCQQuestion.is_active.is_(True),
            MCQQuestion.review_status.in_(allowed_reviews),
            MCQQuestion.guard_status != "failed",
        )
        .order_by(MCQQuestion.times_served.asc(), MCQQuestion.id.asc())
        .all()
    )

    if not pool:
        return []

    by_topic: dict[str, list[MCQQuestion]] = {}
    for q in pool:
        if q.id in exclude_qids:
            continue
        canon = normalize_topic(track, q.topic)
        by_topic.setdefault(canon, []).append(q)

    for topic_list in by_topic.values():
        topic_list.sort(
            key=lambda item: (
                1 if item.id in prior_qids else 0,
                item.times_served,
                random.random(),
            )
        )

    scope = get_track_scope_dict(db, track) or {}
    topic_shares: dict[str, float] = scope.get("topic_shares", {})
    max_per_topic = max(1, settings.mcq_max_per_topic)

    # Compute target quotas per topic from topic_shares
    quotas: dict[str, int] = {}
    genai_target = 0
    if track == "ai_data_science" and any(t in by_topic for t in GEN_AI_TOPICS):
        genai_share = sum(float(topic_shares.get(t, 0.0)) for t in GEN_AI_TOPICS)
        genai_target = max(1, round(needed * genai_share)) if genai_share > 0 else 0
        available_genai = [t for t in GEN_AI_TOPICS if t in by_topic]
        random.shuffle(available_genai)
        for i in range(genai_target):
            t_name = available_genai[i % len(available_genai)]
            if quotas.get(t_name, 0) < max_per_topic:
                quotas[t_name] = quotas.get(t_name, 0) + 1

        core_needed = max(0, needed - sum(quotas.values()))
        core_topics = [t for t in topic_shares if t not in GEN_AI_TOPICS and t in by_topic]
        core_total_share = sum(float(topic_shares.get(t, 0.0)) for t in core_topics) or 1.0
        for t_name in core_topics:
            q_cnt = min(max_per_topic, max(0, round(core_needed * float(topic_shares[t_name]) / core_total_share)))
            if t_name == "sql":
                q_cnt = min(q_cnt, settings.ai_ds_max_sql_mcqs)
            if q_cnt > 0:
                quotas[t_name] = q_cnt
    else:
        for topic_name, share in topic_shares.items():
            if topic_name in by_topic:
                q_cnt = min(max_per_topic, max(0, round(needed * float(share))))
                if track == "ai_data_science" and topic_name == "sql":
                    q_cnt = min(q_cnt, settings.ai_ds_max_sql_mcqs)
                if q_cnt > 0:
                    quotas[topic_name] = q_cnt

    selected: list[MCQQuestion] = []
    topic_counts: dict[str, int] = dict(initial_topic_counts or {})
    sql_count = topic_counts.get("sql", 0)

    def _can_pick(topic_name: str, q_obj: MCQQuestion) -> bool:
        nonlocal sql_count
        if topic_counts.get(topic_name, 0) >= max_per_topic:
            return False
        if track == "ai_data_science" and (topic_name == "sql" or "sql" in q_obj.topic.lower()):
            if sql_count >= settings.ai_ds_max_sql_mcqs:
                return False
        return not dedup.is_duplicate_and_add(q_obj.question_text, question_id=q_obj.id)

    deferred_prior: list[MCQQuestion] = []

    # Pass 1: fill blueprint topic quotas (Gen AI first for ai_data_science, skipping prior_qids if unseen items exist)
    for topic_name, quota in sorted(
        quotas.items(),
        key=lambda kv: (0 if (track == "ai_data_science" and kv[0] in GEN_AI_TOPICS) else 1, -kv[1]),
    ):
        bucket = by_topic.get(topic_name, [])
        while len(selected) < needed and topic_counts.get(topic_name, 0) < quota and bucket:
            cand_q = bucket.pop(0)
            if cand_q.id in prior_qids:
                deferred_prior.append(cand_q)
                continue
            if _can_pick(topic_name, cand_q):
                selected.append(cand_q)
                topic_counts[topic_name] = topic_counts.get(topic_name, 0) + 1
                if topic_name == "sql":
                    sql_count += 1

    # Pass 2: round-robin remaining slots across topics (respecting max_per_topic and Gen AI share)
    genai_cap = quotas_genai_target if "quotas_genai_target" in locals() else None
    ordered_topics = list(topic_shares.keys()) + [t for t in by_topic if t not in topic_shares]
    while len(selected) < needed and any(by_topic.values()):
        made_progress = False
        # Prefer Gen AI topics until genai_target is reached, then topics with fewest selected questions so far
        cur_genai_p2 = sum(topic_counts.get(t, 0) for t in GEN_AI_TOPICS)
        ordered_topics.sort(
            key=lambda t: (
                0 if (track == "ai_data_science" and cur_genai_p2 < genai_target and t in GEN_AI_TOPICS) else 1,
                topic_counts.get(t, 0),
            )
        )
        for topic_name in ordered_topics:
            if len(selected) >= needed:
                break
            if topic_counts.get(topic_name, 0) >= max_per_topic:
                continue
            if (
                track == "ai_data_science"
                and topic_name in GEN_AI_TOPICS
                and any(t in by_topic for t in GEN_AI_TOPICS)
            ):
                cur_genai = sum(topic_counts.get(t, 0) for t in GEN_AI_TOPICS)
                if cur_genai >= max(4, round(needed * 0.38)):
                    continue
            bucket = by_topic.get(topic_name, [])
            while bucket:
                cand_q = bucket.pop(0)
                if cand_q.id in prior_qids:
                    deferred_prior.append(cand_q)
                    continue
                if _can_pick(topic_name, cand_q):
                    selected.append(cand_q)
                    topic_counts[topic_name] = topic_counts.get(topic_name, 0) + 1
                    if topic_name == "sql":
                        sql_count += 1
                    made_progress = True
                    break
        if not made_progress:
            break

    # Pass 3: widen (first keeping max_per_topic and Gen AI cap, then relaxing only if needed)
    if len(selected) < needed:
        remaining = [q for bucket in by_topic.values() for q in bucket] + deferred_prior
        cur_genai = sum(topic_counts.get(t, 0) for t in GEN_AI_TOPICS)
        genai_limit = max(4, round(needed * 0.38))
        remaining.sort(
            key=lambda item: (
                1 if (track == "ai_data_science" and cur_genai >= genai_limit and normalize_topic(track, item.topic) in GEN_AI_TOPICS) else 0,
                1 if item.id in prior_qids else 0,
                item.times_served,
                random.random(),
            )
        )
        for enforce_cap in (True, False):
            for allow_near_dup in (False, True):
                if allow_near_dup and not enforce_cap:
                    continue
                for cand_q in remaining:
                    if len(selected) >= needed:
                        break
                    if cand_q in selected:
                        continue
                    canon_t = normalize_topic(track, cand_q.topic)
                    if enforce_cap and topic_counts.get(canon_t, 0) >= max_per_topic:
                        continue
                    if enforce_cap and track == "ai_data_science" and canon_t in GEN_AI_TOPICS and sum(topic_counts.get(t, 0) for t in GEN_AI_TOPICS) >= genai_limit:
                        continue
                    if allow_near_dup or not dedup.is_duplicate_and_add(cand_q.question_text, question_id=cand_q.id):
                        if allow_near_dup:
                            dedup._session_qids.add(cand_q.id)
                        selected.append(cand_q)
                        topic_counts[canon_t] = topic_counts.get(canon_t, 0) + 1

    return selected


def _shuffle_options(options: list[str], correct_index: int) -> tuple[list[str], int]:
    """Shuffle option order per candidate while preserving the true correct_index."""
    indexed = list(enumerate(options))
    random.shuffle(indexed)
    new_options = [text for _orig_idx, text in indexed]
    new_correct = next(i for i, (orig_idx, _text) in enumerate(indexed) if orig_idx == correct_index)
    return new_options, new_correct


def prepare_candidate_mcqs(db: Session, candidate: Candidate, use_existing_only: bool = False) -> int:
    """
    Build the personalized, shuffled MCQ set for `candidate`:
    - Uses already-approved resume-based questions (or generates them if not yet run and use_existing_only=False)
    - Fills remaining resume slots with bank fallback, and remaining slots from curated track bank
    - All questions deduplicated, option-shuffled, and order-shuffled.
    """
    existing = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .count()
    )
    if existing > 0:
        return existing

    if not candidate.track:
        raise ValueError("Candidate track must be selected before preparing MCQs.")

    from app.services.runtime_settings import get_all_runtime_settings
    from app.services.track_scope_service import get_or_freeze_exam_blueprint

    settings = get_settings()
    rt = get_all_runtime_settings(db)
    total_target, _, _, _ = get_or_freeze_exam_blueprint(db, candidate.id, candidate.track)
    dedup = EmbeddingDeduplicator(threshold=float(rt.get("similarity_threshold", settings.similarity_threshold)))
    prior_qids = _get_prior_candidate_question_ids(db, candidate)

    resume_mcqs: list[MCQQuestion] = []
    resume_ratio = float(rt.get("mcq_resume_ratio", 0.5))
    configured_min_resume = int(rt.get("mcq_min_resume_questions", settings.mcq_min_resume_questions))
    resume_target = max(0, min(total_target, int(total_target * resume_ratio)))
    if resume_target < configured_min_resume and total_target >= configured_min_resume:
        resume_target = configured_min_resume
    min_resume = min(configured_min_resume, resume_target)
    existing_report: dict = {}
    if candidate.mcq_generation_report_json:
        try:
            existing_report = json.loads(candidate.mcq_generation_report_json) or {}
        except Exception:
            existing_report = {}

    existing_resume_rows = (
        db.query(MCQQuestion)
        .filter(
            MCQQuestion.candidate_id == candidate.id,
            MCQQuestion.source_type == "resume",
            MCQQuestion.is_active.is_(True),
        )
        .order_by(MCQQuestion.id.asc())
        .all()
    )
    bg_already_started = existing_report.get("status") in (
        "RUNNING",
        "DONE",
        "OK",
        "PARTIAL_FALLBACK",
        "ALERT_BELOW_MIN",
    )
    opened_early = bool(existing_report.get("opened_before_generation_finished")) or (
        existing_report.get("status") == "RUNNING"
    )

    gen_stats: dict = {
        "requested": resume_target,
        "generated": 0,
        "fallback": 0,
        "rejected": existing_report.get("rejected", {}),
        "status": "SKIPPED",
        "reason": existing_report.get("reason", ""),
        "started_at": existing_report.get("started_at"),
        "finished_at": existing_report.get("finished_at"),
        "duration_ms": existing_report.get("duration_ms"),
        "phase_timings_ms": existing_report.get("phase_timings_ms"),
        "opened_before_generation_finished": opened_early,
    }
    parsed_skills_low: set[str] = set()

    if candidate.resume_status == "READY" and candidate.parsed_resume_json:
        parsed_resume = ParsedResume.model_validate_json(candidate.parsed_resume_json)
        parsed_skills_low = {s.strip().lower() for s in (parsed_resume.skills or []) if s.strip()}

        if existing_resume_rows or use_existing_only or bg_already_started:
            for q_row in existing_resume_rows[:resume_target]:
                dedup.is_duplicate_and_add(q_row.question_text, question_id=q_row.id)
                resume_mcqs.append(q_row)
            gen_stats["generated"] = len(resume_mcqs)
        else:
            generated = generate_resume_mcqs(
                parsed_resume=parsed_resume,
                track=candidate.track,
                target_count=resume_target,
                is_duplicate_fn=dedup.is_duplicate_and_add,
                db=db,
                stats_out=gen_stats,
                candidate_id=candidate.id,
            )
            for gen in generated:
                q_row = MCQQuestion(
                    track=candidate.track,
                    topic=gen.topic,
                    difficulty=gen.difficulty,
                    primary_skill=gen.primary_skill,
                    secondary_skill=gen.secondary_skill,
                    difficulty_level=gen.difficulty_level,
                    source_type="resume",
                    candidate_id=candidate.id,
                    question_text=gen.question_text,
                    options_json=json.dumps(gen.options),
                    correct_index=gen.correct_index,
                    explanation=gen.explanation,
                    is_active=True,
                    review_status="pending",
                    guard_status="passed",
                    guard_reason="",
                    needs_admin_review=True,
                )
                db.add(q_row)
                db.flush()
                resume_mcqs.append(q_row)
    else:
        gen_stats["reason"] = f"Resume status is {candidate.resume_status}"

    # Stage 3: Resume-linked bank fallback when a resume was provided so an exam never ends with 0 resume-linked questions
    has_resume_context = bool(candidate.resume_path or candidate.parsed_resume_json or candidate.resume_status == "READY")
    if has_resume_context and len(resume_mcqs) < min_resume:
        needed_fb = min_resume - len(resume_mcqs)
        fb_pool = (
            db.query(MCQQuestion)
            .filter(
                MCQQuestion.track == candidate.track,
                MCQQuestion.source_type == "bank",
                MCQQuestion.is_active.is_(True),
                MCQQuestion.review_status == "approved",
                MCQQuestion.guard_status != "failed",
            )
            .order_by(MCQQuestion.times_served.asc(), MCQQuestion.id.asc())
            .all()
        )
        # Prefer bank questions not served to this candidate before and matching candidate's resume skills
        fb_pool.sort(
            key=lambda q: (
                1 if q.id in prior_qids else 0,
                0 if (q.primary_skill or "").lower() in parsed_skills_low else 1,
                q.times_served,
                random.random(),
            )
        )
        fb_added = 0
        fallback_ids: list[int] = []
        max_per_topic = max(1, int(rt.get("mcq_max_per_topic", settings.mcq_max_per_topic)))
        ai_ds_sql_cap = int(rt.get("ai_ds_max_sql_mcqs", settings.ai_ds_max_sql_mcqs))
        fb_topic_counts: dict[str, int] = {}
        for rq in resume_mcqs:
            ct = normalize_topic(candidate.track, rq.topic)
            fb_topic_counts[ct] = fb_topic_counts.get(ct, 0) + 1
        existing_assigned_qids = {
            qid
            for (qid,) in db.query(CandidateMCQ.question_id)
            .filter(CandidateMCQ.candidate_id == candidate.id)
            .all()
        }
        for enforce_fb_cap in (True, False):
            for bank_q in fb_pool:
                if fb_added >= needed_fb:
                    break
                if bank_q.id in fallback_ids or bank_q.id in existing_assigned_qids:
                    continue
                ct = normalize_topic(candidate.track, bank_q.topic)
                if enforce_fb_cap:
                    if fb_topic_counts.get(ct, 0) >= max_per_topic:
                        continue
                    if candidate.track == "ai_data_science" and ct == "sql" and fb_topic_counts.get("sql", 0) >= ai_ds_sql_cap:
                        continue
                if dedup.is_duplicate_and_add(bank_q.question_text, question_id=bank_q.id):
                    continue
                # Do not create duplicate MCQQuestion copies; reference the bank_q.id directly as resume_fallback.
                resume_mcqs.append(bank_q)
                fallback_ids.append(bank_q.id)
                fb_topic_counts[ct] = fb_topic_counts.get(ct, 0) + 1
                fb_added += 1
        gen_stats["fallback"] = fb_added
        gen_stats["fallback_question_ids"] = fallback_ids
    else:
        fallback_ids = []
        gen_stats["fallback_question_ids"] = []

    total_res = len(resume_mcqs)
    if existing_report.get("status") == "RUNNING":
        gen_stats["status"] = "RUNNING"
    elif total_res < min_resume:
        gen_stats["status"] = "ALERT_BELOW_MIN"
        gen_stats["reason"] = gen_stats.get("reason") or "Pool exhausted below minimum resume-linked questions."
    elif gen_stats["fallback"] > 0:
        gen_stats["status"] = "PARTIAL_FALLBACK"
    else:
        gen_stats["status"] = "OK"
    gen_stats["min_required"] = min_resume
    candidate.mcq_generation_report_json = json.dumps(gen_stats)

    from app.services.adaptive_engine import (
        initialize_adaptive_exam,
        initialize_multistage_exam,
        normalize_exam_mode,
    )

    resolved_mode = normalize_exam_mode(str(rt.get("exam_mode", settings.exam_mode)))
    if resolved_mode == "multistage_adaptive":
        db.commit()
        stage_count = int(rt.get("mcq_stage_count", 3))
        stage1 = initialize_multistage_exam(db, candidate, stage_count=stage_count)
        candidate.exam_status = "READY"
        db.commit()
        logger.info(
            "Initialized multistage_adaptive exam for candidate id=%s (stage1=%d, pre-generated resume=%d)",
            candidate.id,
            len(stage1),
            len(resume_mcqs),
        )
        return len(stage1)

    if resolved_mode == "fully_adaptive":
        db.commit()
        initialize_adaptive_exam(db, candidate)
        candidate.exam_status = "READY"
        db.commit()
        logger.info("Initialized fully_adaptive exam for candidate id=%s (pre-generated resume=%d)", candidate.id, len(resume_mcqs))
        return 1

    bank_needed = max(0, total_target - len(resume_mcqs))
    used_qids = {q.id for q in resume_mcqs} | {
        qid
        for (qid,) in db.query(CandidateMCQ.question_id)
        .filter(CandidateMCQ.candidate_id == candidate.id)
        .all()
    }
    resume_topic_counts: dict[str, int] = {}
    for r_q in resume_mcqs:
        ct = normalize_topic(candidate.track, r_q.topic)
        resume_topic_counts[ct] = resume_topic_counts.get(ct, 0) + 1
    bank_mcqs = _select_balanced_bank_questions(
        db=db,
        track=candidate.track,
        needed=bank_needed,
        dedup=dedup,
        exclude_qids=used_qids,
        prior_qids=prior_qids,
        initial_topic_counts=resume_topic_counts,
    )

    combined = resume_mcqs + bank_mcqs
    assembly_guard = validate_mcq_exam_assembly(
        db,
        track=candidate.track,
        selected_mcqs=combined,
        check_topic_shares=(len(bank_mcqs) >= 5),
    )
    if not assembly_guard.passed:
        logger.warning(
            "Exam assembly guard flagged selection for candidate id=%s (%s): %s. Rebuilding.",
            candidate.id,
            candidate.track,
            assembly_guard.reasons,
        )
        dedup_retry = EmbeddingDeduplicator(threshold=settings.similarity_threshold)
        for r_q in resume_mcqs:
            dedup_retry.is_duplicate_and_add(r_q.question_text, question_id=r_q.id)
        bank_mcqs = _select_balanced_bank_questions(
            db=db,
            track=candidate.track,
            needed=bank_needed,
            dedup=dedup_retry,
            exclude_qids=used_qids,
            prior_qids=prior_qids,
            initial_topic_counts=resume_topic_counts,
        )
        combined = resume_mcqs + bank_mcqs

    # Final uniqueness assertion before READY: strip any duplicate IDs or exact normalized text hashes
    seen_ids: set[int] = set()
    seen_hashes: set[str] = set()
    unique_combined: list[MCQQuestion] = []
    for q in combined:
        norm_hash = hashlib.sha256(re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (q.question_text or "").lower())).strip().encode("utf-8")).hexdigest()
        if q.id in seen_ids or norm_hash in seen_hashes:
            logger.warning("Final uniqueness check removed duplicate MCQ id=%s for candidate id=%s", q.id, candidate.id)
            continue
        seen_ids.add(q.id)
        seen_hashes.add(norm_hash)
        unique_combined.append(q)
    combined = unique_combined

    random.shuffle(combined)

    fallback_id_set = set(fallback_ids)
    for order_idx, q in enumerate(combined, start=1):
        options = json.loads(q.options_json)
        shuffled_opts, new_correct = _shuffle_options(options, q.correct_index)
        assigned_source = "resume_fallback" if q.id in fallback_id_set else q.source_type
        assignment = CandidateMCQ(
            candidate_id=candidate.id,
            question_id=q.id,
            order_index=order_idx,
            shuffled_options_json=json.dumps(shuffled_opts),
            correct_index=new_correct,
            source_type=assigned_source,
        )
        db.add(assignment)
        q.times_served += 1

    if candidate.exam_status not in (
        "APTITUDE_IN_PROGRESS",
        "THEORY_IN_PROGRESS",
        "MCQ_IN_PROGRESS",
        "CODING_READY",
        "CODING_IN_PROGRESS",
        "COMPLETED",
    ):
        candidate.exam_status = "READY"
    import time
    from sqlalchemy.exc import OperationalError

    for _attempt in range(5):
        try:
            db.commit()
            break
        except OperationalError as exc:
            if "locked" in str(exc).lower() and _attempt < 4:
                time.sleep(0.4 * (_attempt + 1))
                continue
            db.rollback()
            raise
    logger.info(
        "Prepared %d MCQs for candidate id=%s (resume_generated=%d, bank_fallback=%d, standard_bank=%d)",
        len(combined),
        candidate.id,
        gen_stats.get("generated", 0),
        gen_stats.get("fallback", 0),
        len(bank_mcqs),
    )
    return len(combined)


def generate_resume_mcqs_background(candidate_id: int) -> None:
    """
    Generate and persist resume-based MCQs in the background without assembling
    CandidateMCQ rows or blocking Start Exam.
    """
    from datetime import datetime, timezone
    from app.services.runtime_settings import get_all_runtime_settings
    from app.services.track_scope_service import get_or_freeze_exam_blueprint

    db = SessionLocal()
    t0 = time.perf_counter()
    try:
        candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if not candidate or not candidate.track:
            return
        if candidate.resume_status != "READY" or not candidate.parsed_resume_json:
            return

        settings = get_settings()
        rt = get_all_runtime_settings(db)
        total_target, _, _, _ = get_or_freeze_exam_blueprint(db, candidate.id, candidate.track)
        resume_ratio = float(rt.get("mcq_resume_ratio", 0.5))
        configured_min_resume = int(rt.get("mcq_min_resume_questions", settings.mcq_min_resume_questions))
        resume_target = max(0, min(total_target, int(total_target * resume_ratio)))
        if resume_target < configured_min_resume and total_target >= configured_min_resume:
            resume_target = configured_min_resume
        bg_budget = float(rt.get("resume_mcq_background_budget_seconds", settings.resume_mcq_background_budget_seconds))

        started_iso = datetime.now(timezone.utc).isoformat()
        gen_stats: dict = {
            "requested": resume_target,
            "generated": 0,
            "fallback": 0,
            "rejected": {},
            "status": "RUNNING",
            "reason": "",
            "started_at": started_iso,
            "finished_at": None,
            "duration_ms": 0.0,
            "opened_before_generation_finished": False,
        }
        candidate.mcq_generation_report_json = json.dumps(gen_stats)
        db.commit()

        parsed_resume = ParsedResume.model_validate_json(candidate.parsed_resume_json)
        dedup = EmbeddingDeduplicator(threshold=float(rt.get("similarity_threshold", settings.similarity_threshold)))

        saved_count = 0

        def _save_approved(gen) -> None:
            nonlocal saved_count
            from app.services.skill_service import canonicalize_skill_name

            q_row = MCQQuestion(
                track=candidate.track,
                topic=gen.topic,
                difficulty=gen.difficulty,
                primary_skill=canonicalize_skill_name(candidate.track, gen.primary_skill, db=db),
                secondary_skill=canonicalize_skill_name(candidate.track, gen.secondary_skill, db=db) if gen.secondary_skill else None,
                difficulty_level=gen.difficulty_level,
                source_type="resume",
                candidate_id=candidate.id,
                question_text=gen.question_text,
                options_json=json.dumps(gen.options),
                correct_index=gen.correct_index,
                explanation=gen.explanation,
                is_active=True,
                review_status="pending",
                guard_status="passed",
                guard_reason="",
                needs_admin_review=True,
            )
            db.add(q_row)
            db.commit()
            saved_count += 1

        generate_resume_mcqs(
            parsed_resume=parsed_resume,
            track=candidate.track,
            target_count=resume_target,
            is_duplicate_fn=dedup.is_duplicate_and_add,
            db=db,
            stats_out=gen_stats,
            candidate_id=candidate.id,
            budget_seconds=bg_budget,
            on_question_approved=_save_approved,
        )

        db.refresh(candidate)
        latest_report: dict = {}
        if candidate.mcq_generation_report_json:
            try:
                latest_report = json.loads(candidate.mcq_generation_report_json) or {}
            except Exception:
                latest_report = {}

        finished_iso = datetime.now(timezone.utc).isoformat()
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        latest_report.update(
            {
                "requested": resume_target,
                "generated": saved_count,
                "rejected": gen_stats.get("rejected", {}),
                "phase_timings_ms": gen_stats.get("phase_timings_ms", {}),
                "started_at": latest_report.get("started_at") or started_iso,
                "finished_at": finished_iso,
                "duration_ms": elapsed_ms,
                "status": "DONE",
                "opened_before_generation_finished": bool(latest_report.get("opened_before_generation_finished")),
            }
        )
        candidate.mcq_generation_report_json = json.dumps(latest_report)
        db.commit()
        logger.info(
            "Background resume MCQ generation finished for candidate id=%s (generated=%d/%d, elapsed_ms=%.1f)",
            candidate_id,
            saved_count,
            resume_target,
            elapsed_ms,
        )
    except Exception as exc:
        logger.exception("Failed background resume MCQ generation for candidate id=%s: %s", candidate_id, exc)
        try:
            db.rollback()
            cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
            if cand:
                rep = json.loads(cand.mcq_generation_report_json or "{}") if cand.mcq_generation_report_json else {}
                rep["status"] = "FAILED"
                rep["finished_at"] = datetime.now(timezone.utc).isoformat()
                rep["duration_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
                rep["reason"] = str(exc)[:200]
                cand.mcq_generation_report_json = json.dumps(rep)
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def prepare_candidate_mcq_background(candidate_id: int) -> None:
    """Background worker wrapper: generates resume MCQs without blocking Start Exam."""
    generate_resume_mcqs_background(candidate_id)
