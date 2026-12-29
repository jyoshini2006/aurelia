"""Sandbox manager for the Execution Intelligence engine.

The default mode runs a whitelisted, generated analytical program in a separate
Python process with:
  * isolated Python mode (-I)
  * a disposable working directory that contains only a read-only CSV copy and
    the validated plan
  * a minimal environment (no application secrets, no database URL)
  * CPU, memory, file-size and wall-clock limits
  * network syscalls disabled inside the worker runtime
  * stdout parsed through a strict marker; output size is capped

The worker never imports AURELIA application code.  The API process does not
execute analytical code in-process.
"""
from __future__ import annotations

import json
import os
try:
    import resource
except ImportError:
    resource = None
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import SANDBOX_MEMORY_MB, SANDBOX_TIMEOUT_SECONDS
from . import worker_runtime as _worker_module  # only to locate the source path; never executed in-process

MARKER = "__AURELIA_RESULT__"
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
ALLOWED_INTENTS = {
    "missing_values", "descriptive", "group_aggregate", "top_n", "correlation",
    "hypothesis_test", "outliers", "regression", "forecast", "clustering",
}
WORKER_SOURCE = Path(_worker_module.__file__)


@dataclass
class SandboxOutcome:
    status: str  # completed | failed | timed_out
    result: dict[str, Any] | None
    error: str | None
    error_type: str | None
    duration_ms: int
    rows_read: int | None
    runtime_engine: str | None
    runtime_version: str


def _limit_resources() -> None:  # pragma: no cover - POSIX only
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (SANDBOX_TIMEOUT_SECONDS, SANDBOX_TIMEOUT_SECONDS + 2))
    except (ValueError, OSError):
        pass
    try:
        memory_bytes = SANDBOX_MEMORY_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    except (ValueError, OSError):
        pass
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
    except (ValueError, OSError):
        pass
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ValueError, OSError):
        pass


def classify_error(message: str, timed_out: bool = False) -> str:
    if timed_out:
        return "timeout"
    low = (message or "").lower()
    if "network" in low:
        return "security"
    if "not enough" in low or "required" in low or "no valid" in low or "missing" in low:
        return "data"
    if "unsupported" in low or "not wired" in low:
        return "unsupported"
    if "memoryerror" in low:
        return "resource_limit"
    return "execution"


def run_plan(plan: dict[str, Any], csv_path: str | Path, timeout_seconds: int | None = None) -> SandboxOutcome:
    intent = plan.get("intent")
    if intent not in ALLOWED_INTENTS:
        return SandboxOutcome(
            status="failed", result=None, error=f"Unsupported execution intent '{intent}'.", error_type="unsupported",
            duration_ms=0, rows_read=None, runtime_engine=None, runtime_version="aurelia-worker/1.0",
        )
    timeout = int(timeout_seconds or SANDBOX_TIMEOUT_SECONDS)
    workdir = Path(tempfile.mkdtemp(prefix="aurelia-exec-"))
    started = time.perf_counter()
    try:
        data_copy = workdir / "data.csv"
        shutil.copyfile(csv_path, data_copy)
        os.chmod(data_copy, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        plan_copy = workdir / "plan.json"
        plan_copy.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        os.chmod(plan_copy, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        worker_copy = workdir / "worker_runtime.py"
        shutil.copyfile(WORKER_SOURCE, worker_copy)
        os.chmod(worker_copy, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "HOME": str(workdir),
        }
        use_limits = os.name == "posix"
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(worker_copy), str(data_copy), str(plan_copy)],
            cwd=str(workdir),
            env={**(env), "SystemRoot": __import__("os").environ.get("SystemRoot", "")},
            capture_output=True,
            timeout=timeout,
            preexec_fn=_limit_resources if use_limits else None,
            check=False,
        )
        duration_ms = int((time.perf_counter() - started) * 1000)
        stdout = proc.stdout.decode("utf-8", errors="replace")
        stderr = proc.stderr.decode("utf-8", errors="replace")
        if len(stdout.encode("utf-8")) > MAX_OUTPUT_BYTES:
            return SandboxOutcome("failed", None, "Worker output exceeded the allowed size limit.", "resource_limit", duration_ms, None, None, "aurelia-worker/1.0")
        payload = None
        lines = stdout.splitlines()
        for i, line in enumerate(lines):
            if line.strip() == MARKER and i + 1 < len(lines):
                try:
                    payload = json.loads(lines[i + 1])
                except json.JSONDecodeError:
                    payload = None
                break
        if payload is None:
            detail = stderr.strip().splitlines()[-1] if stderr.strip() else "Worker returned no structured result."
            if proc.returncode != 0 and not stderr.strip():
                detail = f"Worker process exited with code {proc.returncode}."
            return SandboxOutcome("failed", None, detail[:800], classify_error(detail), duration_ms, None, None, "aurelia-worker/1.0")
        if not payload.get("ok"):
            err = str(payload.get("error") or "Analytical worker failed.")
            return SandboxOutcome("failed", None, err[:800], classify_error(err), duration_ms, payload.get("rows_read"), payload.get("runtime_engine"), "aurelia-worker/1.0")
        return SandboxOutcome(
            "completed", payload.get("result"), None, None, duration_ms,
            payload.get("rows_read"), payload.get("runtime_engine"), "aurelia-worker/1.0",
        )
    except subprocess.TimeoutExpired:
        duration_ms = int((time.perf_counter() - started) * 1000)
        return SandboxOutcome("timed_out", None, f"Analysis exceeded the {timeout}-second execution limit.", "timeout", duration_ms, None, None, "aurelia-worker/1.0")
    except Exception as exc:  # noqa: BLE001
        duration_ms = int((time.perf_counter() - started) * 1000)
        msg = f"{type(exc).__name__}: {exc}"
        return SandboxOutcome("failed", None, msg[:800], classify_error(msg), duration_ms, None, None, "aurelia-worker/1.0")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def sandbox_info() -> dict[str, Any]:
    return {
        "mode": "isolated subprocess worker",
        "containerized": False,
        "docker_available": shutil.which("docker") is not None,
        "python_isolated_mode": True,
        "timeout_seconds": SANDBOX_TIMEOUT_SECONDS,
        "memory_limit_mb": SANDBOX_MEMORY_MB,
        "network_disabled_in_worker": True,
        "secrets_passed": False,
        "note": "A disposable subprocess with resource limits is used because Docker is not available in this environment. The worker runtime also blocks socket connections.",
    }
