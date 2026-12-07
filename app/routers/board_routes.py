from datetime import date, datetime, timezone
import secrets

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.constants import (
    DAY_OVERRIDE_STATUSES,
    DAY_TYPES,
    NOTEBOOK_STATUSES,
    SCHOOL_INFO_CATEGORIES,
    SUBJECTS,
)
from app.database import get_db
from app.models import (
    DayOverride,
    LostFoundItem,
    NotebookStatus,
    SchoolInfoItem,
    TimetableEntry,
    User,
)
from app.templates_env import templates

router = APIRouter()


@router.get("/board", response_class=HTMLResponse)
def board_page(
    request: Request,
    section: str = Query(default="notebooks"),
    notice: str = "",
    error: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    notebooks = list(
        db.scalars(
            select(NotebookStatus)
            .where(NotebookStatus.class_id == user.class_id)
            .order_by(NotebookStatus.subject.asc(), NotebookStatus.notebook_name.asc())
        )
    )
    lost_found = list(
        db.scalars(
            select(LostFoundItem)
            .where(LostFoundItem.class_id == user.class_id)
            .order_by(LostFoundItem.status.asc(), LostFoundItem.created_at.desc())
        )
    )
    school_info = list(
        db.scalars(
            select(SchoolInfoItem)
            .where(SchoolInfoItem.class_id == user.class_id)
            .order_by(SchoolInfoItem.pinned.desc(), SchoolInfoItem.category.asc(), SchoolInfoItem.created_at.desc())
        )
    )
    timetable_entries = list(
        db.scalars(
            select(TimetableEntry)
            .where(TimetableEntry.class_id == user.class_id)
            .order_by(TimetableEntry.day_type.asc(), TimetableEntry.period_number.asc())
        )
    )
    day_overrides = list(
        db.scalars(
            select(DayOverride)
            .where(
                DayOverride.class_id == user.class_id,
                DayOverride.target_date >= date.today(),
            )
            .order_by(DayOverride.target_date.asc())
        )
    )

    return templates.TemplateResponse(
        request,
        "board.html",
        {
            "user": user,
            "active_tab": "board",
            "section": section,
            "notice": notice,
            "error": error,
            "notebooks": notebooks,
            "lost_found": lost_found,
            "school_info": school_info,
            "timetable_entries": timetable_entries,
            "day_overrides": day_overrides,
            "subjects": SUBJECTS,
            "notebook_statuses": NOTEBOOK_STATUSES,
            "info_categories": SCHOOL_INFO_CATEGORIES,
            "day_types": DAY_TYPES,
            "override_statuses": DAY_OVERRIDE_STATUSES,
            "today_iso": date.today().isoformat(),
        },
    )


# --- Notebook Status ---
@router.post("/board/notebooks")
def upsert_notebook_status(
    subject: str = Form(...),
    notebook_name: str = Form(...),
    status: str = Form("With Students"),
    note: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not notebook_name.strip():
        return RedirectResponse(url="/board?section=notebooks&error=Notebook+name+is+required.", status_code=303)

    db.add(
        NotebookStatus(
            class_id=user.class_id,
            subject=subject.strip() or "General / Activity",
            notebook_name=notebook_name.strip(),
            status=status if status in NOTEBOOK_STATUSES else "With Students",
            note=note.strip(),
            updated_by_id=user.id,
        )
    )
    db.commit()
    return RedirectResponse(url="/board?section=notebooks&notice=Notebook+status+added.", status_code=303)


@router.post("/board/notebooks/{nb_id}/status")
def update_notebook_status(
    nb_id: int,
    status: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    nb = db.get(NotebookStatus, nb_id)
    if nb and nb.class_id == user.class_id and status in NOTEBOOK_STATUSES:
        nb.status = status
        nb.updated_by_id = user.id
        nb.updated_at = datetime.now(timezone.utc)
        db.commit()
    return RedirectResponse(url="/board?section=notebooks", status_code=303)


@router.post("/board/notebooks/{nb_id}/delete")
def delete_notebook_status(
    nb_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    nb = db.get(NotebookStatus, nb_id)
    if nb and nb.class_id == user.class_id and (user.role == "admin" or nb.updated_by_id == user.id):
        db.delete(nb)
        db.commit()
    return RedirectResponse(url="/board?section=notebooks", status_code=303)


# --- Lost & Found ---
@router.post("/board/lostfound")
def create_lost_found(
    item_type: str = Form("Lost"),
    title: str = Form(...),
    description: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not title.strip():
        return RedirectResponse(url="/board?section=lostfound&error=Title+is+required.", status_code=303)

    db.add(
        LostFoundItem(
            class_id=user.class_id,
            item_type=item_type if item_type in ("Lost", "Found") else "Lost",
            title=title.strip(),
            description=description.strip(),
            status="Open",
            created_by_id=user.id,
        )
    )
    db.commit()
    return RedirectResponse(url="/board?section=lostfound&notice=Posted+to+Lost+%26+Found.", status_code=303)


@router.post("/board/lostfound/{item_id}/toggle")
def toggle_lost_found(
    item_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = db.get(LostFoundItem, item_id)
    if item and item.class_id == user.class_id:
        item.status = "Resolved" if item.status == "Open" else "Open"
        db.commit()
    return RedirectResponse(url="/board?section=lostfound", status_code=303)


# --- School Info / FAQs ---
@router.post("/board/info")
def create_school_info(
    category: str = Form("Procedures"),
    title: str = Form(...),
    content: str = Form(""),
    url: str = Form(""),
    pinned: bool = Form(False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not title.strip():
        return RedirectResponse(url="/board?section=info&error=Title+is+required.", status_code=303)

    db.add(
        SchoolInfoItem(
            class_id=user.class_id,
            category=category if category in SCHOOL_INFO_CATEGORIES else "Procedures",
            title=title.strip(),
            content=content.strip(),
            url=url.strip(),
            pinned=bool(pinned and user.role == "admin"),
            created_by_id=user.id,
        )
    )
    db.commit()
    return RedirectResponse(url="/board?section=info&notice=Info+card+saved.", status_code=303)


@router.post("/board/info/{info_id}/delete")
def delete_school_info(
    info_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = db.get(SchoolInfoItem, info_id)
    if item and item.class_id == user.class_id and (user.role == "admin" or item.created_by_id == user.id):
        db.delete(item)
        db.commit()
    return RedirectResponse(url="/board?section=info", status_code=303)


# --- Admin: Timetable, Overrides, Invite Code ---
@router.post("/board/admin/timetable")
def add_timetable_entry(
    day_type: str = Form(...),
    period_number: int = Form(...),
    subject: str = Form(...),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    db.add(
        TimetableEntry(
            class_id=user.class_id,
            day_type=day_type if day_type in DAY_TYPES else "Monday",
            period_number=max(1, min(12, period_number)),
            subject=subject.strip() or "General / Activity",
            notes=notes.strip(),
        )
    )
    db.commit()
    return RedirectResponse(url="/board?section=admin&notice=Timetable+period+added.", status_code=303)


@router.post("/board/admin/timetable/{entry_id}/delete")
def delete_timetable_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    entry = db.get(TimetableEntry, entry_id)
    if entry and entry.class_id == user.class_id:
        db.delete(entry)
        db.commit()
    return RedirectResponse(url="/board?section=admin", status_code=303)


@router.post("/board/admin/override")
def save_day_override(
    target_date: str = Form(...),
    status: str = Form("holiday"),
    note: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        parsed_date = date.fromisoformat(target_date)
    except ValueError:
        return RedirectResponse(url="/board?section=admin&error=Invalid+date.", status_code=303)

    existing = db.scalar(
        select(DayOverride).where(
            DayOverride.class_id == user.class_id,
            DayOverride.target_date == parsed_date,
        )
    )
    if existing:
        existing.status = status
        existing.note = note.strip()
    else:
        db.add(
            DayOverride(
                class_id=user.class_id,
                target_date=parsed_date,
                status=status,
                note=note.strip(),
            )
        )
    db.commit()
    return RedirectResponse(url="/board?section=admin&notice=Day+schedule+override+saved.", status_code=303)


@router.post("/board/admin/rotate-invite")
def rotate_invite_code(
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    user.classroom.invite_code = secrets.token_hex(3).upper()
    db.commit()
    return RedirectResponse(url="/board?section=admin&notice=Invite+code+rotated.", status_code=303)
