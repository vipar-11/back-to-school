import hashlib
import hmac
from pathlib import Path
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, settings
from app.database import get_db
from app.models import User

SESSION_COOKIE = "classhub_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # 30 days

_LOCAL_SECRET_FILE = PROJECT_ROOT / "data" / ".session_secret"
_CACHED_SECRET: Optional[str] = None


def _get_signing_secret() -> str:
    global _CACHED_SECRET
    if settings.secret_key.strip():
        return settings.secret_key.strip()
    if _CACHED_SECRET:
        return _CACHED_SECRET
    try:
        if _LOCAL_SECRET_FILE.exists():
            stored = _LOCAL_SECRET_FILE.read_text(encoding="utf-8").strip()
            if stored:
                _CACHED_SECRET = stored
                return _CACHED_SECRET
        _LOCAL_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        _LOCAL_SECRET_FILE.write_text(generated, encoding="utf-8")
        _LOCAL_SECRET_FILE.chmod(0o600)
        _CACHED_SECRET = generated
        return _CACHED_SECRET
    except OSError:
        _CACHED_SECRET = secrets.token_hex(32)
        return _CACHED_SECRET


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_get_signing_secret(), salt="classhub-auth-v1")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt, digest = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
        return hmac.compare_digest(dk.hex(), digest)
    except ValueError:
        return False


def create_session_token(user_id: int) -> str:
    return _serializer().dumps({"uid": user_id})


def decode_session_token(token: str) -> Optional[int]:
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
        return int(data["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    uid = decode_session_token(token)
    if uid is None:
        return None
    return db.get(User, uid)


def get_current_user(user: Optional[User] = Depends(get_optional_user)) -> User:
    if not user:
        raise HTTPException(status_code=303, headers={"Location": "/auth"})
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
