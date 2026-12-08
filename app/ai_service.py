"""OpenAI-compatible AI categorizer with graceful fallback to manual mode."""

import json
from datetime import date
from typing import Any

from openai import OpenAI

from app.config import settings
from app.constants import POST_CATEGORIES, SUBJECTS


def is_ai_available() -> bool:
    return settings.ai_enabled


def categorize_with_ai(raw_text: str) -> dict[str, Any]:
    """Categorize raw class text into unified Post fields.

    Returns:
      - available: bool
      - fields: dict (category, subject, title, content, relevant_date, tags)
      - message: status or manual-fallback note
    """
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
        '"relevant_date": "YYYY-MM-DD or empty string", "tags": "comma-separated optional tags like 2L:Tamil, Batch 1, A4 Sheet"}'
    )

    try:
        client = OpenAI(
            api_key=settings.ai_api_key.strip(),
            base_url=settings.ai_base_url.strip() or "https://api.openai.com/v1",
            timeout=20.0,
        )
        response = client.chat.completions.create(
            model=settings.ai_model.strip() or "gpt-4o-mini",
            temperature=0.1,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": cleaned},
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
        return {
            "available": True,
            "fields": parsed,
            "message": "Categorized by AI. Review the fields below and click Post.",
        }
    except Exception as exc:
        return {
            "available": False,
            "fields": {},
            "message": f"AI unavailable ({type(exc).__name__}). Switched to manual mode.",
        }
