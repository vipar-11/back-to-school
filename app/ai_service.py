"""OpenAI-compatible AI parser with graceful fallback to manual mode."""

import json
from datetime import date
from typing import Any

from openai import OpenAI

from app.config import settings
from app.constants import (
    REMINDER_CATEGORIES,
    RESOURCE_TYPES,
    SUBJECTS,
    SUBMISSION_FORMATS,
    TRACK_OPTIONS,
)


def is_ai_available() -> bool:
    return settings.ai_enabled


def parse_message_with_ai(raw_text: str, entry_type: str = "homework") -> dict[str, Any]:
    """Parse a raw student/parent/teacher message into structured form fields.

    Returns a dict with:
      - available: bool (whether AI ran)
      - fields: dict of suggested form fields
      - message: status or fallback explanation
    """
    if not settings.ai_enabled:
        return {
            "available": False,
            "fields": {},
            "message": "AI is not configured (set AI_API_KEY in .env). Please fill the form manually.",
        }

    cleaned = (raw_text or "").strip()
    if not cleaned:
        return {
            "available": True,
            "fields": {},
            "message": "Please paste some text to parse.",
        }

    today_str = date.today().isoformat()
    system_prompt = (
        "You extract structured school class updates from informal messages. "
        "Return ONLY valid JSON with no markdown fences. "
        f"Today's date is {today_str}. "
        f"Valid subjects: {SUBJECTS}. "
        f"Valid tracks: {TRACK_OPTIONS}. "
        f"Valid submission_formats: {SUBMISSION_FORMATS}. "
        f"Valid reminder_categories: {REMINDER_CATEGORIES}. "
        f"Valid resource_types: {RESOURCE_TYPES}. "
        "For homework, include ONLY questions/instructions, never provide solved answers."
    )

    schema_hints = {
        "homework": (
            'Return JSON: {"subject": str, "title": str, "instructions": str, '
            '"submission_format": str, "due_date": "YYYY-MM-DD", "track": str}'
        ),
        "reminder": (
            'Return JSON: {"category": str, "title": str, "details": str, '
            '"target_date": "YYYY-MM-DD", "track": str}'
        ),
        "test": (
            'Return JSON: {"subject": str, "title": str, "portions": str, '
            '"test_date": "YYYY-MM-DD", "track": str}'
        ),
        "daily": (
            'Return JSON: {"subject": str, "summary": str, '
            '"log_date": "YYYY-MM-DD", "track": str}'
        ),
        "vault": (
            'Return JSON: {"subject": str, "chapter": str, "resource_type": str, '
            '"title": str, "description": str, "resource_date": "YYYY-MM-DD", "track": str}'
        ),
    }
    hint = schema_hints.get(entry_type, schema_hints["homework"])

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
                {"role": "user", "content": f"{hint}\n\nMessage:\n{cleaned}"},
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
            "message": "Fields auto-filled by AI. Please review before saving.",
        }
    except Exception as exc:
        return {
            "available": False,
            "fields": {},
            "message": f"AI parse unavailable ({type(exc).__name__}). Switched to manual mode.",
        }
