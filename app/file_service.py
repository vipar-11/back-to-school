"""Safe multi-format file storage and inline preview helpers."""

from pathlib import Path
import re
import uuid

from fastapi import HTTPException, UploadFile

from app.config import settings
from app.constants import (
    ALLOWED_EXTENSIONS,
    IMAGE_PREVIEW_EXTENSIONS,
    TEXT_PREVIEW_EXTENSIONS,
)


def sanitize_filename(name: str) -> str:
    base = Path(name or "file").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned or "upload"


async def save_upload_file(upload: UploadFile) -> dict:
    original = sanitize_filename(upload.filename or "upload")
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext or 'unknown'}'. Allowed: text, images, PDF, MS Office.",
        )

    data = await upload.read()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File '{original}' exceeds the {settings.max_upload_mb} MB limit.",
        )

    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest = settings.upload_path / stored_name
    dest.write_bytes(data)

    return {
        "original_filename": original,
        "stored_filename": stored_name,
        "content_type": upload.content_type or "application/octet-stream",
        "file_size": len(data),
    }


def delete_stored_file(stored_filename: str) -> None:
    target = settings.upload_path / Path(stored_filename).name
    if target.exists() and target.is_file():
        target.unlink()


def get_attachment_preview(stored_filename: str, max_chars: int = 12000) -> dict:
    """Return preview metadata for images or text-based files."""
    path = settings.upload_path / Path(stored_filename).name
    ext = path.suffix.lower()
    if ext in IMAGE_PREVIEW_EXTENSIONS:
        return {"kind": "image", "content": None}
    if ext in TEXT_PREVIEW_EXTENSIONS and path.exists():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            truncated = len(text) > max_chars
            return {
                "kind": "text",
                "content": text[:max_chars],
                "truncated": truncated,
            }
        except OSError:
            return {"kind": "file", "content": None}
    return {"kind": "file", "content": None}


def format_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"
