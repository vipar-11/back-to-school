"""Per-page HTML-preserving OCR (Sarvam Document AI) & e-Doc extraction with full logging."""

import asyncio
import html as html_stdlib
import io
import logging
from pathlib import Path
import re
from typing import Any
import uuid
import xml.etree.ElementTree as ET
import zipfile

from fastapi import UploadFile
import httpx

from app.config import settings
from app.constants import ALLOWED_EXTENSIONS, OCR_IMAGE_EXTENSIONS, TEXT_PREVIEW_EXTENSIONS
from app.file_service import sanitize_filename

logger = logging.getLogger("classhub.ocr")

_HTML_TAG_RE = re.compile(
    r"<(html|body|table|thead|tbody|tr|td|th|p|div|h[1-6]|ul|ol|li|br|hr|b|strong|i|em|u|span)\b",
    re.I,
)


def is_sarvam_available() -> bool:
    return settings.sarvam_enabled


def is_html_content(text: str) -> bool:
    return bool(_HTML_TAG_RE.search(text or ""))


def sanitize_ocr_html(raw_html: str) -> str:
    """For inline rendering fallback only; strips scripts/events while keeping formatting."""
    text = (raw_html or "").strip()
    body_match = re.search(r"<body[^>]*>(.*?)</body>", text, re.I | re.S)
    if body_match:
        text = body_match.group(1).strip()
    text = re.sub(r"<(script|iframe|object|embed|head)[^>]*>.*?</\1>", "", text, flags=re.I | re.S)
    text = re.sub(r"<(script|iframe|object|embed)[^>]*/>", "", text, flags=re.I)
    text = re.sub(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", text, flags=re.I)
    text = re.sub(r"(href|src)\s*=\s*([\"'])\s*javascript:[^\"']*\2", r'\1="#"', text, flags=re.I)
    return text.strip()


def _wrap_plain_text_as_html(title: str, plain_text: str) -> str:
    escaped = html_stdlib.escape(plain_text)
    safe_title = html_stdlib.escape(title)
    return (
        "<!DOCTYPE html>\n"
        "<html><head><meta charset=\"utf-8\">"
        f"<title>{safe_title}</title>"
        "<style>"
        "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "margin:14px;color:#0f172a;line-height:1.55;font-size:14px;}"
        "pre{white-space:pre-wrap;word-wrap:break-word;font-family:inherit;margin:0;}"
        "</style></head>"
        f"<body><pre>{escaped}</pre></body></html>"
    )


def _extract_docx_text(raw_bytes: bytes) -> str:
    """Extract readable paragraphs from a .docx Word document using stdlib only."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)
    return "\n".join(paragraphs).strip()


def _extract_raw_html_from_json(payload: Any) -> str:
    """Pull raw HTML as-is from Sarvam Document AI JSON response without stripping formatting."""
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, dict):
        for key in ("html", "html_content", "content", "output", "text", "extracted_text", "markdown"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for list_key in ("pages", "results", "blocks", "documents"):
            items = payload.get(list_key)
            if isinstance(items, list):
                parts = [_extract_raw_html_from_json(item) for item in items]
                parts = [p for p in parts if p]
                if parts:
                    return "\n".join(parts)
    if isinstance(payload, list):
        parts = [_extract_raw_html_from_json(item) for item in payload]
        parts = [p for p in parts if p]
        return "\n".join(parts)
    return ""


def _extract_raw_html_from_zip(zip_bytes: bytes) -> str:
    """Extract raw HTML file(s) as-is from Sarvam Document AI output ZIP."""
    html_parts = []
    text_parts = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in sorted(zf.namelist()):
            if name.startswith("__MACOSX"):
                continue
            lower = name.lower()
            if lower.endswith((".html", ".htm")):
                raw = zf.read(name).decode("utf-8", errors="replace").strip()
                if raw:
                    html_parts.append(raw)
            elif lower.endswith((".md", ".txt")):
                content = zf.read(name).decode("utf-8", errors="replace").strip()
                if content:
                    text_parts.append(content)
    if html_parts:
        return "\n".join(html_parts).strip()
    return "\n\n".join(text_parts).strip()


async def _run_sarvam_ocr(filename: str, raw_bytes: bytes, content_type: str) -> tuple[bool, str, str]:
    """Call Sarvam AI Document AI (/doc-ai/v1/job/parse) and return raw HTML as-is."""
    ocr_url = settings.sarvam_ocr_url.strip()
    headers = {"api-subscription-key": settings.sarvam_api_key.strip()}
    files = {"file": (filename, raw_bytes, content_type or "application/octet-stream")}
    data = {
        "language": settings.sarvam_language,
        "output_format": settings.sarvam_output_format,
    }

    logger.info(
        "Sarvam OCR: submitting '%s' (%d bytes, format=%s) to %s",
        filename,
        len(raw_bytes),
        settings.sarvam_output_format,
        ocr_url,
    )

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(ocr_url, headers=headers, files=files, data=data)
        if resp.status_code >= 400:
            body_preview = resp.text[:500]
            logger.error(
                "Sarvam OCR submit failed for '%s': HTTP %s | URL=%s | Body=%s",
                filename,
                resp.status_code,
                ocr_url,
                body_preview,
            )
            return False, "", f"Sarvam OCR failed (HTTP {resp.status_code}): {body_preview or 'See server logs.'}"

        resp_ct = resp.headers.get("content-type", "")
        if "application/json" not in resp_ct:
            direct = resp.text.strip()
            if direct:
                return True, direct, f"Converted '{filename}' via Sarvam AI OCR."
            logger.error("Sarvam OCR returned empty non-JSON response for '%s'", filename)
            return False, "", "Sarvam OCR returned an empty response."

        payload = resp.json()
        immediate = _extract_raw_html_from_json(payload)
        job_id = payload.get("job_id") or payload.get("id")
        if immediate and not job_id:
            return True, immediate, f"Converted '{filename}' via Sarvam AI OCR."

        if not job_id:
            logger.error("Sarvam OCR response missing both content and job_id: %s", str(payload)[:500])
            return False, "", "Sarvam OCR returned an unexpected response (see server logs)."

        base_job_url = ocr_url.rsplit("/parse", 1)[0]
        status_url = f"{base_job_url}/{job_id}/status"
        results_url = f"{base_job_url}/{job_id}/results"
        download_url_ep = f"{base_job_url}/{job_id}/download-url"

        logger.info("Sarvam OCR job started: job_id=%s for '%s'", job_id, filename)
        state = "pending"
        for attempt in range(30):
            await asyncio.sleep(1.5)
            st_resp = await client.get(status_url, headers=headers)
            if st_resp.status_code >= 400:
                logger.error(
                    "Sarvam OCR status check failed (job_id=%s): HTTP %s | %s",
                    job_id,
                    st_resp.status_code,
                    st_resp.text[:400],
                )
                return False, "", f"Sarvam OCR status check failed (HTTP {st_resp.status_code})."

            st_json = st_resp.json()
            state = str(st_json.get("job_state") or st_json.get("status") or "").lower()
            logger.info("Sarvam OCR poll %d: job_id=%s state=%s", attempt + 1, job_id, state)
            if state in ("completed", "partially_completed", "succeeded", "done"):
                break
            if state in ("failed", "rejected", "error", "cancelled"):
                logger.error("Sarvam OCR job %s ended with state=%s | payload=%s", job_id, state, str(st_json)[:500])
                return False, "", f"Sarvam OCR job {state}. Check server logs for details."
        else:
            logger.error("Sarvam OCR job %s timed out while in state=%s", job_id, state)
            return False, "", "Sarvam OCR timed out waiting for completion."

        # Try /results first
        res_resp = await client.get(results_url, headers=headers)
        if res_resp.status_code < 400 and "application/json" in res_resp.headers.get("content-type", ""):
            extracted = _extract_raw_html_from_json(res_resp.json())
            if extracted:
                return True, extracted, f"Converted '{filename}' via Sarvam AI OCR."

        # Fallback: /download-url -> download ZIP and keep raw HTML untouched
        dl_meta = await client.get(download_url_ep, headers=headers)
        if dl_meta.status_code < 400:
            dl_json = dl_meta.json()
            signed_url = (
                dl_json.get("download_url")
                or dl_json.get("url")
                or (
                    dl_json.get("download_urls")[0]
                    if isinstance(dl_json.get("download_urls"), list) and dl_json.get("download_urls")
                    else ""
                )
            )
            if signed_url:
                file_resp = await client.get(signed_url)
                if file_resp.status_code < 400:
                    try:
                        extracted = _extract_raw_html_from_zip(file_resp.content)
                    except zipfile.BadZipFile:
                        extracted = file_resp.text.strip()
                    if extracted:
                        return True, extracted, f"Converted '{filename}' via Sarvam AI OCR."

        logger.error(
            "Sarvam OCR job %s completed but no HTML extracted | results_status=%s | download_status=%s",
            job_id,
            res_resp.status_code,
            dl_meta.status_code,
        )
        return False, "", "Sarvam OCR completed but returned no readable content (see server logs)."


async def extract_from_bytes(filename: str, raw_bytes: bytes, content_type: str = "") -> dict[str, Any]:
    """Produce untouched HTML (or plain text wrapped as HTML) for a single page/document."""
    clean_name = sanitize_filename(filename)
    ext = Path(clean_name).suffix.lower()

    if not raw_bytes:
        return {"ok": False, "method": "none", "filename": clean_name, "html": "", "text": "", "message": f"File '{clean_name}' is empty."}

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        return {
            "ok": False,
            "method": "none",
            "filename": clean_name,
            "html": "",
            "text": "",
            "message": f"File '{clean_name}' exceeds the {settings.max_upload_mb} MB limit.",
        }

    # 1. HTML files: keep completely as-is!
    if ext in (".html", ".htm"):
        raw_html = raw_bytes.decode("utf-8", errors="replace").strip()
        return {
            "ok": True,
            "method": "direct_html",
            "filename": clean_name,
            "html": raw_html,
            "text": raw_html,
            "message": f"Kept HTML as-is from '{clean_name}'.",
        }

    # 2. Plain text / Markdown / CSV: wrap cleanly as HTML for uniform page viewing
    if ext in TEXT_PREVIEW_EXTENSIONS:
        decoded = raw_bytes.decode("utf-8", errors="replace").strip()
        wrapped_html = _wrap_plain_text_as_html(clean_name, decoded)
        logger.info("Loaded plain text from '%s' (%d chars)", clean_name, len(decoded))
        return {
            "ok": True,
            "method": "direct_text",
            "filename": clean_name,
            "html": wrapped_html,
            "text": decoded,
            "message": f"Loaded text from '{clean_name}'.",
        }

    # 3. Microsoft Word (.docx)
    if ext == ".docx":
        try:
            extracted = _extract_docx_text(raw_bytes)
            if not extracted:
                return {"ok": False, "method": "docx_empty", "filename": clean_name, "html": "", "text": "", "message": f"No readable text found in '{clean_name}'."}
            wrapped_html = _wrap_plain_text_as_html(clean_name, extracted)
            logger.info("Extracted text from Word document '%s' (%d chars)", clean_name, len(extracted))
            return {
                "ok": True,
                "method": "docx_text",
                "filename": clean_name,
                "html": wrapped_html,
                "text": extracted,
                "message": f"Extracted Word document '{clean_name}'.",
            }
        except Exception as exc:
            logger.exception("Failed to parse .docx '%s': %s", clean_name, exc)
            return {"ok": False, "method": "docx_error", "filename": clean_name, "html": "", "text": "", "message": f"Could not read Word file '{clean_name}'."}

    # 4. Scanned images & PDFs via Sarvam AI OCR -> raw HTML kept as-is!
    if ext in OCR_IMAGE_EXTENSIONS:
        if not settings.sarvam_enabled:
            logger.warning("Sarvam OCR requested for '%s' but SARVAM_API_KEY is not configured.", clean_name)
            return {
                "ok": False,
                "method": "manual_fallback",
                "filename": clean_name,
                "html": "",
                "text": "",
                "message": (
                    "Sarvam AI OCR is not configured (set SARVAM_API_KEY in .env). "
                    "Original image was saved — you can redo OCR once configured."
                ),
            }

        try:
            ok, content, msg = await _run_sarvam_ocr(
                filename=clean_name,
                raw_bytes=raw_bytes,
                content_type=content_type or "application/octet-stream",
            )
            page_html = content if is_html_content(content) else (_wrap_plain_text_as_html(clean_name, content) if content else "")
            return {
                "ok": ok,
                "method": "sarvam_ocr" if ok else "sarvam_error",
                "filename": clean_name,
                "html": page_html,
                "text": content,
                "message": msg,
            }
        except Exception as exc:
            logger.exception("Sarvam OCR exception for '%s': %s", clean_name, exc)
            return {
                "ok": False,
                "method": "sarvam_error",
                "filename": clean_name,
                "html": "",
                "text": "",
                "message": f"Sarvam AI OCR error ({type(exc).__name__}: {exc}). Original image was saved; check terminal logs.",
            }

    return {
        "ok": False,
        "method": "unsupported",
        "filename": clean_name,
        "html": "",
        "text": "",
        "message": f"Unsupported file '{ext or 'unknown'}'. Use camera images, PDFs, Word (.docx), HTML, or text files.",
    }


async def extract_text_from_upload(upload: UploadFile) -> dict[str, Any]:
    raw_bytes = await upload.read()
    return await extract_from_bytes(upload.filename or "upload", raw_bytes, upload.content_type or "")


async def save_and_process_pages(uploads: list[UploadFile]) -> dict[str, Any]:
    """Save EACH uploaded page as its own original file + its own untouched .html file (no merging!)."""
    valid_uploads = [u for u in uploads if u and u.filename]
    if not valid_uploads:
        return {
            "ok": False,
            "pages": [],
            "combined_for_checks": "",
            "message": "Please capture at least one page or choose a document.",
        }

    pages: list[dict[str, Any]] = []
    check_snippets: list[str] = []
    errors: list[str] = []
    ocr_success_count = 0

    for idx, upload in enumerate(valid_uploads, 1):
        orig_name = sanitize_filename(upload.filename or f"page_{idx}")
        ext = Path(orig_name).suffix.lower()
        raw_bytes = await upload.read()

        stored_name = ""
        if raw_bytes and ext in (ALLOWED_EXTENSIONS | {".html", ".htm"}):
            max_bytes = settings.max_upload_mb * 1024 * 1024
            if len(raw_bytes) <= max_bytes:
                stored_name = f"{uuid.uuid4().hex}{ext}"
                (settings.upload_path / stored_name).write_bytes(raw_bytes)

        res = await extract_from_bytes(orig_name, raw_bytes, upload.content_type or "")
        html_filename = ""
        if res["ok"] and res["html"]:
            html_filename = f"{uuid.uuid4().hex}.html"
            (settings.upload_path / html_filename).write_text(res["html"], encoding="utf-8")
            check_snippets.append(res["html"])
            ocr_success_count += 1
        else:
            errors.append(f"Page {idx} ({orig_name}): {res['message']}")

        if stored_name or html_filename:
            pages.append(
                {
                    "page_number": idx,
                    "original_filename": orig_name,
                    "stored_filename": stored_name,
                    "content_type": upload.content_type or "application/octet-stream",
                    "file_size": len(raw_bytes),
                    "html_filename": html_filename,
                    "ocr_ok": bool(html_filename),
                    "message": res["message"],
                }
            )

    if ocr_success_count > 0:
        msg = f"Processed {ocr_success_count} of {len(valid_uploads)} page(s) as individual HTML files."
        if errors:
            msg += f" Warnings: {'; '.join(errors)}"
        return {
            "ok": True,
            "pages": pages,
            "combined_for_checks": "\n".join(check_snippets),
            "message": msg,
        }

    return {
        "ok": False,
        "pages": pages,
        "combined_for_checks": "",
        "message": " | ".join(errors) if errors else "Could not OCR uploaded pages.",
    }


async def redo_ocr_for_page(page: Any) -> dict[str, Any]:
    """Re-run Sarvam AI OCR on a single NotebookPage's original file and save its individual HTML."""
    file_path = settings.upload_path / Path(page.stored_filename).name
    if not file_path.exists():
        return {"ok": False, "html_filename": page.html_filename, "message": f"Original file '{page.original_filename}' is missing."}

    raw_bytes = file_path.read_bytes()
    res = await extract_from_bytes(page.original_filename, raw_bytes, page.content_type or "")
    if not res["ok"] or not res["html"]:
        return {"ok": False, "html_filename": page.html_filename, "message": res["message"]}

    html_name = Path(page.html_filename).name if page.html_filename else f"{uuid.uuid4().hex}.html"
    (settings.upload_path / html_name).write_text(res["html"], encoding="utf-8")
    return {
        "ok": True,
        "html_filename": html_name,
        "message": f"Re-ran OCR for Page {page.page_number} ({page.original_filename}).",
    }
