from pathlib import Path
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.config import settings
from app.constants import RESOURCE_TYPES, SUBJECTS, TRACK_OPTIONS
from app.database import get_db
from app.file_service import delete_stored_file, get_attachment_preview
from app.models import User, VaultAttachment, VaultResource
from app.templates_env import templates

router = APIRouter()


@router.get("/vault", response_class=HTMLResponse)
def vault_list(
    request: Request,
    q: str = Query(default=""),
    subject: str = Query(default=""),
    resource_type: str = Query(default=""),
    track: str = Query(default=""),
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(VaultResource)
        .options(selectinload(VaultResource.attachments))
        .where(VaultResource.class_id == user.class_id)
    )
    if subject:
        stmt = stmt.where(VaultResource.subject == subject)
    if resource_type:
        stmt = stmt.where(VaultResource.resource_type == resource_type)
    if track:
        stmt = stmt.where(VaultResource.track == track)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                VaultResource.title.ilike(like),
                VaultResource.chapter.ilike(like),
                VaultResource.description.ilike(like),
                VaultResource.subject.ilike(like),
            )
        )

    stmt = stmt.order_by(VaultResource.resource_date.desc(), VaultResource.created_at.desc())
    resources_all = list(db.scalars(stmt))
    if not track:
        resources = [r for r in resources_all if user.matches_track(r.track)]
    else:
        resources = resources_all

    return templates.TemplateResponse(
        request,
        "vault.html",
        {
            "user": user,
            "active_tab": "vault",
            "notice": notice,
            "resources": resources,
            "q": q,
            "selected_subject": subject,
            "selected_type": resource_type,
            "selected_track": track,
            "subjects": SUBJECTS,
            "resource_types": RESOURCE_TYPES,
            "track_options": TRACK_OPTIONS,
        },
    )


@router.get("/vault/{resource_id}", response_class=HTMLResponse)
def vault_detail(
    resource_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    resource = db.scalar(
        select(VaultResource)
        .options(selectinload(VaultResource.attachments))
        .where(
            VaultResource.id == resource_id,
            VaultResource.class_id == user.class_id,
        )
    )
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")

    previews = {}
    for att in resource.attachments:
        previews[att.id] = get_attachment_preview(att.stored_filename)

    return templates.TemplateResponse(
        request,
        "vault_detail.html",
        {
            "user": user,
            "active_tab": "vault",
            "resource": resource,
            "previews": previews,
        },
    )


@router.get("/attachments/{attachment_id}")
def download_attachment(
    attachment_id: int,
    inline: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    att = db.get(VaultAttachment, attachment_id)
    if not att or att.resource.class_id != user.class_id:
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


@router.post("/vault/{resource_id}/delete")
def delete_vault_resource(
    resource_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    resource = db.scalar(
        select(VaultResource)
        .options(selectinload(VaultResource.attachments))
        .where(
            VaultResource.id == resource_id,
            VaultResource.class_id == user.class_id,
        )
    )
    if resource and (user.role == "admin" or resource.created_by_id == user.id):
        for att in resource.attachments:
            delete_stored_file(att.stored_filename)
        db.delete(resource)
        db.commit()
    return RedirectResponse(url="/vault?notice=Resource+deleted.", status_code=303)
