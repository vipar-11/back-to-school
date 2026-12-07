from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import init_db
from app.routers import (
    add_routes,
    auth_routes,
    board_routes,
    daily_routes,
    prep_routes,
    vault_routes,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(auth_routes.router)
app.include_router(prep_routes.router)
app.include_router(daily_routes.router)
app.include_router(vault_routes.router)
app.include_router(add_routes.router)
app.include_router(board_routes.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.app_name, "ai_enabled": settings.ai_enabled}
