"""Resume text extraction (with OCR fallback), chunked LLM parsing, and confidence scoring."""

import io
import json
import logging
import re
from difflib import SequenceMatcher
from pathlib import Path
import time
from typing import Any

import docx
import fitz  # PyMuPDF
from PIL import Image
from pydantic import ValidationError
import pytesseract

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.schemas.resume import EducationItem, ParsedResume, ProjectItem
from app.services.llm_client import OllamaClient, OllamaError

logger = logging.getLogger(__name__)

RESUME_SYSTEM_PROMPT = (
    "You are a strict resume parser for an IT internship portal. "
    "Return ONLY valid JSON with no markdown, no commentary, and no extra keys."
)


def _ocr_pdf_document(doc: fitz.Document) -> str:
    """Render PDF pages with PyMuPDF and extract text via Tesseract OCR."""
    ocr_pages: list[str] = []
    for page_num, page in enumerate(doc, start=1):
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        try:
            text = pytesseract.image_to_string(img)
            if text.strip():
                ocr_pages.append(text.strip())
        except (pytesseract.TesseractNotFoundError, OSError) as exc:
            logger.warning("Tesseract OCR unavailable on page %d: %s", page_num, exc)
            break
    return "\n".join(ocr_pages).strip()


def extract_resume_text_with_meta(file_path: str | Path) -> tuple[str, bool]:
    """
    Extract plain text from a PDF or DOCX resume.
    Falls back to Tesseract OCR when a PDF has little or no extractable text.
    Returns (text, used_ocr).
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path}")

    settings = get_settings()
    ext = path.suffix.lower()
    if ext == ".pdf":
        chunks: list[str] = []
        with fitz.open(path) as doc:
            for page in doc:
                chunks.append(page.get_text("text"))
            extracted = "\n".join(chunks).strip()
            non_ws = len("".join(extracted.split()))
            if non_ws < settings.resume_ocr_min_chars:
                logger.info("PDF has minimal text (%d chars); attempting OCR fallback.", non_ws)
                ocr_text = _ocr_pdf_document(doc)
                if ocr_text:
                    return ocr_text, True
            return extracted, False

    if ext == ".docx":
        document = docx.Document(str(path))
        paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    paragraphs.append(" | ".join(row_text))
        return "\n".join(paragraphs).strip(), False

    raise ValueError(f"Unsupported resume format: {ext}")


def extract_resume_text(file_path: str | Path) -> str:
    """Backward-compatible wrapper returning extracted text string."""
    text, _used_ocr = extract_resume_text_with_meta(file_path)
    return text


def chunk_resume_text(
    resume_text: str,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> list[str]:
    """
    Split long resumes into overlapping chunks along line boundaries so no
    projects or sections are silently dropped by a hard character cutoff.
    """
    settings = get_settings()
    max_len = chunk_size or settings.resume_chunk_size
    ov = overlap if overlap is not None else settings.resume_chunk_overlap

    cleaned = resume_text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_len:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + max_len)
        if end < len(cleaned):
            newline_pos = cleaned.rfind("\n", start + max_len // 2, end)
            if newline_pos != -1:
                end = newline_pos
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(end - ov, start + 1)
    return chunks


SKILL_ALIASES: dict[str, str] = {
    "py": "Python",
    "python": "Python",
    "sklearn": "Scikit-learn",
    "scikit-learn": "Scikit-learn",
    "scikitlearn": "Scikit-learn",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "sqlite": "SQLite",
    "sql": "SQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "tf": "TensorFlow",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
    "torch": "PyTorch",
    "np": "NumPy",
    "numpy": "NumPy",
    "pd": "Pandas",
    "pandas": "Pandas",
    "matplotlib": "Matplotlib",
    "seaborn": "Seaborn",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "langchain": "LangChain",
    "langgraph": "LangGraph",
    "chromadb": "ChromaDB",
    "ollama": "Ollama",
    "redis": "Redis",
    "docker": "Docker",
    "rag": "RAG",
    "nlp": "NLP",
    "llm": "LLM",
    "llms": "LLM",
    "git": "Git",
    "apex": "Apex",
    "soql": "SOQL",
    "sosl": "SOSL",
    "lwc": "LWC",
    "lightning web components": "Lightning Web Components",
    "aura": "Aura",
    "visualforce": "Visualforce",
    "flow": "Flow",
    "salesforce flow": "Flow",
    "sfdx": "SFDX",
    "salesforce cli": "Salesforce CLI",
    "trailhead": "Trailhead",
    "platform developer i": "Platform Developer I",
    "platform developer ii": "Platform Developer II",
    "salesforce administrator": "Salesforce Administrator",
    "crm": "CRM",
    "rest api": "REST API",
    "excel": "Excel",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "tableau": "Tableau",
    "random forest": "Random Forest",
    "logistic regression": "Logistic Regression",
    "linear regression": "Linear Regression",
    "computer vision": "Computer Vision",
    "deep learning": "Deep Learning",
    "machine learning": "Machine Learning",
}


def normalize_skill_name(raw_skill: str) -> str:
    """Normalize common abbreviations and casing for extracted resume skills."""
    cleaned = re.sub(r"\s+", " ", (raw_skill or "").strip())
    if not cleaned:
        return ""
    alias = SKILL_ALIASES.get(cleaned.lower())
    return alias or cleaned


def extract_known_skills_from_text(text: str) -> list[str]:
    """Scan raw text (experience, projects, summary) for known skill aliases."""
    low = (text or "").lower()
    found: list[str] = []
    seen: set[str] = set()
    for key, canonical in SKILL_ALIASES.items():
        if len(key) <= 2 and key not in ("py", "js", "ts", "tf", "np", "pd"):
            continue
        pattern = rf"(?<![a-z0-9_]){re.escape(key)}(?![a-z0-9_])"
        if re.search(pattern, low):
            ck = canonical.lower()
            if ck not in seen:
                seen.add(ck)
                found.append(canonical)
    return found


def _merge_parsed_resumes(items: list[ParsedResume], raw_text: str = "") -> ParsedResume:
    """Merge ParsedResume objects from chunks, combining skills, project technologies, and experience skills."""
    seen_skills: set[str] = set()
    merged_skills: list[str] = []

    def _add_skill(val: str) -> None:
        norm = normalize_skill_name(val)
        if not norm:
            return
        k = norm.lower()
        if k not in seen_skills:
            seen_skills.add(k)
            merged_skills.append(norm)

    for item in items:
        for s in item.skills:
            _add_skill(s)
        for p in item.projects:
            for tech in p.technologies_used:
                _add_skill(tech)
            for inferred in extract_known_skills_from_text(p.description):
                _add_skill(inferred)

    if raw_text:
        for inferred in extract_known_skills_from_text(raw_text):
            _add_skill(inferred)

    projects_by_key: dict[str, ProjectItem] = {}
    for item in items:
        for p in item.projects:
            key = p.name.strip().lower()
            if not key:
                continue
            norm_tech = []
            seen_t = set()
            for t in p.technologies_used:
                nt = normalize_skill_name(t)
                if nt and nt.lower() not in seen_t:
                    seen_t.add(nt.lower())
                    norm_tech.append(nt)
            if key not in projects_by_key:
                projects_by_key[key] = ProjectItem(
                    name=p.name.strip(),
                    description=p.description.strip(),
                    technologies_used=norm_tech,
                    candidate_role=p.candidate_role.strip() or "Developer",
                )
            else:
                existing = projects_by_key[key]
                tech_union = list(dict.fromkeys(existing.technologies_used + norm_tech))
                desc = p.description if len(p.description) > len(existing.description) else existing.description
                projects_by_key[key] = ProjectItem(
                    name=existing.name,
                    description=desc,
                    technologies_used=tech_union,
                    candidate_role=existing.candidate_role or p.candidate_role,
                )

    seen_edu: set[str] = set()
    merged_edu: list[EducationItem] = []
    for item in items:
        for e in item.education:
            key = f"{e.degree.strip().lower()}|{e.institution.strip().lower()}"
            if key not in seen_edu:
                seen_edu.add(key)
                merged_edu.append(e)

    return ParsedResume(
        skills=merged_skills,
        projects=list(projects_by_key.values()),
        education=merged_edu,
    )


def _fuzzy_match_in_text(phrase: str, lowered_text: str) -> bool:
    """Return True if phrase appears verbatim, via >= 45% token overlap, or fuzzy ratio >= 0.72."""
    clean = (phrase or "").strip().lower()
    if not clean or not lowered_text:
        return False
    if clean in lowered_text:
        return True
    tokens = [tok for tok in re.findall(r"[a-z0-9_+-]{3,}", clean)]
    if tokens:
        hits = sum(1 for tok in tokens if tok in lowered_text)
        if hits / len(tokens) >= 0.45:
            return True
    # Sliding window fuzzy check for slightly reworded project titles
    window = max(len(clean), 20)
    for idx in range(0, max(1, len(lowered_text) - window + 1), max(10, window // 2)):
        chunk = lowered_text[idx : idx + window + 20]
        if SequenceMatcher(None, clean, chunk).ratio() >= 0.72:
            return True
    return False


def compute_resume_confidence(
    parsed: ParsedResume,
    raw_text: str,
    used_ocr: bool = False,
) -> dict[str, Any]:
    """
    Compute per-field confidence (0.0-1.0) using fuzzy matching against raw resume text
    so reworded project titles are not unfairly penalized.
    """
    lowered_text = (raw_text or "").lower()

    if parsed.skills:
        matched_skills = sum(
            1 for s in parsed.skills if _fuzzy_match_in_text(s, lowered_text)
        )
        skills_conf = round(matched_skills / len(parsed.skills), 3)
    else:
        skills_conf = 0.0

    if parsed.projects:
        matched_proj = 0
        for p in parsed.projects:
            name_hit = _fuzzy_match_in_text(p.name, lowered_text)
            desc_hit = _fuzzy_match_in_text(p.description[:80], lowered_text)
            tech_hit = any(t.lower() in lowered_text for t in p.technologies_used)
            if name_hit or desc_hit or tech_hit:
                matched_proj += 1
        projects_conf = round(matched_proj / len(parsed.projects), 3)
    else:
        projects_conf = 0.3

    if parsed.education:
        matched_edu = sum(
            1
            for e in parsed.education
            if _fuzzy_match_in_text(e.degree, lowered_text) or _fuzzy_match_in_text(e.institution, lowered_text)
        )
        edu_conf = round(matched_edu / len(parsed.education), 3)
    else:
        edu_conf = 0.3

    overall = round((0.4 * skills_conf) + (0.4 * projects_conf) + (0.2 * edu_conf), 3)
    if used_ocr:
        overall = round(overall * 0.9, 3)

    threshold = get_settings().resume_confidence_threshold
    needs_review = overall < threshold or len(parsed.skills) == 0 or len(parsed.projects) == 0
    return {
        "skills": skills_conf,
        "projects": projects_conf,
        "education": edu_conf,
        "overall": overall,
        "used_ocr": used_ocr,
        "needs_review": needs_review,
    }


def _build_parse_prompt(resume_chunk: str, previous_error: str | None = None) -> str:
    """Construct the strict JSON-only prompt for Ollama for a resume chunk."""
    retry_note = ""
    if previous_error:
        retry_note = (
            f"\nYour previous output failed validation with error: {previous_error}\n"
            "Fix the structure and return strictly valid JSON matching the schema below.\n"
        )

    return (
        "Extract structured information from the following resume text section.\n"
        "Include ALL technical skills from the skills section, experience section, and projects.\n"
        f"{retry_note}\n"
        "Required JSON schema:\n"
        "{\n"
        '  "skills": ["string"],\n'
        '  "projects": [\n'
        "    {\n"
        '      "name": "string",\n'
        '      "description": "string",\n'
        '      "technologies_used": ["string"],\n'
        '      "candidate_role": "string"\n'
        "    }\n"
        "  ],\n"
        '  "education": [\n'
        "    {\n"
        '      "degree": "string",\n'
        '      "institution": "string",\n'
        '      "year": "string"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Resume Text:\n"
        "---\n"
        f"{resume_chunk}\n"
        "---"
    )


def parse_resume_with_llm(
    resume_text: str,
    client: OllamaClient | None = None,
) -> tuple[ParsedResume | None, str]:
    """
    Chunk and parse resume text into a merged, validated ParsedResume using Ollama.
    Retries once per chunk on JSON/Pydantic failure, then falls back cleanly.
    """
    chunks = chunk_resume_text(resume_text)
    if not chunks:
        logger.warning("Resume text is empty; falling back to standard question bank.")
        return None, "FALLBACK"

    from app.services.runtime_settings import get_job_model

    llm = client or OllamaClient(model=get_job_model("resume_parse_model"))
    parsed_chunks: list[ParsedResume] = []

    for idx, chunk in enumerate(chunks, start=1):
        last_error: str | None = None
        for attempt in range(1, 3):
            prompt = _build_parse_prompt(chunk, previous_error=last_error)
            try:
                raw_json = llm.generate_json(prompt=prompt, system=RESUME_SYSTEM_PROMPT)
                validated = ParsedResume.model_validate(raw_json)
                parsed_chunks.append(validated)
                break
            except (OllamaError, ValidationError, ValueError) as exc:
                last_error = str(exc)
                logger.warning("Resume chunk %d attempt %d failed: %s", idx, attempt, last_error)

    if not parsed_chunks:
        logger.warning("All resume parse attempts failed; using FALLBACK status.")
        return None, "FALLBACK"

    return _merge_parsed_resumes(parsed_chunks, raw_text=resume_text), "READY"


def process_resume_background(candidate_id: int) -> None:
    """
    Background worker that extracts resume text (with OCR fallback), chunks & parses
    it via Ollama, computes per-field confidence, and updates the candidate record.
    """
    db = SessionLocal()
    try:
        candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if not candidate or not candidate.resume_path:
            return

        candidate.resume_status = "PARSING"
        db.commit()

        used_ocr = False
        try:
            t0 = time.perf_counter()
            text, used_ocr = extract_resume_text_with_meta(candidate.resume_path)
            t_ext = (time.perf_counter() - t0) * 1000.0
            logger.info("[TIMING] candidate_id=%s stage=text_extraction elapsed_ms=%.1f used_ocr=%s", candidate_id, t_ext, used_ocr)

            t1 = time.perf_counter()
            parsed, status = parse_resume_with_llm(text)
            t_llm = (time.perf_counter() - t1) * 1000.0
            logger.info("[TIMING] candidate_id=%s stage=llm_extraction elapsed_ms=%.1f status=%s", candidate_id, t_llm, status)
        except Exception as exc:
            logger.exception("Unexpected error parsing resume for candidate id=%s: %s", candidate_id, exc)
            text, parsed, status = "", None, "FALLBACK"

        candidate.resume_status = status
        if parsed is not None:
            candidate.parsed_resume_json = parsed.model_dump_json()
            t2 = time.perf_counter()
            conf = compute_resume_confidence(parsed, text, used_ocr=used_ocr)
            t_conf = (time.perf_counter() - t2) * 1000.0
            logger.info("[TIMING] candidate_id=%s stage=confidence elapsed_ms=%.1f", candidate_id, t_conf)
            candidate.resume_confidence_json = json.dumps(conf)
            candidate.resume_needs_review = bool(conf["needs_review"])
        else:
            candidate.resume_confidence_json = json.dumps(
                {"skills": 0.0, "projects": 0.0, "education": 0.0, "overall": 0.0, "used_ocr": used_ocr, "needs_review": True}
            )
            candidate.resume_needs_review = True
        db.commit()

        logger.info(
            "Background resume processing finished for candidate id=%s status=%s needs_review=%s",
            candidate_id,
            status,
            candidate.resume_needs_review,
        )

        if candidate.track and not candidate.resume_needs_review:
            candidate.exam_status = "READY"
            db.commit()
            from app.services.question_selector import generate_resume_mcqs_background

            generate_resume_mcqs_background(candidate.id)
    finally:
        db.close()
