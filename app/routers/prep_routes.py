from datetime import date, timedelta
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.constants import LAB_BATCHES, SECOND_LANGUAGES, THIRD_LANGUAGES
from app.database import get_db
from app.models import (
    DayOverride,
    HomeworkItem,
    ReminderItem,
    TestItem,
    TimetableEntry,
    User,
    UserChecklist,
)
from app.templates_env import templates

router = APIRouter()


def _resolve_prep_date(target_str: str | None) -> date:
    if target_str:
        try:
            return date.fromisoformat(target_str)
        except ValueError:
            pass
    # Default to tomorrow so students prep the evening before
    return date.today() + timedelta(days=1)


def _day_type_for_date(target: date, override: DayOverride | None) -> tuple[str | None, str]:
    if override:
        if override.status == "holiday":
            return None, "Holiday / School Closed"
        if override.status == "saturday_1":
            return "Saturday 1", "1st Saturday Timetable"
        if override.status == "saturday_3":
            return "Saturday 3", "3rd Saturday Timetable"
        if override.status == "altered":
            return "Altered", "Altered Timetable"
        if override.status == "half_day":
            return target.strftime("%A"), "Half Day"

    weekday = target.weekday()  # 0=Mon .. 6=Sun
    if weekday == 6:
        return None, "Sunday (Weekend)"
    if weekday == 5:
        week_of_month = (target.day - 1) // 7 + 1
        if week_of_month == 1:
            return "Saturday 1", "1st Saturday"
        if week_of_month == 3:
            return "Saturday 3", "3rd Saturday"
        return None, "Saturday (Weekend)"
    return target.strftime("%A"), "Regular School Day"


def _build_whatsapp_digest(
    class_name: str,
    prep_date: date,
    day_label: str,
    override_note: str,
    reminders: list[ReminderItem],
    homeworks: list[HomeworkItem],
    tests: list[TestItem],
) -> str:
    lines = [f"*{class_name} — Prep for {prep_date.strftime('%a, %d %b %Y')}*", f"Schedule: {day_label}"]
    if override_note:
        lines.append(f"Note: {override_note}")

    if reminders:
        lines.append("\n*What to Bring / Reminders:*")
        for r in reminders:
            track_tag = f" [{r.track}]" if r.track != "All" else ""
            lines.append(f"- ({r.category}) {r.title}{track_tag}")
            if r.details:
                lines.append(f"  {r.details}")

    if homeworks:
        lines.append("\n*Homework & Activities Due:*")
        for hw in homeworks:
            track_tag = f" [{hw.track}]" if hw.track != "All" else ""
            lines.append(f"- {hw.subject}: {hw.title} ({hw.submission_format}){track_tag}")
            if hw.instructions:
                lines.append(f"  {hw.instructions}")

    if tests:
        lines.append("\n*Upcoming Tests (Next 7 Days):*")
        for t in tests:
            track_tag = f" [{t.track}]" if t.track != "All" else ""
            lines.append(f"- {t.test_date.strftime('%d %b')}: {t.subject} — {t.title}{track_tag}")
            if t.portions:
                lines.append(f"  Portions: {t.portions}")

    if not reminders and not homeworks and not tests:
        lines.append("\nNo homework, reminders, or tests posted yet for this date.")

    return "\n".join(lines)


@router.get("/", response_class=HTMLResponse)
def prep_dashboard(
    request: Request,
    prep_date: str | None = Query(default=None),
    notice: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target_date = _resolve_prep_date(prep_date)
    prev_date = (target_date - timedelta(days=1)).isoformat()
    next_date = (target_date + timedelta(days=1)).isoformat()
    today_date = date.today().isoformat()
    tomorrow_date = (date.today() + timedelta(days=1)).isoformat()

    override = db.scalar(
        select(DayOverride).where(
            DayOverride.class_id == user.class_id,
            DayOverride.target_date == target_date,
        )
    )
    day_type, day_label = _day_type_for_date(target_date, override)

    timetable = []
    if day_type:
        timetable = list(
            db.scalars(
                select(TimetableEntry)
                .where(
                    TimetableEntry.class_id == user.class_id,
                    TimetableEntry.day_type == day_type,
                )
                .order_by(TimetableEntry.period_number.asc())
            )
        )

    all_reminders = list(
        db.scalars(
            select(ReminderItem)
            .where(
                ReminderItem.class_id == user.class_id,
                ReminderItem.target_date == target_date,
            )
            .order_by(ReminderItem.created_at.desc())
        )
    )
    reminders = [r for r in all_reminders if user.matches_track(r.track)]

    all_hw = list(
        db.scalars(
            select(HomeworkItem)
            .where(
                HomeworkItem.class_id == user.class_id,
                HomeworkItem.due_date == target_date,
            )
            .order_by(HomeworkItem.subject.asc(), HomeworkItem.created_at.desc())
        )
    )
    homeworks = [h for h in all_hw if user.matches_track(h.track)]

    upcoming_hw_all = list(
        db.scalars(
            select(HomeworkItem)
            .where(
                HomeworkItem.class_id == user.class_id,
                HomeworkItem.due_date > target_date,
                HomeworkItem.due_date <= target_date + timedelta(days=7),
            )
            .order_by(HomeworkItem.due_date.asc())
        )
    )
    upcoming_hw = [h for h in upcoming_hw_all if user.matches_track(h.track)]

    all_tests = list(
        db.scalars(
            select(TestItem)
            .where(
                TestItem.class_id == user.class_id,
                TestItem.test_date >= date.today(),
                TestItem.test_date <= target_date + timedelta(days=7),
            )
            .order_by(TestItem.test_date.asc())
        )
    )
    tests = [t for t in all_tests if user.matches_track(t.track)]

    checks = list(
        db.scalars(
            select(UserChecklist).where(
                UserChecklist.user_id == user.id,
                UserChecklist.is_done.is_(True),
            )
        )
    )
    done_hw_ids = {c.item_id for c in checks if c.item_type == "homework"}
    done_reminder_ids = {c.item_id for c in checks if c.item_type == "reminder"}

    digest_text = _build_whatsapp_digest(
        class_name=user.classroom.name,
        prep_date=target_date,
        day_label=day_label,
        override_note=override.note if override else "",
        reminders=reminders,
        homeworks=homeworks,
        tests=tests,
    )

    return templates.TemplateResponse(
        request,
        "prep.html",
        {
            "user": user,
            "active_tab": "prep",
            "notice": notice,
            "target_date": target_date,
            "prev_date": prev_date,
            "next_date": next_date,
            "today_date": today_date,
            "tomorrow_date": tomorrow_date,
            "override": override,
            "day_label": day_label,
            "timetable": timetable,
            "reminders": reminders,
            "homeworks": homeworks,
            "upcoming_hw": upcoming_hw,
            "tests": tests,
            "done_hw_ids": done_hw_ids,
            "done_reminder_ids": done_reminder_ids,
            "digest_text": digest_text,
            "second_languages": SECOND_LANGUAGES,
            "third_languages": THIRD_LANGUAGES,
            "lab_batches": LAB_BATCHES,
        },
    )


@router.post("/checklist/toggle")
def toggle_checklist(
    item_type: str = Form(...),
    item_id: int = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if item_type not in ("homework", "reminder"):
        return JSONResponse({"ok": False, "error": "Invalid item type"}, status_code=400)

    existing = db.scalar(
        select(UserChecklist).where(
            UserChecklist.user_id == user.id,
            UserChecklist.item_type == item_type,
            UserChecklist.item_id == item_id,
        )
    )
    if existing:
        existing.is_done = not existing.is_done
        is_done = existing.is_done
    else:
        db.add(UserChecklist(user_id=user.id, item_type=item_type, item_id=item_id, is_done=True))
        is_done = True
    db.commit()
    return JSONResponse({"ok": True, "is_done": is_done})


@router.post("/items/{item_type}/{item_id}/delete")
def delete_item(
    item_type: str,
    item_id: int,
    next_url: str = Form("/"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    model_map = {
        "homework": HomeworkItem,
        "reminder": ReminderItem,
        "test": TestItem,
    }
    model = model_map.get(item_type)
    if not model:
        return RedirectResponse(url="/", status_code=303)

    item = db.get(model, item_id)
    if item and item.class_id == user.class_id:
        if user.role == "admin" or item.created_by_id == user.id:
            db.delete(item)
            db.commit()

    safe_next = next_url if next_url.startswith("/") else "/"
    return RedirectResponse(url=safe_next, status_code=303)
