from datetime import date, timedelta
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import DailyLogEntry, HomeworkItem, User, VaultResource
from app.templates_env import templates

router = APIRouter()


@router.get("/daily", response_class=HTMLResponse)
def daily_log_page(
    request: Request,
    log_date: str | None = Query(default=None),
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target_date = date.today()
    if log_date:
        try:
            target_date = date.fromisoformat(log_date)
        except ValueError:
            pass

    prev_date = (target_date - timedelta(days=1)).isoformat()
    next_date = (target_date + timedelta(days=1)).isoformat()

    logs_all = list(
        db.scalars(
            select(DailyLogEntry)
            .where(
                DailyLogEntry.class_id == user.class_id,
                DailyLogEntry.log_date == target_date,
            )
            .order_by(DailyLogEntry.subject.asc(), DailyLogEntry.created_at.desc())
        )
    )
    logs = [entry for entry in logs_all if user.matches_track(entry.track)]

    notes_all = list(
        db.scalars(
            select(VaultResource)
            .where(
                VaultResource.class_id == user.class_id,
                VaultResource.resource_date == target_date,
            )
            .order_by(VaultResource.created_at.desc())
        )
    )
    notes = [n for n in notes_all if user.matches_track(n.track)]

    # Homework created on that date
    hw_all = list(
        db.scalars(
            select(HomeworkItem)
            .where(HomeworkItem.class_id == user.class_id)
            .order_by(HomeworkItem.created_at.desc())
        )
    )
    hw_assigned_today = [
        h
        for h in hw_all
        if h.created_at.date() == target_date and user.matches_track(h.track)
    ]

    return templates.TemplateResponse(
        request,
        "daily.html",
        {
            "user": user,
            "active_tab": "daily",
            "notice": notice,
            "target_date": target_date,
            "prev_date": prev_date,
            "next_date": next_date,
            "today_date": date.today().isoformat(),
            "logs": logs,
            "notes": notes,
            "hw_assigned_today": hw_assigned_today,
        },
    )


@router.post("/daily/{entry_id}/delete")
def delete_daily_log(
    entry_id: int,
    next_url: str = Form("/daily"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    entry = db.get(DailyLogEntry, entry_id)
    if entry and entry.class_id == user.class_id:
        if user.role == "admin" or entry.created_by_id == user.id:
            db.delete(entry)
            db.commit()
    safe_next = next_url if next_url.startswith("/") else "/daily"
    return RedirectResponse(url=safe_next, status_code=303)
