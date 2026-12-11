from datetime import date
from pathlib import Path
from typing import List
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.ai_service import categorize_with_ai, is_ai_available
from app.auth import get_current_user
from app.config import settings
from app.constants import ALLOWED_EXTENSIONS, POST_CATEGORIES, SUBJECTS
from app.database import get_db
from app.file_service import delete_stored_file, get_attachment_preview, save_upload_file
from app.models import Post, PostAttachment, User, UserChecklist
from app.templates_env import templates

router = APIRouter()


class AICategorizeRequest(BaseModel):
    raw_text: str


@router.get("/browse", response_class=HTMLResponse)
def browse_posts(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default=""),
    subject: str = Query(default=""),
    sort: str = Query(default="newest"),
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(Post)
        .options(selectinload(Post.attachments), selectinload(Post.created_by))
        .where(Post.class_id == user.class_id)
    )
    if category:
        stmt = stmt.where(Post.category == category)
    if subject:
        stmt = stmt.where(Post.subject == subject)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Post.title.ilike(like),
                Post.content.ilike(like),
                Post.subject.ilike(like),
                Post.category.ilike(like),
                Post.tags.ilike(like),
            )
        )

    if sort == "date":
        stmt = stmt.order_by(Post.relevant_date.asc().nullslast(), Post.created_at.desc())
    else:
        stmt = stmt.order_by(Post.created_at.desc())

    posts = list(db.scalars(stmt))

    done_ids = set(
        db.scalars(
            select(UserChecklist.post_id).where(
                UserChecklist.user_id == user.id,
                UserChecklist.is_done.is_(True),
            )
        )
    )

    return templates.TemplateResponse(
        request,
        "browse.html",
        {
            "user": user,
            "active_tab": "browse",
            "notice": notice,
            "posts": posts,
            "done_ids": done_ids,
            "q": q,
            "selected_category": category,
            "selected_subject": subject,
            "sort": sort,
            "categories": POST_CATEGORIES,
            "subjects": SUBJECTS,
        },
    )


@router.get("/post", response_class=HTMLResponse)
def post_form_page(
    request: Request,
    error: str = "",
    notice: str = "",
    user: User = Depends(get_current_user),
):
    return templates.TemplateResponse(
        request,
        "post_form.html",
        {
            "user": user,
            "active_tab": "post",
            "error": error,
            "notice": notice,
            "today_iso": date.today().isoformat(),
            "ai_available": is_ai_available(),
            "categories": POST_CATEGORIES,
            "subjects": SUBJECTS,
            "allowed_extensions": ", ".join(sorted(ALLOWED_EXTENSIONS)),
        },
    )


@router.post("/api/ai/categorize")
def api_ai_categorize(
    payload: AICategorizeRequest,
    user: User = Depends(get_current_user),
):
    return JSONResponse(categorize_with_ai(payload.raw_text))


@router.post("/post")
async def create_post(
    category: str = Form("Notes / Worksheet"),
    subject: str = Form("General"),
    title: str = Form(...),
    content: str = Form(""),
    relevant_date: str = Form(""),
    tags: str = Form(""),
    external_url: str = Form(""),
    files: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not title.strip():
        return RedirectResponse(url="/post?error=Title+is+required.", status_code=303)

    parsed_date = None
    if relevant_date.strip():
        try:
            parsed_date = date.fromisoformat(relevant_date.strip())
        except ValueError:
            return RedirectResponse(url="/post?error=Invalid+date+format.", status_code=303)

    saved_files = []
    try:
        for upload in files:
            if upload and upload.filename:
                saved_files.append(await save_upload_file(upload))
    except HTTPException as exc:
        return RedirectResponse(url=f"/post?error={quote_plus(str(exc.detail))}", status_code=303)

    post = Post(
        class_id=user.class_id,
        category=category if category in POST_CATEGORIES else "Notes / Worksheet",
        subject=subject.strip() or "General",
        title=title.strip(),
        content=content.strip(),
        relevant_date=parsed_date,
        tags=tags.strip(),
        external_url=external_url.strip(),
        created_by_id=user.id,
    )
    db.add(post)
    db.flush()

    for meta in saved_files:
        db.add(
            PostAttachment(
                post_id=post.id,
                original_filename=meta["original_filename"],
                stored_filename=meta["stored_filename"],
                content_type=meta["content_type"],
                file_size=meta["file_size"],
            )
        )

    db.commit()
    return RedirectResponse(url=f"/posts/{post.id}?notice=Posted!", status_code=303)


@router.get("/posts/{post_id}", response_class=HTMLResponse)
def post_detail(
    post_id: int,
    request: Request,
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    post = db.scalar(
        select(Post)
        .options(selectinload(Post.attachments), selectinload(Post.created_by))
        .where(Post.id == post_id, Post.class_id == user.class_id)
    )
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    previews = {att.id: get_attachment_preview(att.stored_filename) for att in post.attachments}
    is_done = bool(
        db.scalar(
            select(UserChecklist.is_done).where(
                UserChecklist.user_id == user.id,
                UserChecklist.post_id == post.id,
            )
        )
    )

    return templates.TemplateResponse(
        request,
        "post_detail.html",
        {
            "user": user,
            "active_tab": "browse",
            "notice": notice,
            "post": post,
            "previews": previews,
            "is_done": is_done,
        },
    )


@router.get("/attachments/{attachment_id}")
def download_attachment(
    attachment_id: int,
    inline: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    att = db.get(PostAttachment, attachment_id)
    if not att or att.post.class_id != user.class_id:
        raise HTTPException(status_code=404, detail="Attachment not found")

    file_path = settings.upload_path / Path(att.stored_filename).name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File missing from storage")

    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=file_path,
        media_type=att.content_type or "application/octet-stream",
        filename=att.original_filename,
        headers={"Content-Disposition": f'{disposition}; filename="{att.original_filename}"'},
    )


@router.post("/posts/{post_id}/toggle-done")
def toggle_post_done(
    post_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    post = db.get(Post, post_id)
    if not post or post.class_id != user.class_id:
        return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)

    existing = db.scalar(
        select(UserChecklist).where(
            UserChecklist.user_id == user.id,
            UserChecklist.post_id == post_id,
        )
    )
    if existing:
        existing.is_done = not existing.is_done
        is_done = existing.is_done
    else:
        db.add(UserChecklist(user_id=user.id, post_id=post_id, is_done=True))
        is_done = True
    db.commit()
    return JSONResponse({"ok": True, "is_done": is_done})


@router.post("/posts/{post_id}/delete")
def delete_post(
    post_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    post = db.scalar(
        select(Post)
        .options(selectinload(Post.attachments))
        .where(Post.id == post_id, Post.class_id == user.class_id)
    )
    if post and (user.role == "admin" or post.created_by_id == user.id):
        for att in post.attachments:
            delete_stored_file(att.stored_filename)
        db.delete(post)
        db.commit()
    return RedirectResponse(url="/browse?notice=Post+deleted.", status_code=303)
