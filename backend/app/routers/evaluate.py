from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines.evaluation import run_benchmark, serialize_result_row, serialize_run
from ..models import BenchmarkResult, BenchmarkRun
from ..orchestrator import OrchestratorError
from ..schemas import BenchmarkRunRequest
from ..utils import ok

router = APIRouter()


def _results_for(db: Session, run_id: str) -> list[BenchmarkResult]:
    return db.scalars(select(BenchmarkResult).where(BenchmarkResult.run_id == run_id).order_by(BenchmarkResult.case_id, BenchmarkResult.system)).all()


@router.post("/benchmarks/run")
def run_benchmark_endpoint(payload: BenchmarkRunRequest, db: Session = Depends(get_db)):
    try:
        run = run_benchmark(db, payload.benchmark_name, payload.categories, payload.systems)
    except Exception as exc:  # noqa: BLE001
        raise OrchestratorError(f"Benchmark run failed: {exc}", "benchmark_failed", 500) from exc
    results = _results_for(db, run.id)
    return ok(serialize_run(run, include_results=True, results=results))


@router.get("/benchmarks")
def list_benchmarks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    query = select(BenchmarkRun)
    count_query = select(func.count()).select_from(BenchmarkRun)
    if status:
        query = query.where(BenchmarkRun.status == status)
        count_query = count_query.where(BenchmarkRun.status == status)
    total = int(db.scalar(count_query) or 0)
    rows = db.scalars(query.order_by(BenchmarkRun.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for run in rows:
        data = serialize_run(run, include_results=False)
        data["case_count"] = int(db.scalar(select(func.count()).select_from(BenchmarkResult).where(BenchmarkResult.run_id == run.id)) or 0)
        items.append(data)
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/benchmarks/{benchmark_id}")
def benchmark_detail(benchmark_id: str, db: Session = Depends(get_db)):
    run = db.get(BenchmarkRun, benchmark_id)
    if run is None:
        raise OrchestratorError("Benchmark run not found.", "benchmark_not_found", 404)
    results = _results_for(db, benchmark_id)
    return ok(serialize_run(run, include_results=True, results=results))


@router.get("/benchmarks/{benchmark_id}/cases/{case_id}")
def benchmark_case(benchmark_id: str, case_id: str, system: str | None = Query(default=None), db: Session = Depends(get_db)):
    run = db.get(BenchmarkRun, benchmark_id)
    if run is None:
        raise OrchestratorError("Benchmark run not found.", "benchmark_not_found", 404)
    query = select(BenchmarkResult).where(BenchmarkResult.run_id == benchmark_id, BenchmarkResult.case_id == case_id)
    if system:
        query = query.where(BenchmarkResult.system == system)
    rows = db.scalars(query).all()
    if not rows:
        raise OrchestratorError("Benchmark case not found.", "benchmark_case_not_found", 404)
    return ok({"benchmark_id": benchmark_id, "case_id": case_id, "items": [serialize_result_row(r) for r in rows]})
