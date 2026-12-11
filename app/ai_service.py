"""OpenAI-compatible AI categorizer with graceful fallback to manual mode."""

import json
import logging
from datetime import date
from typing import Any

from openai import OpenAI

from app.config import settings
from app.constants import ARTIFACT_TYPES, NOTEBOOK_SUBJECTS, POST_CATEGORIES, SUBJECTS

logger = logging.getLogger("classhub.ai")


def is_ai_available() -> bool:
    return settings.ai_enabled


def _call_json_llm(system_prompt: str, user_text: str) -> dict[str, Any]:
    client = OpenAI(
        api_key=settings.ai_api_key.strip(),
        base_url=settings.ai_base_url.strip() or "https://api.openai.com/v1",
        timeout=25.0,
    )
    response = client.chat.completions.create(
        model=settings.ai_model.strip() or "deepseek-chat",
        temperature=0.1,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
    )
    content = (response.choices[0].message.content or "").strip()
    if content.startswith("```"):
        content = content.strip("`")
        if content.lower().startswith("json"):
            content = content[4:].strip()
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from AI")
    return parsed


def categorize_with_ai(raw_text: str) -> dict[str, Any]:
    """Categorize raw class text into unified Post fields."""
    if not settings.ai_enabled:
        return {
            "available": False,
            "fields": {},
            "message": "AI is not configured (set AI_API_KEY in .env). Please fill the fields manually.",
        }

    cleaned = (raw_text or "").strip()
    if not cleaned:
        return {
            "available": True,
            "fields": {},
            "message": "Paste a message or note first, then click Auto-Categorize.",
        }

    today_str = date.today().isoformat()
    system_prompt = (
        "You categorize informal school class updates into structured JSON. "
        "Return ONLY valid JSON with no markdown code fences. "
        f"Today's date is {today_str}. "
        f"Pick the single best category from: {POST_CATEGORIES}. "
        f"Pick the single best subject from: {SUBJECTS}. "
        "For homework, include ONLY questions and instructions — never provide solved answers. "
        "Return JSON with exact keys: "
        '{"category": str, "subject": str, "title": str, "content": str, '
        '"relevant_date": "YYYY-MM-DD or empty string", "tags": "comma-separated optional tags"}'
    )

    try:
        parsed = _call_json_llm(system_prompt, cleaned)
        return {
            "available": True,
            "fields": parsed,
            "message": "Categorized by AI. Review the fields below and click Post.",
        }
    except Exception as exc:
        logger.exception("AI categorization failed: %s", exc)
        return {
            "available": False,
            "fields": {},
            "message": f"AI unavailable ({type(exc).__name__}). Switched to manual mode.",
        }


def categorize_notebook_note_with_ai(
    raw_text: str,
    default_subject: str,
    existing_chapters: list[str] | None = None,
) -> dict[str, Any]:
    """Auto-populate notebook metadata (title, chapter, artifact_type, subject, note_date) from OCR text."""
    if not settings.ai_enabled:
        return {"available": False, "fields": {}}

    cleaned = (raw_text or "").strip()
    if not cleaned:
        return {"available": True, "fields": {}}

    today_str = date.today().isoformat()
    chapters_hint = (
        f"Existing chapters in this subject notebook: {existing_chapters}. "
        "If the note clearly belongs to one of these existing chapters, return that EXACT chapter name. "
        "If it is clearly a different chapter, return the new chapter name. "
        "If you cannot determine the chapter from the text, return an empty string \"\" for chapter."
        if existing_chapters
        else "Extract the chapter name if clearly mentioned; otherwise return an empty string \"\" for chapter."
    )
    system_prompt = (
        "You extract structured metadata from school notebook notes (often OCR'd from student pages). "
        "Return ONLY valid JSON with no markdown fences. "
        f"Today's date is {today_str}. Default subject is '{default_subject}'. "
        f"Valid subjects: {NOTEBOOK_SUBJECTS}. "
        f"Valid artifact_types: {ARTIFACT_TYPES}. "
        f"{chapters_hint} "
        "Return JSON with exact keys: "
        '{"subject": str, "chapter": str, "artifact_type": str, "title": str, "note_date": "YYYY-MM-DD"}'
    )

    try:
        parsed = _call_json_llm(system_prompt, cleaned[:4000])
        return {"available": True, "fields": parsed}
    except Exception as exc:
        logger.exception("AI notebook metadata extraction failed: %s", exc)
        return {"available": False, "fields": {}}
