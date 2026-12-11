from datetime import date
import json
from pathlib import Path
from typing import List
from urllib.parse import quote, quote_plus
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.ai_service import categorize_notebook_note_with_ai, is_ai_available
from app.auth import get_current_user, require_admin
from app.config import settings
from app.constants import ARTIFACT_TYPES, IMAGE_PREVIEW_EXTENSIONS, NOTEBOOK_SUBJECTS
from app.database import get_db
from app.file_service import delete_stored_file
from app.models import NotebookAttachment, NotebookNote, NotebookPage, NotebookTopicOrder, User
from app.note_checks import check_duplicates, check_subject_relevance
from app.ocr_service import (
    extract_text_from_upload,
    is_html_content,
    is_sarvam_available,
    redo_ocr_for_page,
    sanitize_ocr_html,
    save_and_process_pages,
)
from app.templates_env import templates

router = APIRouter()


class NoteCheckRequest(BaseModel):
    subject: str
    title: str = ""
    chapter: str = ""
    content: str = ""


def _validate_subject(subject: str) -> str:
    if subject not in NOTEBOOK_SUBJECTS:
        raise HTTPException(status_code=404, detail="Subject notebook not found")
    return subject


def _is_image_filename(filename: str) -> bool:
    return Path(filename or "").suffix.lower() in IMAGE_PREVIEW_EXTENSIONS


def _native_kind(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext in IMAGE_PREVIEW_EXTENSIONS:
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in (".html", ".htm"):
        return "html"
    return "doc"


def _get_subject_chapters(db: Session, class_id: int, subject: str) -> list[str]:
    return [
        c
        for c in db.scalars(
            select(NotebookNote.chapter)
            .where(
                NotebookNote.class_id == class_id,
                NotebookNote.subject == subject,
                NotebookNote.chapter != "",
            )
            .distinct()
            .order_by(NotebookNote.chapter.asc())
        )
    ]


def _read_pages_text_for_checks(pages_meta: list[dict]) -> str:
    """Read individual HTML files in memory ONLY for Bag-of-Words checks (files stay untouched)."""
    parts = []
    for p in pages_meta:
        hname = Path(str(p.get("html_filename") or "")).name
        if hname:
            fpath = settings.upload_path / hname
            if fpath.exists():
                parts.append(fpath.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def _existing_notes_for_checks(db: Session, class_id: int, subject: str):
    """Build lightweight check proxies combining note content and any per-page HTML files in memory."""
    notes = list(
        db.scalars(
            select(NotebookNote)
            .options(selectinload(NotebookNote.pages))
            .where(
                NotebookNote.class_id == class_id,
                NotebookNote.subject == subject,
            )
        )
    )
    proxies = []
    for n in notes:
        combined = [n.content or ""]
        for pg in n.pages:
            if pg.html_filename:
                fp = settings.upload_path / Path(pg.html_filename).name
                if fp.exists():
                    combined.append(fp.read_text(encoding="utf-8", errors="replace"))

        class _Proxy:
            pass

        pr = _Proxy()
        pr.id = n.id
        pr.title = n.title
        pr.chapter = n.chapter
        pr.note_date = n.note_date
        pr.content = "\n".join(combined)
        proxies.append(pr)
    return proxies


def _render_notebooks_shelf(request: Request, notice: str, db: Session, user: User):
    notes = list(
        db.scalars(
            select(NotebookNote)
            .where(NotebookNote.class_id == user.class_id)
        )
    )
    stats: dict[str, dict] = {}
    for n in notes:
        entry = stats.setdefault(n.subject, {"topics": set(), "latest_date": n.note_date})
        topic_name = (n.chapter or n.title or "Untitled").strip()
        entry["topics"].add(topic_name)
        if n.note_date > entry["latest_date"]:
            entry["latest_date"] = n.note_date

    subject_cards = [
        {
            "subject": s,
            "url_slug": quote(s, safe=""),
            "topic_count": len(stats[s]["topics"]) if s in stats else 0,
            "latest_date": stats[s]["latest_date"] if s in stats else None,
        }
        for s in NOTEBOOK_SUBJECTS
    ]

    return templates.TemplateResponse(
        request,
        "notebooks.html",
        {
            "user": user,
            "active_tab": "notebooks",
            "notice": notice,
            "subject_cards": subject_cards,
        },
    )


@router.get("/recent", response_class=HTMLResponse)
def recent_activity_page(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Latest activity across all subject notebooks so users can jump straight in."""
    recent_notes = list(
        db.scalars(
            select(NotebookNote)
            .options(selectinload(NotebookNote.created_by), selectinload(NotebookNote.pages))
            .where(NotebookNote.class_id == user.class_id)
            .order_by(NotebookNote.created_at.desc())
            .limit(40)
        )
    )
    activities = []
    for n in recent_notes:
        topic_name = (n.chapter or n.title or "Untitled").strip()
        activities.append(
            {
                "subject": n.subject,
                "topic": topic_name,
                "url": f"/notebooks/{quote(n.subject, safe='')}/view?topic={quote_plus(topic_name)}",
                "page_count": len(n.pages),
                "note_date": n.note_date,
                "created_at": n.created_at,
                "author": n.created_by.display_name,
            }
        )

    return templates.TemplateResponse(
        request,
        "recent.html",
        {
            "user": user,
            "active_tab": "recent",
            "activities": activities,
        },
    )


@router.get("/", response_class=HTMLResponse)
def home_notebooks_shelf(
    request: Request,
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _render_notebooks_shelf(request, notice, db, user)


@router.get("/notebooks", response_class=HTMLResponse)
def notebooks_shelf(
    request: Request,
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _render_notebooks_shelf(request, notice, db, user)


def _get_topic_order_map(db: Session, class_id: int, subject: str) -> dict[str, int]:
    rows = db.scalars(
        select(NotebookTopicOrder)
        .where(
            NotebookTopicOrder.class_id == class_id,
            NotebookTopicOrder.subject == subject,
        )
        .order_by(NotebookTopicOrder.sort_order.asc(), NotebookTopicOrder.id.asc())
    ).all()
    return {r.topic: r.sort_order for r in rows}


def _sync_topic_orders(db: Session, class_id: int, subject: str, topics_in_order: list[str]) -> list[NotebookTopicOrder]:
    """Ensure every topic in topics_in_order has a NotebookTopicOrder row with clean sequential sort_order."""
    existing_rows = list(
        db.scalars(
            select(NotebookTopicOrder)
            .where(
                NotebookTopicOrder.class_id == class_id,
                NotebookTopicOrder.subject == subject,
            )
            .order_by(NotebookTopicOrder.sort_order.asc(), NotebookTopicOrder.id.asc())
        )
    )
    by_topic = {r.topic: r for r in existing_rows}
    ordered_rows: list[NotebookTopicOrder] = []

    # Keep existing ordered topics that still exist
    topic_set = set(topics_in_order)
    for r in existing_rows:
        if r.topic in topic_set:
            ordered_rows.append(r)

    # Append any new topics not yet in NotebookTopicOrder
    for t in topics_in_order:
        if t not in by_topic:
            new_row = NotebookTopicOrder(
                class_id=class_id,
                subject=subject,
                topic=t,
                sort_order=len(ordered_rows) + 1,
            )
            db.add(new_row)
            ordered_rows.append(new_row)

    for idx, r in enumerate(ordered_rows, 1):
        r.sort_order = idx
    db.flush()
    return ordered_rows


@router.get("/notebooks/{subject}", response_class=HTMLResponse)
def subject_notebook_view(
    subject: str,
    request: Request,
    q: str = Query(default=""),
    artifact_type: str = Query(default=""),
    reorder: int = Query(default=0),
    notice: str = "",
    error: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Table of Contents view for a subject notebook."""
    valid_subject = _validate_subject(subject)

    stmt = (
        select(NotebookNote)
        .options(
            selectinload(NotebookNote.created_by),
            selectinload(NotebookNote.pages),
        )
        .where(
            NotebookNote.class_id == user.class_id,
            NotebookNote.subject == valid_subject,
        )
    )
    if artifact_type.strip():
        stmt = stmt.where(NotebookNote.artifact_type == artifact_type.strip())
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                NotebookNote.title.ilike(like),
                NotebookNote.chapter.ilike(like),
                NotebookNote.content.ilike(like),
                NotebookNote.artifact_type.ilike(like),
            )
        )

    notes = list(db.scalars(stmt.order_by(NotebookNote.note_date.desc(), NotebookNote.created_at.desc())))

    grouped: dict[str, dict] = {}
    for n in notes:
        topic_name = (n.chapter or n.title or "Untitled").strip()
        if topic_name not in grouped:
            grouped[topic_name] = {
                "topic": topic_name,
                "topic_url": f"/notebooks/{quote(valid_subject, safe='')}/view?topic={quote_plus(topic_name)}",
                "note_count": 0,
                "page_count": 0,
                "artifact_types": [],
                "latest_date": n.note_date,
            }
        entry = grouped[topic_name]
        entry["note_count"] += 1
        entry["page_count"] += len(n.pages)
        if n.artifact_type not in entry["artifact_types"]:
            entry["artifact_types"].append(n.artifact_type)
        if n.note_date > entry["latest_date"]:
            entry["latest_date"] = n.note_date

    order_map = _get_topic_order_map(db, user.class_id, valid_subject)
    toc_items = list(grouped.values())
    toc_items.sort(key=lambda item: (order_map.get(item["topic"], 10_000), -item["latest_date"].toordinal()))

    return templates.TemplateResponse(
        request,
        "notebook_subject.html",
        {
            "user": user,
            "active_tab": "notebooks",
            "subject": valid_subject,
            "subject_slug": quote(valid_subject, safe=""),
            "toc_items": toc_items,
            "total_notes": len(notes),
            "artifact_types": ARTIFACT_TYPES,
            "q": q,
            "selected_artifact": artifact_type,
            "reorder_mode": bool(reorder),
            "notice": notice,
            "error": error,
        },
    )


@router.post("/notebooks/{subject}/reorder-topics")
def reorder_subject_topics(
    subject: str,
    topic: str = Form(...),
    direction: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    valid_subject = _validate_subject(subject)
    notes = list(
        db.scalars(
            select(NotebookNote)
            .where(
                NotebookNote.class_id == user.class_id,
                NotebookNote.subject == valid_subject,
            )
            .order_by(NotebookNote.note_date.desc(), NotebookNote.created_at.desc())
        )
    )
    unique_topics: list[str] = []
    for n in notes:
        t = (n.chapter or n.title or "Untitled").strip()
        if t not in unique_topics:
            unique_topics.append(t)

    ordered_rows = _sync_topic_orders(db, user.class_id, valid_subject, unique_topics)
    idx = next((i for i, r in enumerate(ordered_rows) if r.topic == topic.strip()), -1)
    if idx != -1:
        if direction == "up" and idx > 0:
            ordered_rows[idx].sort_order, ordered_rows[idx - 1].sort_order = (
                ordered_rows[idx - 1].sort_order,
                ordered_rows[idx].sort_order,
            )
        elif direction == "down" and idx < len(ordered_rows) - 1:
            ordered_rows[idx].sort_order, ordered_rows[idx + 1].sort_order = (
                ordered_rows[idx + 1].sort_order,
                ordered_rows[idx].sort_order,
            )
    db.commit()
    return RedirectResponse(url=f"/notebooks/{quote(valid_subject, safe='')}?reorder=1", status_code=303)


@router.get("/notebooks/{subject}/view", response_class=HTMLResponse)
def subject_notebook_topic_view(
    subject: str,
    request: Request,
    topic: str = Query(default=""),
    edit: int = Query(default=0),
    notice: str = "",
    error: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """View all notes and unified paginated pages inside a single Topic."""
    valid_subject = _validate_subject(subject)
    clean_topic = topic.strip()

    all_notes = list(
        db.scalars(
            select(NotebookNote)
            .options(
                selectinload(NotebookNote.created_by),
                selectinload(NotebookNote.pages),
                selectinload(NotebookNote.attachments),
            )
            .where(
                NotebookNote.class_id == user.class_id,
                NotebookNote.subject == valid_subject,
            )
            .order_by(NotebookNote.note_date.desc(), NotebookNote.created_at.desc())
        )
    )

    notes = [
        n for n in all_notes if (n.chapter or n.title or "Untitled").strip() == clean_topic
    ]

    topic_pages: list[NotebookPage] = []
    for n in notes:
        topic_pages.extend(n.pages)
    topic_pages.sort(key=lambda pg: (pg.page_number, pg.id))

    artifact_badges: list[str] = []
    for n in notes:
        if n.artifact_type not in artifact_badges:
            artifact_badges.append(n.artifact_type)

    return templates.TemplateResponse(
        request,
        "notebook_topic.html",
        {
            "user": user,
            "active_tab": "notebooks",
            "subject": valid_subject,
            "subject_slug": quote(valid_subject, safe=""),
            "topic": clean_topic or "Topic",
            "topic_encoded": quote_plus(clean_topic),
            "notes": notes,
            "topic_pages": topic_pages,
            "artifact_badges": artifact_badges,
            "edit_mode": bool(edit),
            "notice": notice,
            "error": error,
            "is_image_filename": _is_image_filename,
            "native_kind": _native_kind,
        },
    )


@router.post("/notebooks/{subject}/reorder-pages")
def reorder_topic_pages(
    subject: str,
    topic: str = Form(...),
    page_id: int = Form(...),
    direction: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    valid_subject = _validate_subject(subject)
    clean_topic = topic.strip()

    all_notes = list(
        db.scalars(
            select(NotebookNote)
            .options(selectinload(NotebookNote.pages))
            .where(
                NotebookNote.class_id == user.class_id,
                NotebookNote.subject == valid_subject,
            )
        )
    )
    topic_pages: list[NotebookPage] = []
    for n in all_notes:
        if (n.chapter or n.title or "Untitled").strip() == clean_topic:
            topic_pages.extend(n.pages)
    topic_pages.sort(key=lambda pg: (pg.page_number, pg.id))

    for idx, pg in enumerate(topic_pages, 1):
        pg.page_number = idx

    pos = next((i for i, pg in enumerate(topic_pages) if pg.id == page_id), -1)
    if pos != -1:
        if direction == "up" and pos > 0:
            topic_pages[pos].page_number, topic_pages[pos - 1].page_number = (
                topic_pages[pos - 1].page_number,
                topic_pages[pos].page_number,
            )
        elif direction == "down" and pos < len(topic_pages) - 1:
            topic_pages[pos].page_number, topic_pages[pos + 1].page_number = (
                topic_pages[pos + 1].page_number,
                topic_pages[pos].page_number,
            )

    db.commit()
    return RedirectResponse(
        url=f"/notebooks/{quote(valid_subject, safe='')}/view?topic={quote_plus(clean_topic)}&edit=1",
        status_code=303,
    )


@router.post("/notebooks/{subject}/notes/{note_id}/pages/{page_id}/delete")
def delete_notebook_page(
    subject: str,
    note_id: int,
    page_id: int,
    topic: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Delete a single page from a topic (along with its original & HTML files)."""
    valid_subject = _validate_subject(subject)
    pg = db.get(NotebookPage, page_id)
    if not pg or pg.note_id != note_id or pg.note.class_id != user.class_id:
        raise HTTPException(status_code=404, detail="Page not found")

    parent_note = db.scalar(
        select(NotebookNote)
        .options(selectinload(NotebookNote.pages))
        .where(NotebookNote.id == note_id)
    )
    topic_name = topic.strip() or (parent_note.chapter or parent_note.title or "Untitled").strip()

    if user.role == "admin" or (parent_note and parent_note.created_by_id == user.id):
        if pg.stored_filename:
            delete_stored_file(pg.stored_filename)
        if pg.html_filename:
            delete_stored_file(pg.html_filename)
        db.delete(pg)
        db.flush()

        # If this was the last page of a page-only note (no text content), remove the empty parent note
        if parent_note:
            db.refresh(parent_note)
            if not parent_note.pages and not (parent_note.content or "").strip():
                db.delete(parent_note)
        db.commit()

    return RedirectResponse(
        url=f"/notebooks/{quote(valid_subject, safe='')}/view?topic={quote_plus(topic_name)}&edit=1&notice=Page+deleted.",
        status_code=303,
    )


@router.post("/notebooks/{subject}/notes/{note_id}/pages/{page_id}/replace-image")
async def replace_notebook_page_image(
    subject: str,
    note_id: int,
    page_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Replace an existing page's saved image after cropping/rotating in Topic Edit mode."""
    _validate_subject(subject)
    pg = db.get(NotebookPage, page_id)
    if not pg or pg.note_id != note_id or pg.note.class_id != user.class_id:
        raise HTTPException(status_code=404, detail="Page not found")

    raw_bytes = await file.read()
    if not raw_bytes:
        return JSONResponse({"ok": False, "error": "Empty image"}, status_code=400)

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        return JSONResponse({"ok": False, "error": "Image too large"}, status_code=400)

    old_stored = pg.stored_filename
    new_stored = f"{uuid.uuid4().hex}.jpg"
    (settings.upload_path / new_stored).write_bytes(raw_bytes)
    pg.stored_filename = new_stored
    pg.file_size = len(raw_bytes)
    pg.content_type = file.content_type or "image/jpeg"
    db.commit()
    if old_stored and old_stored != new_stored:
        delete_stored_file(old_stored)
    return JSONResponse({"ok": True, "file_size": len(raw_bytes), "stored_filename": new_stored})


@router.get("/notebooks/{subject}/add", response_class=HTMLResponse)
def add_notebook_note_page(
    subject: str,
    request: Request,
    mode: str = Query(default="camera"),
    topic: str = Query(default=""),
    error: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    valid_subject = _validate_subject(subject)
    valid_mode = mode if mode in ("camera", "doc", "manual") else "camera"
    existing_chapters = _get_subject_chapters(db, user.class_id, valid_subject)
    preselected_topic = topic.strip()
    return templates.TemplateResponse(
        request,
        "notebook_add.html",
        {
            "user": user,
            "active_tab": "notebooks",
            "subject": valid_subject,
            "subject_slug": quote(valid_subject, safe=""),
            "subjects": NOTEBOOK_SUBJECTS,
            "existing_chapters": existing_chapters,
            "artifact_types": ARTIFACT_TYPES,
            "today_iso": date.today().isoformat(),
            "mode": valid_mode,
            "preselected_topic": preselected_topic,
            "show_review_form": valid_mode == "manual",
            "sarvam_available": is_sarvam_available(),
            "ai_available": is_ai_available(),
            "error": error,
            "warnings": None,
            "form_data": {
                "subject": valid_subject,
                "note_date": date.today().isoformat(),
                "chapter": preselected_topic,
                "artifact_type": "Class Notes",
                "title": "",
                "content": "",
                "source_filename": "",
                "saved_pages_json": "[]",
            },
        },
    )


@router.post("/api/notebooks/ocr")
async def api_notebook_ocr(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
):
    result = await extract_text_from_upload(file)
    return JSONResponse(result)


@router.post("/api/notebooks/process")
async def api_notebook_process(
    subject: str = Form("Mathematics"),
    files: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save EACH page as its own original file + its own individual HTML file (no merging)."""
    valid_subject = subject if subject in NOTEBOOK_SUBJECTS else NOTEBOOK_SUBJECTS[0]
    ocr_result = await save_and_process_pages(files)
    pages = ocr_result.get("pages", [])

    # Add preview URLs and native format kind for Step 2 paginated preview
    for pg in pages:
        pg["html_preview_url"] = f"/notebook-preview-file/{pg['html_filename']}" if pg.get("html_filename") else ""
        pg["original_preview_url"] = (
            f"/notebook-preview-file/{pg['stored_filename']}?inline=true" if pg.get("stored_filename") else ""
        )
        pg["is_image"] = _is_image_filename(pg.get("original_filename", ""))
        pg["native_kind"] = _native_kind(pg.get("original_filename", ""))

    existing_chapters = _get_subject_chapters(db, user.class_id, valid_subject)

    if not ocr_result["ok"]:
        return JSONResponse(
            {
                "ok": False,
                "message": ocr_result["message"],
                "pages": pages,
                "existing_chapters": existing_chapters,
                "chapter_detected": False,
                "metadata": {},
                "checks": None,
            }
        )

    combined_for_checks = ocr_result.get("combined_for_checks", "")
    ai_meta = categorize_notebook_note_with_ai(
        combined_for_checks,
        valid_subject,
        existing_chapters=existing_chapters,
    )
    suggested_fields = ai_meta.get("fields", {})
    chapter_detected = bool((suggested_fields.get("chapter") or "").strip())

    check_subject = suggested_fields.get("subject")
    if check_subject not in NOTEBOOK_SUBJECTS:
        check_subject = valid_subject

    existing_proxies = _existing_notes_for_checks(db, user.class_id, check_subject)
    duplicates = check_duplicates(
        new_title=suggested_fields.get("title", ""),
        new_content=combined_for_checks,
        existing_notes=existing_proxies,
        threshold=settings.duplicate_threshold,
    )
    relevance = check_subject_relevance(
        title=suggested_fields.get("title", ""),
        chapter=suggested_fields.get("chapter", ""),
        content=combined_for_checks,
        selected_subject=valid_subject,
    )

    return JSONResponse(
        {
            "ok": True,
            "message": ocr_result["message"],
            "pages": pages,
            "existing_chapters": existing_chapters,
            "chapter_detected": chapter_detected,
            "metadata": suggested_fields,
            "ai_used": ai_meta.get("available", False) and bool(suggested_fields),
            "checks": {
                "duplicates": duplicates,
                "relevance": relevance,
                "has_warnings": bool(duplicates or not relevance["is_relevant"]),
            },
        }
    )


@router.get("/notebook-preview-file/{filename}")
def get_preview_file(
    filename: str,
    inline: bool = Query(default=False),
    user: User = Depends(get_current_user),
):
    safe_name = Path(filename).name
    file_path = settings.upload_path / safe_name
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Preview file not found")
    if safe_name.lower().endswith((".html", ".htm")):
        return HTMLResponse(content=file_path.read_text(encoding="utf-8", errors="replace"))
    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=file_path,
        filename=safe_name,
        headers={"Content-Disposition": f'{disposition}; filename="{safe_name}"'},
    )


@router.post("/api/notebooks/check")
def api_notebook_check(
    payload: NoteCheckRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    valid_subject = payload.subject if payload.subject in NOTEBOOK_SUBJECTS else NOTEBOOK_SUBJECTS[0]
    existing_proxies = _existing_notes_for_checks(db, user.class_id, valid_subject)
    duplicates = check_duplicates(
        new_title=payload.title,
        new_content=payload.content,
        existing_notes=existing_proxies,
        threshold=settings.duplicate_threshold,
    )
    relevance = check_subject_relevance(
        title=payload.title,
        chapter=payload.chapter,
        content=payload.content,
        selected_subject=valid_subject,
    )
    return JSONResponse(
        {
            "duplicates": duplicates,
            "relevance": relevance,
            "has_warnings": bool(duplicates or not relevance["is_relevant"]),
        }
    )


@router.post("/notebooks/{subject}/add")
async def create_notebook_note(
    subject: str,
    request: Request,
    target_subject: str = Form(""),
    note_date: str = Form(...),
    chapter: str = Form(""),
    chapter_select: str = Form(""),
    chapter_new: str = Form(""),
    artifact_type: str = Form("Class Notes"),
    title: str = Form(""),
    content: str = Form(""),
    source_filename: str = Form(""),
    saved_pages_json: str = Form("[]"),
    confirm_override: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    chosen_subject = target_subject.strip() if target_subject.strip() in NOTEBOOK_SUBJECTS else _validate_subject(subject)
    existing_chapters = _get_subject_chapters(db, user.class_id, chosen_subject)
    if chapter_select.strip() and chapter_select.strip() != "__new__":
        clean_chapter = chapter_select.strip()
    elif chapter_new.strip():
        clean_chapter = chapter_new.strip()
    else:
        clean_chapter = chapter.strip()

    raw_content = content.strip()
    clean_content = sanitize_ocr_html(raw_content) if is_html_content(raw_content) else raw_content
    clean_source = source_filename.strip()

    try:
        parsed_date = date.fromisoformat(note_date)
    except ValueError:
        parsed_date = date.today()

    valid_artifact = artifact_type if artifact_type in ARTIFACT_TYPES else "Class Notes"
    clean_title = title.strip()
    if not clean_title:
        if clean_chapter:
            clean_title = f"{clean_chapter} — {valid_artifact}"
        else:
            clean_title = f"{chosen_subject} {valid_artifact} ({parsed_date.strftime('%d %b')})"

    try:
        saved_pages = json.loads(saved_pages_json or "[]")
        if not isinstance(saved_pages, list):
            saved_pages = []
    except (ValueError, TypeError):
        saved_pages = []

    if not clean_content and not saved_pages:
        return templates.TemplateResponse(
            request,
            "notebook_add.html",
            {
                "user": user,
                "active_tab": "notebooks",
                "subject": chosen_subject,
                "subject_slug": quote(chosen_subject, safe=""),
                "subjects": NOTEBOOK_SUBJECTS,
                "existing_chapters": existing_chapters,
                "artifact_types": ARTIFACT_TYPES,
                "today_iso": date.today().isoformat(),
                "mode": "camera",
                "show_review_form": True,
                "sarvam_available": is_sarvam_available(),
                "ai_available": is_ai_available(),
                "error": "Please capture at least one page or upload a document.",
                "warnings": None,
                "form_data": {
                    "subject": chosen_subject,
                    "note_date": parsed_date.isoformat(),
                    "chapter": clean_chapter,
                    "artifact_type": valid_artifact,
                    "title": clean_title,
                    "content": clean_content,
                    "source_filename": clean_source,
                    "saved_pages_json": saved_pages_json,
                },
            },
            status_code=400,
        )

    check_body = clean_content + "\n" + _read_pages_text_for_checks(saved_pages)
    existing_proxies = _existing_notes_for_checks(db, user.class_id, chosen_subject)
    duplicates = check_duplicates(
        new_title=clean_title,
        new_content=check_body,
        existing_notes=existing_proxies,
        threshold=settings.duplicate_threshold,
    )
    relevance = check_subject_relevance(
        title=clean_title,
        chapter=clean_chapter,
        content=check_body,
        selected_subject=chosen_subject,
    )

    if (duplicates or not relevance["is_relevant"]) and confirm_override != "yes":
        return templates.TemplateResponse(
            request,
            "notebook_add.html",
            {
                "user": user,
                "active_tab": "notebooks",
                "subject": chosen_subject,
                "subject_slug": quote(chosen_subject, safe=""),
                "subjects": NOTEBOOK_SUBJECTS,
                "existing_chapters": existing_chapters,
                "artifact_types": ARTIFACT_TYPES,
                "today_iso": date.today().isoformat(),
                "mode": "manual",
                "show_review_form": True,
                "sarvam_available": is_sarvam_available(),
                "ai_available": is_ai_available(),
                "error": "",
                "warnings": {"duplicates": duplicates, "relevance": relevance},
                "form_data": {
                    "subject": chosen_subject,
                    "note_date": parsed_date.isoformat(),
                    "chapter": clean_chapter,
                    "artifact_type": artifact_type,
                    "title": clean_title,
                    "content": clean_content,
                    "source_filename": clean_source,
                    "saved_pages_json": saved_pages_json,
                },
            },
            status_code=200,
        )

    # Compute starting page_number so newly added pages append cleanly after existing pages in this topic
    topic_label = (clean_chapter or clean_title or "Untitled").strip()
    existing_topic_notes = list(
        db.scalars(
            select(NotebookNote)
            .options(selectinload(NotebookNote.pages))
            .where(
                NotebookNote.class_id == user.class_id,
                NotebookNote.subject == chosen_subject,
            )
        )
    )
    max_existing_page = 0
    for etn in existing_topic_notes:
        if (etn.chapter or etn.title or "Untitled").strip() == topic_label:
            for ep in etn.pages:
                if ep.page_number > max_existing_page:
                    max_existing_page = ep.page_number

    note = NotebookNote(
        class_id=user.class_id,
        subject=chosen_subject,
        chapter=clean_chapter,
        artifact_type=valid_artifact,
        note_date=parsed_date,
        title=clean_title,
        content=clean_content,
        source_filename=clean_source,
        created_by_id=user.id,
    )
    db.add(note)
    db.flush()

    for idx, pg in enumerate(saved_pages, 1):
        if not isinstance(pg, dict):
            continue
        stored = Path(str(pg.get("stored_filename") or "")).name
        html_f = Path(str(pg.get("html_filename") or "")).name
        if stored or html_f:
            db.add(
                NotebookPage(
                    note_id=note.id,
                    page_number=max_existing_page + idx,
                    original_filename=str(pg.get("original_filename") or stored or f"page_{idx}"),
                    stored_filename=stored,
                    content_type=str(pg.get("content_type") or "application/octet-stream"),
                    file_size=int(pg.get("file_size") or 0),
                    html_filename=html_f,
                )
            )

    db.commit()

    return RedirectResponse(
        url=f"/notebooks/{quote(chosen_subject, safe='')}/view?topic={quote_plus(topic_label)}&notice=Saved+to+{quote_plus(topic_label)}.",
        status_code=303,
    )


@router.get("/notebook-pages/{page_id}/html")
def get_notebook_page_html(
    page_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Serve the page's HTML. For scanned images/PDFs, OCR HTML is admin-only."""
    pg = db.get(NotebookPage, page_id)
    if not pg or pg.note.class_id != user.class_id or not pg.html_filename:
        raise HTTPException(status_code=404, detail="Page HTML not found")

    if _native_kind(pg.original_filename) in ("image", "pdf") and user.role != "admin":
        raise HTTPException(status_code=403, detail="OCR output is available to admins only")

    file_path = settings.upload_path / Path(pg.html_filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="HTML file missing from storage")

    return HTMLResponse(content=file_path.read_text(encoding="utf-8", errors="replace"))


@router.get("/notebook-pages/{page_id}/original")
def get_notebook_page_original(
    page_id: int,
    inline: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Serve the exact original scan image / file corresponding to this HTML page."""
    pg = db.get(NotebookPage, page_id)
    if not pg or pg.note.class_id != user.class_id or not pg.stored_filename:
        raise HTTPException(status_code=404, detail="Original page file not found")

    file_path = settings.upload_path / Path(pg.stored_filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Original file missing from storage")

    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=file_path,
        media_type=pg.content_type or "application/octet-stream",
        filename=pg.original_filename,
        headers={
            "Content-Disposition": f'{disposition}; filename="{pg.original_filename}"',
            "Cache-Control": "no-store, no-cache, must-revalidate",
        },
    )


@router.post("/notebooks/{subject}/notes/{note_id}/pages/{page_id}/redo-ocr")
async def redo_notebook_page_ocr(
    subject: str,
    note_id: int,
    page_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    valid_subject = _validate_subject(subject)
    pg = db.get(NotebookPage, page_id)
    if not pg or pg.note_id != note_id or pg.note.class_id != user.class_id:
        raise HTTPException(status_code=404, detail="Page not found")

    res = await redo_ocr_for_page(pg)
    if not res["ok"]:
        return RedirectResponse(
            url=f"/notebooks/{quote(valid_subject, safe='')}?error={quote_plus(res['message'])}",
            status_code=303,
        )

    pg.html_filename = res["html_filename"]
    db.commit()
    topic_name = (pg.note.chapter or pg.note.title or "Untitled").strip()
    return RedirectResponse(
        url=f"/notebooks/{quote(valid_subject, safe='')}/view?topic={quote_plus(topic_name)}&notice={quote_plus(res['message'])}",
        status_code=303,
    )


@router.get("/notebook-attachments/{attachment_id}")
def get_notebook_attachment(
    attachment_id: int,
    inline: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    att = db.get(NotebookAttachment, attachment_id)
    if not att or att.note.class_id != user.class_id:
        raise HTTPException(status_code=404, detail="Attachment not found")

    file_path = settings.upload_path / Path(att.stored_filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Original file missing from storage")

    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=file_path,
        media_type=att.content_type or "application/octet-stream",
        filename=att.original_filename,
        headers={"Content-Disposition": f'{disposition}; filename="{att.original_filename}"'},
    )


@router.post("/notebooks/{subject}/notes/{note_id}/delete")
def delete_notebook_note(
    subject: str,
    note_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    valid_subject = _validate_subject(subject)
    note = db.scalar(
        select(NotebookNote)
        .options(selectinload(NotebookNote.pages), selectinload(NotebookNote.attachments))
        .where(NotebookNote.id == note_id, NotebookNote.class_id == user.class_id)
    )
    if note and (user.role == "admin" or note.created_by_id == user.id):
        for pg in note.pages:
            if pg.stored_filename:
                delete_stored_file(pg.stored_filename)
            if pg.html_filename:
                delete_stored_file(pg.html_filename)
        for att in note.attachments:
            delete_stored_file(att.stored_filename)
        db.delete(note)
        db.commit()
    return RedirectResponse(
        url=f"/notebooks/{quote(valid_subject, safe='')}?notice=Note+deleted.",
        status_code=303,
    )
