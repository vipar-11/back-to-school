from pathlib import Path
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from app.config import settings
from app.file_service import format_file_size
from app.ocr_service import is_html_content, sanitize_ocr_html

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

templates.env.globals["app_name"] = settings.app_name
templates.env.filters["filesize"] = format_file_size
templates.env.filters["is_html"] = is_html_content
templates.env.filters["safe_note_html"] = lambda s: Markup(sanitize_ocr_html(s))
