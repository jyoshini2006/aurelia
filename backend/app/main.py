from __future__ import annotations

import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import APP_VERSION, DATA_DIR, FRONTEND_DIST, MAX_UPLOAD_BYTES
from .database import SessionLocal, init_db
from .engines.data import DataValidationError
from .engines.knowledge import get_knowledge_engine
from .engines.local_llm import get_local_model
from .engines.traffic import seed_sample_traffic
from .orchestrator import OrchestratorError
from .routers import ask, data, evaluate, sessions, system, traffic
from .services import seed_golden_datasets, seed_primary_sample
from .utils import utcnow

logging.basicConfig(level=os.getenv("AURELIA_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("aurelia")


def bootstrap() -> dict:
    """Idempotent local startup: schema, local model, knowledge, sample data."""
    started = time.perf_counter()
    init_db()
    db = SessionLocal()
    info = {}
    try:
        get_local_model()  # trains or loads the built-in local intent model
        info["knowledge_documents_updated"] = get_knowledge_engine().ensure_ingested(db)
        info["golden_datasets_created"] = seed_golden_datasets(db)
        info["primary_sample_created"] = seed_primary_sample(db)
        info["traffic_rows_seeded"] = seed_sample_traffic(db)
    finally:
        db.close()
    info["startup_ms"] = int((time.perf_counter() - started) * 1000)
    logger.info("AURELIA bootstrap complete: %s", info)
    return info


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap()
    yield


app = FastAPI(
    title="AURELIA API",
    description="Self-checking data analyst: deterministic engines, independent verification and a built-in local language model. No external LLM API is used.",
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:20]
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-ms"] = str(int((time.perf_counter() - started) * 1000))
    return response


def _error_payload(request: Request, code: str, message: str, details: dict | None = None) -> dict:
    return {
        "success": False,
        "error": {"code": code, "message": message, "details": details or {}},
        "request_id": getattr(request.state, "request_id", uuid.uuid4().hex[:20]),
    }


@app.exception_handler(OrchestratorError)
async def orchestrator_error_handler(request: Request, exc: OrchestratorError):
    return JSONResponse(status_code=exc.status_code, content=_error_payload(request, exc.code, exc.message, exc.details))


@app.exception_handler(DataValidationError)
async def data_validation_handler(request: Request, exc: DataValidationError):
    return JSONResponse(status_code=422, content=_error_payload(request, "validation_error", str(exc)))


@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError):
    errors = []
    for err in exc.errors():
        errors.append({"location": [str(x) for x in err.get("loc", [])], "message": err.get("msg", ""), "type": err.get("type", "")})
    return JSONResponse(status_code=422, content=_error_payload(request, "request_validation_error", "Request validation failed.", {"errors": errors}))


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
    code = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large", 429: "rate_limit_exceeded"}.get(exc.status_code, "http_error")
    return JSONResponse(status_code=exc.status_code, content=_error_payload(request, code, message))


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content=_error_payload(request, "internal_server_error", f"Unexpected server error: {type(exc).__name__}. Check the backend log for details."))


# ------------------------------- API routers -------------------------------
API_PREFIX = "/api/v1"
for router in (system.router, data.router, ask.router, traffic.router, evaluate.router, sessions.router):
    app.include_router(router, prefix=API_PREFIX)


# ----------------------------- frontend SPA --------------------------------
assets_dir = FRONTEND_DIST / "assets"
if assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


@app.get("/", include_in_schema=False)
def root():
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return JSONResponse(
        {
            "name": "AURELIA API",
            "version": APP_VERSION,
            "message": "Frontend build not found. Run `npm run build` in frontend/ or start the Vite dev server.",
            "docs": "/docs",
            "api": API_PREFIX,
        }
    )


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json"):
        return JSONResponse(status_code=404, content={"success": False, "error": {"code": "not_found", "message": "Endpoint not found."}})
    dist = FRONTEND_DIST.resolve()
    candidate = (dist / full_path).resolve()
    if dist in candidate.parents and candidate.is_file():
        return FileResponse(candidate)
    index = dist / "index.html"
    if index.exists():
        return FileResponse(index)
    return JSONResponse(status_code=404, content={"success": False, "error": {"code": "frontend_not_built", "message": "Frontend build not found."}})
