from datetime import date, timedelta
from typing import List

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai_service import is_ai_available, parse_message_with_ai
from app.auth import get_current_user
from app.constants import (
    ALLOWED_EXTENSIONS,
    REMINDER_CATEGORIES,
    RESOURCE_TYPES,
    SUBJECTS,
    SUBMISSION_FORMATS,
    TRACK_OPTIONS,
)
from app.database import get_db
from app.file_service import save_upload_file
from app.models import (
    DailyLogEntry,
    HomeworkItem,
    ReminderItem,
    TestItem,
    User,
    VaultAttachment,
    VaultResource,
)
from app.templates_env import templates

router = APIRouter()


class AIParseRequest(BaseModel):
    raw_text: str
    entry_type: str = "homework"


@router.get("/add", response_class=HTMLResponse)
def add_page(
    request: Request,
    tab: str = Query(default="homework"),
    error: str = "",
    notice: str = "",
    user: User = Depends(get_current_user),
):
    valid_tabs = {"homework", "reminder", "daily", "vault", "test"}
    active_form = tab if tab in valid_tabs else "homework"
    today = date.today()
    tomorrow = today + timedelta(days=1)

    return templates.TemplateResponse(
        request,
        "add.html",
        {
            "user": user,
            "active_tab": "add",
            "active_form": active_form,
            "error": error,
            "notice": notice,
            "today_iso": today.isoformat(),
            "tomorrow_iso": tomorrow.isoformat(),
            "ai_available": is_ai_available(),
            "subjects": SUBJECTS,
            "track_options": TRACK_OPTIONS,
            "submission_formats": SUBMISSION_FORMATS,
            "reminder_categories": REMINDER_CATEGORIES,
            "resource_types": RESOURCE_TYPES,
            "allowed_extensions": ", ".join(sorted(ALLOWED_EXTENSIONS)),
        },
    )


@router.post("/api/ai/parse")
def api_ai_parse(
    payload: AIParseRequest,
    user: User = Depends(get_current_user),
):
    result = parse_message_with_ai(payload.raw_text, payload.entry_type)
    return JSONResponse(result)


@router.post("/add/homework")
def create_homework(
    subject: str = Form(...),
    title: str = Form(...),
    instructions: str = Form(""),
    submission_format: str = Form("Classwork Notebook"),
    due_date: str = Form(...),
    track: str = Form("All"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_due = date.fromisoformat(due_date)
    except ValueError:
        return RedirectResponse(url="/add?tab=homework&error=Invalid+due+date.", status_code=303)

    if not title.strip():
        return RedirectResponse(url="/add?tab=homework&error=Title+is+required.", status_code=303)

    item = HomeworkItem(
        class_id=user.class_id,
        subject=subject.strip() or "General / Activity",
        title=title.strip(),
        instructions=instructions.strip(),
        submission_format=submission_format.strip() or "Classwork Notebook",
        due_date=parsed_due,
        track=track.strip() or "All",
        created_by_id=user.id,
    )
    db.add(item)
    db.commit()
    return RedirectResponse(url=f"/?prep_date={parsed_due.isoformat()}&notice=Homework+added.", status_code=303)


@router.post("/add/reminder")
def create_reminder(
    category: str = Form("Bring Book"),
    title: str = Form(...),
    details: str = Form(""),
    target_date: str = Form(...),
    track: str = Form("All"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_date = date.fromisoformat(target_date)
    except ValueError:
        return RedirectResponse(url="/add?tab=reminder&error=Invalid+target+date.", status_code=303)

    if not title.strip():
        return RedirectResponse(url="/add?tab=reminder&error=Title+is+required.", status_code=303)

    item = ReminderItem(
        class_id=user.class_id,
        target_date=parsed_date,
        category=category.strip() or "Bring Book",
        title=title.strip(),
        details=details.strip(),
        track=track.strip() or "All",
        created_by_id=user.id,
    )
    db.add(item)
    db.commit()
    return RedirectResponse(url=f"/?prep_date={parsed_date.isoformat()}&notice=Reminder+added.", status_code=303)


@router.post("/add/daily")
def create_daily_log(
    log_date: str = Form(...),
    subject: str = Form(...),
    summary: str = Form(...),
    track: str = Form("All"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_date = date.fromisoformat(log_date)
    except ValueError:
        return RedirectResponse(url="/add?tab=daily&error=Invalid+date.", status_code=303)

    if not summary.strip():
        return RedirectResponse(url="/add?tab=daily&error=Summary+is+required.", status_code=303)

    entry = DailyLogEntry(
        class_id=user.class_id,
        log_date=parsed_date,
        subject=subject.strip() or "General / Activity",
        summary=summary.strip(),
        track=track.strip() or "All",
        created_by_id=user.id,
    )
    db.add(entry)
    db.commit()
    return RedirectResponse(url=f"/daily?log_date={parsed_date.isoformat()}&notice=Daily+log+added.", status_code=303)


@router.post("/add/test")
def create_test(
    subject: str = Form(...),
    title: str = Form(...),
    portions: str = Form(""),
    test_date: str = Form(...),
    track: str = Form("All"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_date = date.fromisoformat(test_date)
    except ValueError:
        return RedirectResponse(url="/add?tab=test&error=Invalid+test+date.", status_code=303)

    if not title.strip():
        return RedirectResponse(url="/add?tab=test&error=Title+is+required.", status_code=303)

    item = TestItem(
        class_id=user.class_id,
        subject=subject.strip() or "General / Activity",
        test_date=parsed_date,
        title=title.strip(),
        portions=portions.strip(),
        track=track.strip() or "All",
        created_by_id=user.id,
    )
    db.add(item)
    db.commit()
    return RedirectResponse(url="/?notice=Test+scheduled.", status_code=303)


@router.post("/add/vault")
async def create_vault_resource(
    subject: str = Form(...),
    chapter: str = Form(""),
    resource_type: str = Form("Class Notes"),
    title: str = Form(...),
    description: str = Form(""),
    external_url: str = Form(""),
    track: str = Form("All"),
    resource_date: str = Form(...),
    files: List[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_date = date.fromisoformat(resource_date)
    except ValueError:
        return RedirectResponse(url="/add?tab=vault&error=Invalid+date.", status_code=303)

    if not title.strip():
        return RedirectResponse(url="/add?tab=vault&error=Title+is+required.", status_code=303)

    saved_files = []
    try:
        for upload in files:
            if upload and upload.filename:
                saved_files.append(await save_upload_file(upload))
    except HTTPException as exc:
        from urllib.parse import quote_plus
        return RedirectResponse(url=f"/add?tab=vault&error={quote_plus(str(exc.detail))}", status_code=303)

    resource = VaultResource(
        class_id=user.class_id,
        subject=subject.strip() or "General / Activity",
        chapter=chapter.strip(),
        resource_type=resource_type.strip() or "Class Notes",
        title=title.strip(),
        description=description.strip(),
        external_url=external_url.strip(),
        track=track.strip() or "All",
        resource_date=parsed_date,
        created_by_id=user.id,
    )
    db.add(resource)
    db.flush()

    for meta in saved_files:
        db.add(
            VaultAttachment(
                resource_id=resource.id,
                original_filename=meta["original_filename"],
                stored_filename=meta["stored_filename"],
                content_type=meta["content_type"],
                file_size=meta["file_size"],
            )
        )

    db.commit()
    return RedirectResponse(url=f"/vault/{resource.id}", status_code=303)
