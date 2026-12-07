from pathlib import Path
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.file_service import format_file_size

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

templates.env.globals["app_name"] = settings.app_name
templates.env.filters["filesize"] = format_file_size
