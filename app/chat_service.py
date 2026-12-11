"""Read-only Class Assistant chatbot equipped with SQLAlchemy SELECT-only DB tools.

Supports OpenAI-compatible tool calling (e.g. DeepSeek, OpenAI, Groq) when AI_API_KEY is set,
and falls back gracefully to deterministic read-only DB queries when unconfigured.
Strictly read-only: NO insert, update, or delete operations exist in this module.
"""

from datetime import date, timedelta
import json
import logging
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote, quote_plus

from openai import OpenAI
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.constants import NOTEBOOK_SUBJECTS
from app.models import NotebookNote, TimetableSlot, User

logger = logging.getLogger("classhub.chat")

_STRIP_HTML_RE = re.compile(r"<[^>]+>")
_TIMETABLE_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

# Subject alias matching for natural queries like "math", "sci", "eng", "sst"
_SUBJECT_ALIASES = {
    "math": "Mathematics",
    "maths": "Mathematics",
    "mathematics": "Mathematics",
    "sci": "Science",
    "science": "Science",
    "physics": "Science",
    "chemistry": "Science",
    "biology": "Science",
    "social": "Social Studies",
    "sst": "Social Studies",
    "ssc": "Social Studies",
    "history": "Social Studies",
    "geography": "Social Studies",
    "civics": "Social Studies",
    "english lit": "English Literature",
    "literature": "English Literature",
    "elit": "English Literature",
    "english lang": "English Language",
    "grammar": "English Language",
    "elang": "English Language",
    "english": "English",  # matches both English Literature & English Language
    "tamil": "Second Language",
    "2l": "Second Language",
    "second language": "Second Language",
    "hindi": "Third Language",
    "sanskrit": "Third Language",
    "3l": "Third Language",
    "third language": "Third Language",
    "computer": "Computer Science",
    "csc": "Computer Science",
    "cs": "Computer Science",
    "coding": "Computer Science",
}


def _topic_url(subject: str, topic: str) -> str:
    return f"/notebooks/{quote(subject, safe='')}/view?topic={quote_plus(topic)}"


def _subject_url(subject: str) -> str:
    return f"/notebooks/{quote(subject, safe='')}"


def _read_note_plain_text(note: NotebookNote, max_chars: int = 1200) -> str:
    parts = []
    if note.content:
        parts.append(_STRIP_HTML_RE.sub(" ", note.content))
    for pg in note.pages:
        if pg.html_filename:
            fp = settings.upload_path / Path(pg.html_filename).name
            if fp.exists():
                raw = fp.read_text(encoding="utf-8", errors="replace")
                parts.append(_STRIP_HTML_RE.sub(" ", raw))
    merged = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return merged[:max_chars]


def _match_subjects(subject_hint: str) -> list[str]:
    hint = (subject_hint or "").strip().lower()
    if not hint:
        return []
    if hint == "english":
        return ["English Literature", "English Language"]
    for alias, canonical in _SUBJECT_ALIASES.items():
        if alias == hint:
            return ["English Literature", "English Language"] if canonical == "English" else [canonical]
    return [s for s in NOTEBOOK_SUBJECTS if hint in s.lower()]


# ==============================================================================
# READ-ONLY DATABASE TOOLS (SELECT ONLY — ZERO WRITE OPERATIONS)
# ==============================================================================

def tool_get_timetable(db: Session, class_id: int, day: str = "") -> dict[str, Any]:
    rows = list(
        db.scalars(
            select(TimetableSlot)
            .where(TimetableSlot.class_id == class_id)
            .order_by(TimetableSlot.day_of_week.asc(), TimetableSlot.period_number.asc())
        )
    )
    grid: dict[str, dict[int, str]] = {d: {} for d in _TIMETABLE_DAYS}
    for r in rows:
        if r.day_of_week in grid and r.subject:
            grid[r.day_of_week][r.period_number] = r.subject

    req_day = (day or "").strip().lower()
    target_days = _TIMETABLE_DAYS
    if req_day == "today":
        today_name = date.today().strftime("%A")
        target_days = [today_name] if today_name in _TIMETABLE_DAYS else []
    elif req_day == "tomorrow":
        tmrw_name = (date.today() + timedelta(days=1)).strftime("%A")
        target_days = [tmrw_name] if tmrw_name in _TIMETABLE_DAYS else []
    elif req_day:
        matched = [d for d in _TIMETABLE_DAYS if req_day in d.lower()]
        if matched:
            target_days = matched

    schedule = {d: grid.get(d, {}) for d in target_days}
    has_any = any(bool(periods) for periods in schedule.values())
    return {
        "requested_day": day or "all",
        "schedule": schedule,
        "has_entries": has_any,
    }


def tool_get_recent_activity(
    db: Session, class_id: int, days: int = 7, subject: str = ""
) -> dict[str, Any]:
    days_clamped = max(1, min(60, int(days or 7)))
    cutoff = date.today() - timedelta(days=days_clamped - 1)
    stmt = (
        select(NotebookNote)
        .options(selectinload(NotebookNote.created_by), selectinload(NotebookNote.pages))
        .where(
            NotebookNote.class_id == class_id,
            NotebookNote.note_date >= cutoff,
        )
        .order_by(NotebookNote.note_date.desc(), NotebookNote.created_at.desc())
        .limit(20)
    )
    notes = list(db.scalars(stmt))
    matched_subjects = _match_subjects(subject)
    if matched_subjects:
        notes = [n for n in notes if n.subject in matched_subjects]

    items = []
    for n in notes:
        topic = (n.chapter or n.title or "Untitled").strip()
        items.append(
            {
                "subject": n.subject,
                "topic": topic,
                "note_date": n.note_date.isoformat(),
                "page_count": len(n.pages),
                "author": n.created_by.display_name,
                "url": _topic_url(n.subject, topic),
            }
        )
    return {"days": days_clamped, "count": len(items), "items": items}


def tool_search_notebook_topics(
    db: Session,
    class_id: int,
    query: str = "",
    subject: str = "",
    target_date: str = "",
) -> dict[str, Any]:
    stmt = (
        select(NotebookNote)
        .options(selectinload(NotebookNote.pages))
        .where(NotebookNote.class_id == class_id)
        .order_by(NotebookNote.note_date.desc(), NotebookNote.created_at.desc())
    )
    notes = list(db.scalars(stmt))

    matched_subjects = _match_subjects(subject)
    if matched_subjects:
        notes = [n for n in notes if n.subject in matched_subjects]

    if target_date:
        td = target_date.strip().lower()
        parsed_date = None
        if td == "today":
            parsed_date = date.today()
        elif td == "yesterday":
            parsed_date = date.today() - timedelta(days=1)
        else:
            try:
                parsed_date = date.fromisoformat(td)
            except ValueError:
                parsed_date = None
        if parsed_date:
            notes = [n for n in notes if n.note_date == parsed_date]

    q_words = [w for w in re.findall(r"[a-zA-Z0-9]+", (query or "").lower()) if len(w) >= 2]
    results = []
    seen_topics = set()

    for n in notes:
        topic = (n.chapter or n.title or "Untitled").strip()
        haystack = f"{n.subject} {topic} {n.title} {_read_note_plain_text(n, 800)}".lower()
        if q_words and not any(w in haystack for w in q_words):
            continue
        key = (n.subject, topic)
        if key in seen_topics:
            continue
        seen_topics.add(key)
        results.append(
            {
                "subject": n.subject,
                "topic": topic,
                "note_date": n.note_date.isoformat(),
                "page_count": len(n.pages),
                "url": _topic_url(n.subject, topic),
            }
        )
        if len(results) >= 10:
            break

    return {"count": len(results), "results": results}


def tool_list_subjects_and_topics(db: Session, class_id: int, subject: str = "") -> dict[str, Any]:
    notes = list(
        db.scalars(
            select(NotebookNote)
            .where(NotebookNote.class_id == class_id)
            .order_by(NotebookNote.note_date.desc())
        )
    )
    matched_subjects = _match_subjects(subject)
    if matched_subjects:
        topics = []
        seen = set()
        for n in notes:
            if n.subject in matched_subjects:
                topic = (n.chapter or n.title or "Untitled").strip()
                if (n.subject, topic) not in seen:
                    seen.add((n.subject, topic))
                    topics.append(
                        {
                            "subject": n.subject,
                            "topic": topic,
                            "note_date": n.note_date.isoformat(),
                            "url": _topic_url(n.subject, topic),
                        }
                    )
        return {"subjects": matched_subjects, "topics": topics[:15]}

    summary = []
    for subj in NOTEBOOK_SUBJECTS:
        subj_topics = {
            (n.chapter or n.title or "Untitled").strip()
            for n in notes
            if n.subject == subj
        }
        summary.append(
            {
                "subject": subj,
                "topic_count": len(subj_topics),
                "url": _subject_url(subj),
            }
        )
    return {"subjects": summary}


def tool_get_topic_content(db: Session, class_id: int, subject: str, topic: str) -> dict[str, Any]:
    matched_subjects = _match_subjects(subject) or [subject]
    notes = list(
        db.scalars(
            select(NotebookNote)
            .options(selectinload(NotebookNote.pages))
            .where(NotebookNote.class_id == class_id)
            .order_by(NotebookNote.note_date.desc())
        )
    )
    topic_l = (topic or "").strip().lower()
    excerpts = []
    chosen_subj = matched_subjects[0] if matched_subjects else subject
    chosen_topic = topic

    for n in notes:
        if n.subject not in matched_subjects:
            continue
        t = (n.chapter or n.title or "Untitled").strip()
        if topic_l in t.lower() or t.lower() in topic_l:
            chosen_subj = n.subject
            chosen_topic = t
            txt = _read_note_plain_text(n, 900)
            if txt:
                excerpts.append(txt)

    return {
        "subject": chosen_subj,
        "topic": chosen_topic,
        "url": _topic_url(chosen_subj, chosen_topic) if chosen_subj in NOTEBOOK_SUBJECTS else "/",
        "excerpt": "\n".join(excerpts)[:1500],
    }


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_timetable",
            "description": "Read the 5-day x 9-period school timetable. Pass day='today', 'tomorrow', 'Monday'..'Friday', or '' for all days.",
            "parameters": {
                "type": "object",
                "properties": {
                    "day": {"type": "string", "description": "Optional day filter: today, tomorrow, Monday..Friday, or empty for full week."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_activity",
            "description": "Get recent notebook topics/pages added in the last N days (e.g. days=1 for today, days=2 for yesterday/today).",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "Number of recent days to look back (default 7)."},
                    "subject": {"type": "string", "description": "Optional subject name filter."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_notebook_topics",
            "description": "Search notebook topics by keyword, subject, and/or date (today, yesterday, or YYYY-MM-DD). Returns direct links.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keyword to search in topic titles or notes (e.g. worksheet, friction, equations)."},
                    "subject": {"type": "string", "description": "Optional subject name (e.g. Science, Mathematics, English)."},
                    "target_date": {"type": "string", "description": "Optional date: today, yesterday, or YYYY-MM-DD."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_subjects_and_topics",
            "description": "List all subject notebooks with topic counts, or list all topics inside a specific subject.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Optional subject name to list topics for."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_topic_content",
            "description": "Read the text/OCR excerpt of a specific topic in a subject notebook.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string"},
                    "topic": {"type": "string"},
                },
                "required": ["subject", "topic"],
            },
        },
    },
]


def _collect_links_from_tool_output(data: Any, links: list[dict[str, str]], seen_urls: set[str]) -> None:
    if isinstance(data, dict):
        if data.get("url") and (data.get("topic") or data.get("subject")):
            url = str(data["url"])
            if url.startswith("/") and url not in seen_urls:
                label = (
                    f"{data['subject']} — {data['topic']}"
                    if data.get("topic") and data.get("subject")
                    else str(data.get("topic") or data.get("subject"))
                )
                seen_urls.add(url)
                links.append({"label": label, "url": url})
        for v in data.values():
            _collect_links_from_tool_output(v, links, seen_urls)
    elif isinstance(data, list):
        for item in data:
            _collect_links_from_tool_output(item, links, seen_urls)


def _execute_readonly_tool(db: Session, class_id: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "get_timetable":
        return tool_get_timetable(db, class_id, day=str(args.get("day", "")))
    if name == "get_recent_activity":
        return tool_get_recent_activity(
            db, class_id, days=int(args.get("days", 7) or 7), subject=str(args.get("subject", ""))
        )
    if name == "search_notebook_topics":
        return tool_search_notebook_topics(
            db,
            class_id,
            query=str(args.get("query", "")),
            subject=str(args.get("subject", "")),
            target_date=str(args.get("target_date", "")),
        )
    if name == "list_subjects_and_topics":
        return tool_list_subjects_and_topics(db, class_id, subject=str(args.get("subject", "")))
    if name == "get_topic_content":
        return tool_get_topic_content(
            db, class_id, subject=str(args.get("subject", "")), topic=str(args.get("topic", ""))
        )
    return {"error": f"Unknown read-only tool '{name}'"}


def _deterministic_fallback_answer(db: Session, class_id: int, question: str) -> dict[str, Any]:
    """Smart read-only DB query responder when AI_API_KEY is not configured."""
    q = (question or "").strip()
    ql = q.lower()
    links: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    # 1. Timetable questions
    if any(k in ql for k in ("timetable", "time table", "schedule", "periods", "period")):
        day_arg = ""
        if "tomorrow" in ql:
            day_arg = "tomorrow"
        elif "today" in ql:
            day_arg = "today"
        else:
            for d in _TIMETABLE_DAYS:
                if d.lower() in ql:
                    day_arg = d
                    break
        res = tool_get_timetable(db, class_id, day=day_arg)
        if not res["has_entries"]:
            return {
                "answer": "No timetable has been configured yet for the requested day. An admin can set it up from the Timetable view.",
                "links": [],
                "mode": "local",
            }
        lines = []
        for d, periods in res["schedule"].items():
            if periods:
                p_str = ", ".join(f"P{p}: {subj}" for p, subj in sorted(periods.items()))
                lines.append(f"{d}: {p_str}")
        return {"answer": "\n".join(lines), "links": [], "mode": "local"}

    # Detect subject mentioned in question
    detected_subject = ""
    for alias in sorted(_SUBJECT_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", ql):
            detected_subject = alias
            break

    # Detect date hint
    target_date = ""
    if "today" in ql:
        target_date = "today"
    elif "yesterday" in ql:
        target_date = "yesterday"

    # 2. "What did we do in school today / recently?"
    if any(k in ql for k in ("what did we do", "happened", "today", "yesterday", "recent")) and not any(
        k in ql for k in ("worksheet", "notes", "chapter", "topic")
    ):
        days = 1 if target_date == "today" else (2 if target_date == "yesterday" else 7)
        res = tool_get_recent_activity(db, class_id, days=days, subject=detected_subject)
        _collect_links_from_tool_output(res, links, seen_urls)
        if res["count"] == 0:
            return {
                "answer": "No notebook updates were recorded for that period yet. Tap Recent Activity to check older updates.",
                "links": [{"label": "Open Recent Activity", "url": "/recent"}],
                "mode": "local",
            }
        lines = [f"Here is what was added ({res['count']} item(s)):"]
        for item in res["items"][:6]:
            lines.append(f"- {item['subject']}: {item['topic']} ({item['note_date']})")
        return {"answer": "\n".join(lines), "links": links[:6], "mode": "local"}

    # 3. Subject / keyword search (e.g., "english notes for today", "english worksheet", "friction")
    noise = {
        "what", "did", "we", "do", "in", "school", "today", "yesterday", "for", "the", "show",
        "me", "find", "give", "where", "is", "are", "notes", "note", "please", "pls", "can",
        "you", "send", "share", "open", "get", "my", "our",
    }
    if detected_subject:
        noise.update(detected_subject.split())
    keywords = [w for w in re.findall(r"[a-zA-Z0-9]+", ql) if len(w) >= 2 and w not in noise]
    search_q = " ".join(keywords)

    res = tool_search_notebook_topics(
        db, class_id, query=search_q, subject=detected_subject, target_date=target_date
    )
    # If date-scoped search found nothing, broaden to all dates for that subject/query
    if res["count"] == 0 and target_date:
        res = tool_search_notebook_topics(db, class_id, query=search_q, subject=detected_subject)
    # If keyword search found nothing but a subject was mentioned, list that subject's topics
    if res["count"] == 0 and detected_subject:
        res = tool_search_notebook_topics(db, class_id, query="", subject=detected_subject)

    _collect_links_from_tool_output(res, links, seen_urls)
    if res["count"] > 0:
        lines = [f"Found {res['count']} matching topic(s):"]
        for item in res["results"][:6]:
            lines.append(f"- {item['subject']}: {item['topic']} ({item['note_date']})")
        return {"answer": "\n".join(lines), "links": links[:6], "mode": "local"}

    # Fallback: link to matched subject notebook or main notebooks shelf
    matched_subjs = _match_subjects(detected_subject)
    if matched_subjs:
        subj_links = [{"label": f"Open {s} Notebook", "url": _subject_url(s)} for s in matched_subjs]
        return {
            "answer": f"I couldn't find matching topics yet in {', '.join(matched_subjs)}. You can open the notebook directly below:",
            "links": subj_links,
            "mode": "local",
        }

    return {
        "answer": "I didn't find a direct match in the notebooks yet. Try asking about a subject (e.g., 'Science notes', 'English worksheet', 'today's timetable') or check Recent Activity.",
        "links": [{"label": "Open Notebooks", "url": "/"}, {"label": "Recent Activity", "url": "/recent"}],
        "mode": "local",
    }


def answer_student_question(db: Session, user: User, question: str) -> dict[str, Any]:
    """Answer a student/parent question using read-only DB tools (LLM tool-calling + local fallback)."""
    cleaned = (question or "").strip()
    if not cleaned:
        return {"answer": "Ask me anything about your timetable, today's classes, or subject notes!", "links": [], "mode": "local"}

    if not settings.ai_enabled:
        return _deterministic_fallback_answer(db, user.class_id, cleaned)

    today_str = date.today().isoformat()
    today_day = date.today().strftime("%A")
    system_prompt = (
        "You are ClassHub's helpful, strictly READ-ONLY school assistant for students and parents. "
        f"Today is {today_day}, {today_str}. "
        "Use the provided read-only database tools to look up the timetable, recent school activity, "
        "or notebook topics before answering. Never make up notes or timetable slots that aren't in the DB. "
        "Keep answers concise, friendly, and clear. Never claim you can edit, create, or delete data."
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": cleaned},
    ]
    collected_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    try:
        client = OpenAI(
            api_key=settings.ai_api_key.strip(),
            base_url=settings.ai_base_url.strip() or "https://api.openai.com/v1",
            timeout=25.0,
        )
        model = settings.ai_model.strip() or "deepseek-chat"

        for _ in range(4):
            resp = client.chat.completions.create(
                model=model,
                temperature=0.2,
                messages=messages,
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
            )
            msg = resp.choices[0].message
            tool_calls = msg.tool_calls or []

            if not tool_calls:
                answer_text = (msg.content or "").strip() or "Here is what I found."
                return {"answer": answer_text, "links": collected_links[:6], "mode": "ai"}

            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}",
                            },
                        }
                        for tc in tool_calls
                    ],
                }
            )

            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except ValueError:
                    args = {}
                tool_result = _execute_readonly_tool(db, user.class_id, tc.function.name, args)
                _collect_links_from_tool_output(tool_result, collected_links, seen_urls)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_result),
                    }
                )

        return {
            "answer": "Here are the matching items I found in your class notebooks:",
            "links": collected_links[:6],
            "mode": "ai",
        }
    except Exception as exc:
        logger.exception("Chatbot LLM call failed; falling back to local read-only query: %s", exc)
        return _deterministic_fallback_answer(db, user.class_id, cleaned)
