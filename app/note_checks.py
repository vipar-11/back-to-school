"""Deterministic Bag-of-Words checks for duplicate detection and subject relevance (no RAG)."""

from collections import Counter
import math
import re
from typing import Any

from app.constants import SUBJECT_KEYWORDS

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was",
    "were", "will", "with", "we", "you", "your", "our", "they", "their", "not", "but",
    "can", "do", "does", "did", "done", "into", "about", "after", "before", "also",
    "each", "more", "most", "some", "such", "than", "then", "there", "these", "those",
    "very", "when", "where", "which", "who", "why", "how", "all", "any", "both",
    "note", "notes", "page", "pages", "question", "questions", "answer", "answers",
    "class", "chapter", "unit", "lesson", "homework", "classwork", "write", "read",
}

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F\u0B80-\u0BFF]+")
_STRIP_HTML_RE = re.compile(r"<[^>]+>")


def tokenize(text: str) -> list[str]:
    """Strip any HTML tags, then tokenize alphanumeric + Devanagari/Tamil with stopword filtering."""
    plain = _STRIP_HTML_RE.sub(" ", text or "")
    raw_tokens = _TOKEN_RE.findall(plain.lower())
    return [t for t in raw_tokens if len(t) >= 2 and t not in STOPWORDS]


def bow_vector(text: str) -> Counter[str]:
    return Counter(tokenize(text))


def bow_cosine_similarity(text_a: str, text_b: str) -> float:
    vec_a = bow_vector(text_a)
    vec_b = bow_vector(text_b)
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a.keys()) & set(vec_b.keys())
    if not common:
        return 0.0
    dot = sum(vec_a[w] * vec_b[w] for w in common)
    mag_a = math.sqrt(sum(v * v for v in vec_a.values()))
    mag_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def bow_jaccard_similarity(text_a: str, text_b: str) -> float:
    set_a = set(tokenize(text_a))
    set_b = set(tokenize(text_b))
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def check_duplicates(
    new_title: str,
    new_content: str,
    existing_notes: list[Any],
    threshold: float = 0.60,
) -> list[dict[str, Any]]:
    """Compare new note body/OCR content against existing notes using Bag-of-Words similarity."""
    candidate_text = (new_content or "").strip()
    if len(tokenize(candidate_text)) < 3:
        return []

    matches = []
    for note in existing_notes:
        existing_text = (note.content or "").strip()
        if len(tokenize(existing_text)) < 3:
            continue
        cos = bow_cosine_similarity(candidate_text, existing_text)
        jac = bow_jaccard_similarity(candidate_text, existing_text)
        # Combined score favors cosine while respecting shared unique vocabulary
        score = max(cos, (cos + jac) / 2.0)
        if score >= threshold:
            matches.append(
                {
                    "id": note.id,
                    "title": note.title,
                    "chapter": note.chapter,
                    "note_date": note.note_date.isoformat(),
                    "similarity_pct": round(score * 100),
                }
            )

    matches.sort(key=lambda m: m["similarity_pct"], reverse=True)
    return matches[:3]


def check_subject_relevance(
    title: str,
    chapter: str,
    content: str,
    selected_subject: str,
) -> dict[str, Any]:
    """Check whether note tokens align with selected_subject vs other subjects using BoW keywords."""
    tokens = set(tokenize(f"{title}\n{chapter}\n{content}"))
    if len(tokens) < 3 or selected_subject not in SUBJECT_KEYWORDS:
        return {
            "is_relevant": True,
            "selected_subject": selected_subject,
            "suggested_subject": None,
            "message": "",
            "matched_keywords": [],
        }

    scores: dict[str, set[str]] = {}
    for subj, kw_set in SUBJECT_KEYWORDS.items():
        scores[subj] = tokens & kw_set

    selected_hits = scores.get(selected_subject, set())
    best_subject = max(scores.keys(), key=lambda s: len(scores[s]))
    best_hits = scores[best_subject]

    # Alert only when another subject clearly outscores the selected subject
    # (at least 2 keyword hits in the other subject and strictly more than selected)
    if (
        best_subject != selected_subject
        and len(best_hits) >= 2
        and len(best_hits) >= len(selected_hits) + 2
    ):
        sample_words = ", ".join(sorted(best_hits)[:5])
        return {
            "is_relevant": False,
            "selected_subject": selected_subject,
            "suggested_subject": best_subject,
            "matched_keywords": sorted(best_hits)[:8],
            "message": (
                f"Subject mismatch alert: This note looks more relevant to '{best_subject}' "
                f"(matched: {sample_words}) than '{selected_subject}'. "
                "Please double-check the subject or confirm to save anyway."
            ),
        }

    return {
        "is_relevant": True,
        "selected_subject": selected_subject,
        "suggested_subject": None,
        "matched_keywords": sorted(selected_hits)[:8],
        "message": "",
    }
