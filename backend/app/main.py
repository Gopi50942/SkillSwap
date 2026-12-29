import os
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from app.config import get_settings
from app.firebase import init_firebase
from app.routers import users, matches, sessions, reviews, chat, leaderboard

settings = get_settings()

# ── Frontend dir ─────────────────────────────────────────────
FRONTEND_DIR = Path(__file__).parent.parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_firebase()
    # Only auto-open browser during local development (never on Render/prod)
    if settings.app_env == "development" and not os.getenv("RENDER") and not os.getenv("PORT"):
        def open_browser():
            import time
            time.sleep(1)
            webbrowser.open("http://localhost:8000")
        threading.Thread(target=open_browser, daemon=True).start()
    print("\n✅ SkillSwap is running!")
    yield


app = FastAPI(
    title="SkillSwap API",
    description="Peer-to-peer skill exchange — FastAPI + Firebase",
    version="1.0.0",
    lifespan=lifespan,
)

# Build CORS origins from settings + known deployed/local origins
_configured_origins = [
    o.strip().lstrip(".").rstrip("/")
    for o in (settings.frontend_origin or "").split(",")
    if o.strip()
]
_allowed_origins = list(dict.fromkeys([
    *_configured_origins,
    "https://skill-swap-six-chi.vercel.app",
    "http://localhost:3000",
    "http://localhost:5500",
    "http://localhost:8000",
]))

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return HTMLResponse(content=index_file.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h2>Frontend not found. Place index.html in the frontend/ folder.</h2>")


@app.get("/manifest.json")
async def serve_manifest():
    f = FRONTEND_DIR / "manifest.json"
    if f.exists():
        return FileResponse(f, media_type="application/manifest+json")
    return HTMLResponse(status_code=404, content="Not found")


@app.get("/sw.js")
async def serve_sw():
    f = FRONTEND_DIR / "sw.js"
    if f.exists():
        return FileResponse(f, media_type="application/javascript")
    return HTMLResponse(status_code=404, content="Not found")


@app.get("/icons/{filename}")
async def serve_icon(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        return HTMLResponse(status_code=400, content="Invalid filename")
    f = FRONTEND_DIR / "icons" / filename
    if f.exists() and f.suffix.lower() == ".png":
        return FileResponse(f, media_type="image/png")
    return HTMLResponse(status_code=404, content="Not found")

# ── API Routes ───────────────────────────────────────────────
app.include_router(users.router,       prefix="/api/v1")
app.include_router(matches.router,     prefix="/api/v1")
app.include_router(sessions.router,    prefix="/api/v1")
app.include_router(reviews.router,     prefix="/api/v1")
app.include_router(chat.router,        prefix="/api/v1")
app.include_router(leaderboard.router, prefix="/api/v1")

@app.get("/health")
async def health():
    return {"status": "ok"}