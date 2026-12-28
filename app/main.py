"""FastAPI entrypoint. Serves the JSON API, Swagger docs, and the dashboard."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from . import __version__
from .config import DASHBOARD_DIR, DATABASE_URL, ROOT_PATH
from .database import Base, engine
from .models import City
from .routers import energy, meta
from .schemas import HealthOut


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="台灣工業用電趨勢與電價試算系統",
    description=(
        "桃園、臺中、高雄 2023-2026 年工業用電趨勢查詢、縣市比較與版本化電價試算。"
        "資料蒐集、清洗與資料庫設計見專案 README。"
    ),
    version=__version__,
    root_path=ROOT_PATH,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(energy.router)
app.include_router(meta.router)

if DASHBOARD_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR)), name="static")


@app.get("/health", response_model=HealthOut, tags=["meta"], summary="健康檢查")
def health() -> HealthOut:
    backend = "postgresql" if DATABASE_URL.startswith("postgresql") else "sqlite"
    try:
        with engine.connect() as conn:
            count = conn.execute(select(func.count()).select_from(City)).scalar() or 0
    except Exception:
        # A database outage must not report as healthy; monitors and the
        # failover runbook key off this status code.
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": backend, "cities": 0},
        )
    return HealthOut(status="ok", database=backend, cities=int(count))


@app.get("/", include_in_schema=False)
def dashboard():
    index = DASHBOARD_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return HTMLResponse(
        "<h1>台灣工業用電趨勢與電價試算系統</h1>"
        "<p>API 文件在 <a href='/docs'>/docs</a>。Dashboard 尚未建立。</p>"
    )
