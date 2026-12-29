from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..models import Analysis, AnalysisEvent, EvidenceRecord
from ..orchestrator import (
    OrchestratorError, analysis_to_dict, approve_plan, cancel_analysis, clarify_analysis, create_analysis, edit_plan,
    events_after, get_analysis_or_error, get_evidence, get_verification, latest_plan_row, list_recent_analyses, plan_to_dict,
    run_execution_task, serialize_result, start_execution,
)
from ..schemas import AnalysisCreate, ApproveRequest, ClarifyRequest, ExecuteRequest, PlanEditRequest
from ..utils import iso, new_id, ok

router = APIRouter()

TERMINAL_STATUSES = {"completed", "completed_with_warning", "failed", "cancelled"}


@router.post("/analyses")
def create_analysis_endpoint(payload: AnalysisCreate, db: Session = Depends(get_db)):
    analysis = create_analysis(db, payload.dataset_id, payload.question, payload.session_id)
    return ok(analysis_to_dict(db, analysis, include_plan=True))


@router.get("/analyses")
def list_analyses(
    limit: int = Query(default=50, ge=1, le=200),
    trust_label: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    rows = list_recent_analyses(db, limit=limit)
    if trust_label:
        rows = [r for r in rows if r.get("trust_label") == trust_label]
    return ok({"items": rows, "total": len(rows)})


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str, db: Session = Depends(get_db)):
    analysis = get_analysis_or_error(db, analysis_id)
    return ok(analysis_to_dict(db, analysis, include_plan=True, include_result=False))


@router.get("/analyses/{analysis_id}/plan")
def get_analysis_plan(analysis_id: str, db: Session = Depends(get_db)):
    get_analysis_or_error(db, analysis_id)
    row = latest_plan_row(db, analysis_id)
    if row is None:
        raise OrchestratorError("No plan exists for this analysis.", "plan_not_found", 404)
    return ok(plan_to_dict(row))


@router.put("/analyses/{analysis_id}/plan")
def edit_analysis_plan(analysis_id: str, payload: PlanEditRequest, db: Session = Depends(get_db)):
    overrides = dict(payload.overrides or {})
    if payload.operations:
        # Accept a simplified operations list for API clients and translate it to plan overrides.
        ops = payload.operations
        for op in ops:
            params = op.get("parameters", op)
            typ = op.get("type") or op.get("operation")
            if typ in ("aggregate", "group_by_aggregate"):
                if params.get("method") in ("mean", "sum", "median", "min", "max", "count"):
                    overrides["aggregation"] = params["method"]
                if params.get("aggregation"):
                    overrides["aggregation"] = params["aggregation"]
                if params.get("column"):
                    overrides["target"] = params["column"]
                if params.get("target_column"):
                    overrides["target"] = params["target_column"]
                if params.get("group_column"):
                    overrides["group_by"] = params["group_column"]
            elif typ == "group_by" and params.get("column"):
                overrides["group_by"] = params["column"]
            elif typ == "sort" and "ascending" in params:
                overrides["sort"] = "asc" if params["ascending"] else "desc"
            elif typ == "limit":
                overrides["limit"] = params.get("limit")
                overrides["top_n"] = params.get("limit")
            elif typ == "correlate" and params.get("method"):
                overrides["method"] = params["method"]
    analysis = edit_plan(db, analysis_id, overrides)
    return ok(analysis_to_dict(db, analysis, include_plan=True))


@router.post("/analyses/{analysis_id}/clarify")
def clarify_endpoint(analysis_id: str, payload: ClarifyRequest, db: Session = Depends(get_db)):
    analysis = clarify_analysis(db, analysis_id, payload.answer)
    return ok(analysis_to_dict(db, analysis, include_plan=True))


@router.post("/analyses/{analysis_id}/approve")
def approve_endpoint(analysis_id: str, payload: ApproveRequest, db: Session = Depends(get_db)):
    analysis = approve_plan(db, analysis_id, payload.plan_id, payload.approved)
    return ok(analysis_to_dict(db, analysis, include_plan=True))


@router.post("/analyses/{analysis_id}/execute")
def execute_endpoint(analysis_id: str, payload: ExecuteRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    execution = start_execution(db, analysis_id, payload.plan_id)
    background_tasks.add_task(run_execution_task, analysis_id, execution.id)
    return ok({"analysis_id": analysis_id, "execution_id": execution.id, "status": "executing", "plan_id": execution.plan_id})


@router.post("/analyses/{analysis_id}/cancel")
def cancel_endpoint(analysis_id: str, db: Session = Depends(get_db)):
    analysis = cancel_analysis(db, analysis_id)
    return ok(analysis_to_dict(db, analysis, include_plan=True))


@router.get("/analyses/{analysis_id}/result")
def result_endpoint(analysis_id: str, db: Session = Depends(get_db)):
    analysis = get_analysis_or_error(db, analysis_id)
    result = serialize_result(db, analysis)
    if result is None:
        raise OrchestratorError(
            "The result is not available yet.", "result_not_ready", 409,
            {"analysis_id": analysis_id, "status": analysis.status, "current_stage": analysis.stage, "error": analysis.error},
        )
    return ok(result)


@router.get("/analyses/{analysis_id}/verification")
def verification_endpoint(analysis_id: str, db: Session = Depends(get_db)):
    get_analysis_or_error(db, analysis_id)
    report = get_verification(db, analysis_id)
    if report is None:
        raise OrchestratorError("No verification report exists for this analysis yet.", "verification_not_found", 404)
    return ok(report)


@router.get("/analyses/{analysis_id}/evidence")
def evidence_endpoint(analysis_id: str, category: str | None = Query(default=None), db: Session = Depends(get_db)):
    get_analysis_or_error(db, analysis_id)
    rows = get_evidence(db, analysis_id)
    if category:
        rows = [r for r in rows if r["category"] == category]
    return ok({"items": rows, "total": len(rows)})


@router.get("/evidence/{evidence_id}")
def evidence_item(evidence_id: str, db: Session = Depends(get_db)):
    row = db.get(EvidenceRecord, evidence_id)
    if row is None:
        raise OrchestratorError("Evidence record not found.", "evidence_not_found", 404)
    return ok({
        "evidence_id": row.id, "analysis_id": row.analysis_id, "report_id": row.report_id, "check_id": row.check_id,
        "category": row.category, "method": row.method, "input_refs": row.input_refs, "expected": row.expected,
        "observed": row.observed, "tolerance": row.tolerance, "status": row.status, "reason": row.reason,
        "details": row.details, "timestamp": iso(row.created_at),
    })


@router.get("/analyses/{analysis_id}/events")
async def analysis_events(analysis_id: str, request: Request, after: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    get_analysis_or_error(db, analysis_id)
    header_last = request.headers.get("last-event-id")
    start_after = after
    if header_last and header_last.isdigit():
        start_after = max(start_after, int(header_last))

    async def generator():
        last_id = start_after
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            session = SessionLocal()
            try:
                events = events_after(session, analysis_id, last_id)
                analysis = session.get(Analysis, analysis_id)
                status = analysis.status if analysis else "failed"
            finally:
                session.close()
            for ev in events:
                last_id = ev.id
                payload = json.dumps(ev.data or {}, ensure_ascii=False, default=str)
                yield f"id: {ev.id}\nevent: {ev.event}\ndata: {payload}\n\n"
                if ev.event in ("analysis.completed", "analysis.failed", "analysis.cancelled"):
                    return
            if not events:
                if status in TERMINAL_STATUSES:
                    # Give a just-committed terminal event one more read before closing.
                    await asyncio.sleep(0.2)
                    session = SessionLocal()
                    try:
                        more = events_after(session, analysis_id, last_id)
                    finally:
                        session.close()
                    if more:
                        continue
                    return
                idle_ticks += 1
                if idle_ticks >= 60:
                    idle_ticks = 0
                    yield ": heartbeat\n\n"
                await asyncio.sleep(0.15)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
