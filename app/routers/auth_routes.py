import secrets
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    create_session_token,
    get_current_user,
    get_optional_user,
    hash_password,
    verify_password,
)
from app.constants import LAB_BATCHES, SECOND_LANGUAGES, THIRD_LANGUAGES
from app.database import get_db
from app.models import ClassRoom, User
from app.templates_env import templates

router = APIRouter()


@router.get("/auth", response_class=HTMLResponse)
def auth_page(
    request: Request,
    error: str = "",
    notice: str = "",
    tab: str = "login",
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    if current_user:
        return RedirectResponse(url="/", status_code=303)

    user_count = db.scalar(select(func.count(User.id))) or 0
    is_first_setup = user_count == 0
    return templates.TemplateResponse(
        request,
        "auth.html",
        {
            "is_first_setup": is_first_setup,
            "error": error,
            "notice": notice,
            "tab": tab,
            "second_languages": SECOND_LANGUAGES,
            "third_languages": THIRD_LANGUAGES,
            "lab_batches": LAB_BATCHES,
        },
    )


@router.post("/auth/setup")
def first_time_setup(
    class_name: str = Form(...),
    invite_code: str = Form(""),
    display_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user_count = db.scalar(select(func.count(User.id))) or 0
    if user_count > 0:
        return RedirectResponse(url="/auth?error=Class+already+initialized.+Please+log+in.", status_code=303)

    clean_class = class_name.strip()
    clean_user = username.strip().lower()
    clean_display = display_name.strip()
    if not clean_class or not clean_user or not clean_display or len(password) < 4:
        return RedirectResponse(
            url="/auth?error=Please+fill+all+fields+(password+at+least+4+characters).",
            status_code=303,
        )

    code = invite_code.strip().upper() or secrets.token_hex(3).upper()
    classroom = ClassRoom(name=clean_class, invite_code=code)
    db.add(classroom)
    db.flush()

    admin_user = User(
        class_id=classroom.id,
        username=clean_user,
        display_name=clean_display,
        password_hash=hash_password(password),
        role="admin",
        second_lang="All",
        third_lang="All",
        lab_batch="All",
    )
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)

    resp = RedirectResponse(url="/?notice=Class+created!+Share+your+invite+code+from+Class+Board.", status_code=303)
    resp.set_cookie(
        SESSION_COOKIE,
        create_session_token(admin_user.id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
    )
    return resp


@router.post("/auth/register")
def register_member(
    invite_code: str = Form(...),
    display_name: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
    second_lang: str = Form("All"),
    third_lang: str = Form("All"),
    lab_batch: str = Form("All"),
    db: Session = Depends(get_db),
):
    classroom = db.scalar(
        select(ClassRoom).where(ClassRoom.invite_code == invite_code.strip().upper())
    )
    if not classroom:
        return RedirectResponse(url="/auth?tab=register&error=Invalid+class+invite+code.", status_code=303)

    clean_user = username.strip().lower()
    if not clean_user or len(password) < 4:
        return RedirectResponse(
            url="/auth?tab=register&error=Username+required+and+password+must+be+at+least+4+characters.",
            status_code=303,
        )

    existing = db.scalar(select(User).where(User.username == clean_user))
    if existing:
        return RedirectResponse(url="/auth?tab=register&error=Username+is+already+taken.", status_code=303)

    user = User(
        class_id=classroom.id,
        username=clean_user,
        display_name=display_name.strip() or clean_user,
        password_hash=hash_password(password),
        role="member",
        second_lang=second_lang if second_lang in SECOND_LANGUAGES else "All",
        third_lang=third_lang if third_lang in THIRD_LANGUAGES else "All",
        lab_batch=lab_batch if lab_batch in LAB_BATCHES else "All",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    resp = RedirectResponse(url="/?notice=Welcome+to+ClassHub!", status_code=303)
    resp.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
    )
    return resp


@router.post("/auth/login")
def login_user(
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        return RedirectResponse(url="/auth?error=Invalid+username+or+password.", status_code=303)

    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
    )
    return resp


@router.post("/auth/logout")
def logout_user():
    resp = RedirectResponse(url="/auth?notice=Logged+out.", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.post("/profile/tracks")
def update_tracks(
    second_lang: str = Form("All"),
    third_lang: str = Form("All"),
    lab_batch: str = Form("All"),
    next_url: str = Form("/"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    user.second_lang = second_lang if second_lang in SECOND_LANGUAGES else "All"
    user.third_lang = third_lang if third_lang in THIRD_LANGUAGES else "All"
    user.lab_batch = lab_batch if lab_batch in LAB_BATCHES else "All"
    db.commit()
    safe_next = next_url if next_url.startswith("/") else "/"
    return RedirectResponse(url=safe_next, status_code=303)
