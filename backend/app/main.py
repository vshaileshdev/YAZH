import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import auth, children, control, tasks, webhooks
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.services.safety import check_stale_heartbeats, run_retention_cleanup


async def _background_tamper_and_retention_loop() -> None:
    while True:
        await asyncio.sleep(300)
        db = SessionLocal()
        try:
            check_stale_heartbeats(db, stale_minutes=5)
            run_retention_cleanup(db, retention_days=30)
        except Exception:
            pass
        finally:
            db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Ensure tables exist for local dev & quick startup (use Alembic migrations in prod)
    Base.metadata.create_all(bind=engine)
    bg_task = asyncio.create_task(_background_tamper_and_retention_loop())
    try:
        yield
    finally:
        bg_task.cancel()


settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.middleware("http")
async def add_static_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") and response.status_code == 200:
        response.headers.setdefault("Cache-Control", "public, max-age=604800")
    return response


STATIC_DIR = Path(__file__).resolve().parent / "static"
ANDROID_ROOT = Path(__file__).resolve().parents[2] / "android-apps"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def product_website():
    return FileResponse(STATIC_DIR / "website.html")


@app.get("/console", include_in_schema=False)
def console_workbench():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/parent", include_in_schema=False)
def parent_portal():
    return FileResponse(STATIC_DIR / "parent.html")


@app.get("/child", include_in_schema=False)
def child_portal():
    return FileResponse(STATIC_DIR / "child.html")


@app.api_route("/downloads/{apk_name}", methods=["GET", "HEAD"], include_in_schema=False)
def download_apk(apk_name: str):
    from fastapi import HTTPException

    bundled_dir = Path(__file__).resolve().parent / "downloads"
    mapping = {
        "parent-app.apk": [
            bundled_dir / "parent-app.apk",
            ANDROID_ROOT / "parent-app/build/outputs/apk/release/parent-app-release.apk",
            ANDROID_ROOT / "parent-app/build/outputs/apk/debug/parent-app-debug.apk",
        ],
        "child-app.apk": [
            bundled_dir / "child-app.apk",
            ANDROID_ROOT / "child-app/build/outputs/apk/release/child-app-release.apk",
            ANDROID_ROOT / "child-app/build/outputs/apk/debug/child-app-debug.apk",
        ],
    }
    candidates = mapping.get(apk_name, [])
    for path in candidates:
        if path.exists():
            return FileResponse(
                path,
                media_type="application/vnd.android.package-archive",
                filename=apk_name,
            )
    raise HTTPException(status_code=404, detail="APK not built yet")


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name, "environment": settings.environment}


app.include_router(auth.router, prefix="/api/v1")
app.include_router(children.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(control.router, prefix="/api/v1")
app.include_router(webhooks.router, prefix="/api/v1")
