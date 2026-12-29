from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = Path(os.getenv("AURELIA_DATA_DIR", str(BACKEND_DIR / "data")))
UPLOAD_DIR = DATA_DIR / "uploads"
VERSION_DIR = DATA_DIR / "versions"
BENCHMARK_DIR = DATA_DIR / "benchmark_data"
MODEL_DIR = DATA_DIR / "models"
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"

for _path in (DATA_DIR, UPLOAD_DIR, VERSION_DIR, BENCHMARK_DIR, MODEL_DIR):
    _path.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("AURELIA_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'aurelia.db').as_posix()}")
MAX_UPLOAD_BYTES = int(os.getenv("AURELIA_MAX_UPLOAD_MB", "25")) * 1024 * 1024
MAX_ROWS = int(os.getenv("AURELIA_MAX_ROWS", "250000"))
MAX_COLUMNS = int(os.getenv("AURELIA_MAX_COLUMNS", "200"))
PREVIEW_DEFAULT = 25
PREVIEW_MAX = 200
SANDBOX_TIMEOUT_SECONDS = int(os.getenv("AURELIA_SANDBOX_TIMEOUT", "30"))
SANDBOX_MEMORY_MB = int(os.getenv("AURELIA_SANDBOX_MEMORY_MB", "1024"))
SANDBOX_MODE = os.getenv("AURELIA_SANDBOX_MODE", "auto")  # auto | subprocess | docker
CLEANING_PREVIEW_TTL_MINUTES = int(os.getenv("AURELIA_CLEANING_PREVIEW_TTL_MINUTES", "30"))
DEFAULT_OWNER = "local-user"
APP_VERSION = "1.0.0"
TRUST_POLICY_VERSION = "1.0.0"
# Local-only model settings. No external LLM endpoint is configured or called.
OLLAMA_BASE_URL = os.getenv("AURELIA_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("AURELIA_OLLAMA_MODEL", "")
LOCAL_LLM_ENABLED = os.getenv("AURELIA_LOCAL_LLM_ENABLED", "false").lower() == "true"
