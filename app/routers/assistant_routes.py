"""Timetable (5 days x 9 periods) and Read-Only Class Assistant routes."""

from datetime import date
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.chat_service import answer_student_question
from app.constants import NOTEBOOK_SUBJECTS
from app.database import get_db
from app.models import TimetableSlot, User
from app.templates_env import templates

router = APIRouter()

TIMETABLE_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
TIMETABLE_PERIODS = list(range(1, 10))  # 9 periods


class ChatQueryRequest(BaseModel):
    message: str


def _load_timetable_grid(db: Session, class_id: int) -> dict[str, dict[int, str]]:
    rows = list(
        db.scalars(
            select(TimetableSlot).where(TimetableSlot.class_id == class_id)
        )
    )
    grid: dict[str, dict[int, str]] = {d: {p: "" for p in TIMETABLE_PERIODS} for d in TIMETABLE_DAYS}
    for r in rows:
        if r.day_of_week in grid and r.period_number in grid[r.day_of_week]:
            grid[r.day_of_week][r.period_number] = r.subject
    return grid


@router.get("/api/timetable")
def api_get_timetable(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Read-only JSON timetable for launching the timetable modal from anywhere."""
    grid = _load_timetable_grid(db, user.class_id)
    today_name = date.today().strftime("%A")
    return JSONResponse(
        {
            "days": TIMETABLE_DAYS,
            "periods": TIMETABLE_PERIODS,
            "today": today_name if today_name in TIMETABLE_DAYS else "",
            "is_admin": user.role == "admin",
            "grid": {d: {str(p): grid[d][p] for p in TIMETABLE_PERIODS} for d in TIMETABLE_DAYS},
        }
    )


@router.get("/timetable/edit", response_class=HTMLResponse)
def edit_timetable_page(
    request: Request,
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Admin-only 5-day x 9-period timetable designer."""
    grid = _load_timetable_grid(db, user.class_id)
    return templates.TemplateResponse(
        request,
        "timetable_edit.html",
        {
            "user": user,
            "active_tab": "timetable",
            "days": TIMETABLE_DAYS,
            "periods": TIMETABLE_PERIODS,
            "grid": grid,
            "subjects": NOTEBOOK_SUBJECTS,
            "notice": notice,
        },
    )


@router.post("/timetable/edit")
async def save_timetable(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Persist all 5x9 timetable slots."""
    form = await request.form()

    existing_rows = list(
        db.scalars(select(TimetableSlot).where(TimetableSlot.class_id == user.class_id))
    )
    by_key = {(r.day_of_week, r.period_number): r for r in existing_rows}

    for day in TIMETABLE_DAYS:
        for period in TIMETABLE_PERIODS:
            val = str(form.get(f"slot_{day}_{period}", "") or "").strip()
            existing = by_key.get((day, period))
            if existing:
                existing.subject = val
            elif val:
                db.add(
                    TimetableSlot(
                        class_id=user.class_id,
                        day_of_week=day,
                        period_number=period,
                        subject=val,
                    )
                )

    db.commit()
    return RedirectResponse(url="/timetable/edit?notice=Timetable+saved!", status_code=303)


@router.post("/api/chat")
def api_chat_query(
    payload: ChatQueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Read-only Class Assistant equipped with DB query tools."""
    result = answer_student_question(db=db, user=user, question=payload.message)
    return JSONResponse(result)
