import configparser
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_INI_PATH = PROJECT_ROOT / "config.ini"

# Load only secrets (AI_API_KEY) from .env into environment
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    def __init__(self, ini_path: Path = CONFIG_INI_PATH) -> None:
        parser = configparser.ConfigParser()
        if ini_path.exists():
            parser.read(ini_path, encoding="utf-8")

        self.app_name: str = parser.get("app", "app_name", fallback="ClassHub")
        self.database_url: str = parser.get("app", "database_url", fallback="sqlite:///./data/classhub.db")
        self.upload_dir: str = parser.get("app", "upload_dir", fallback="./uploads")
        self.max_upload_mb: int = parser.getint("app", "max_upload_mb", fallback=15)

        self.ai_base_url: str = parser.get("ai", "base_url", fallback="https://api.openai.com/v1")
        self.ai_model: str = parser.get("ai", "model", fallback="gpt-4o-mini")

        # Secrets live outside config.ini; default to empty strings
        self.secret_key: str = os.getenv("SECRET_KEY", "")
        self.ai_api_key: str = os.getenv("AI_API_KEY", "")

    @property
    def ai_enabled(self) -> bool:
        key = (self.ai_api_key or "").strip()
        if not key or "fake" in key.lower() or key.lower().startswith("your-"):
            return False
        return True

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()
