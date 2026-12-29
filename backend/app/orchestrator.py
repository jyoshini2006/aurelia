"""Central state-based orchestrator for AURELIA workflows.

States: CREATED → UNDERSTANDING → PLANNING → WAITING_FOR_APPROVAL →
EXECUTING → ANALYSING → VERIFYING → EXPLAINING → COMPLETED.
Failure states: FAILED, CANCELLED, TIMED_OUT, VERIFICATION_FAILED.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import CLEANING_PREVIEW_TTL_MINUTES  # noqa: F401  (shared config import keeps env loading uniform)
from .database import SessionLocal
from .engines import codegen
from .engines.explanation import generate_explanation
from .engines.knowledge import get_knowledge_engine
from .engines.planning import get_planner
from .engines.sandbox import run_plan
from .engines import filters as row_filters
from .engines.verification import get_verification_engine
from .models import (
    Analysis, AnalysisEvent, AnalysisPlan, Artifact, ChatSession, Dataset, DatasetVersion, EvidenceRecord,
    Execution, Message, VerificationReport,
)
from .services import current_version, dataset_serialize, latest_profile
from .utils import iso, new_id, utcnow

_cancel_flags: set[str] = set()
_cancel_lock = threading.Lock()


class OrchestratorError(Exception):
    def __init__(self, message: str, code: str = "orchestrator_error", status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


# ------------------------------------------------------------------ events
def emit(db: Session, analysis_id: str, event: str, data: dict[str, Any] | None = None) -> None:
    db.add(AnalysisEvent(analysis_id=analysis_id, event=event, data=data or {}))
    db.commit()


def events_after(db: Session, analysis_id: str, last_id: int) -> list[AnalysisEvent]:
    return db.scalars(
        select(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id, AnalysisEvent.id > last_id).order_by(AnalysisEvent.id)
    ).all()


# --------------------------------------------------------------- serializers
def latest_plan_row(db: Session, analysis_id: str) -> AnalysisPlan | None:
    return db.scalar(select(AnalysisPlan).where(AnalysisPlan.analysis_id == analysis_id).order_by(AnalysisPlan.version.desc()))


def plan_to_dict(plan: AnalysisPlan) -> dict[str, Any]:
    p = dict(plan.plan or {})
    return {
        "plan_id": plan.id,
        "analysis_id": plan.analysis_id,
        "version": plan.version,
        "status": plan.status,
        "intent": p.get("intent"),
        "target": p.get("target"),
        "group_by": p.get("group_by"),
        "aggregation": p.get("aggregation"),
        "top_n": p.get("top_n"),
        "limit": p.get("limit"),
        "sort": p.get("sort"),
        "method": p.get("method"),
        "alpha": p.get("alpha"),
        "group_values": p.get("group_values"),
        "features": p.get("features"),
        "n_clusters": p.get("n_clusters"),
        "horizon": p.get("horizon"),
        "frequency": p.get("frequency"),
        "summary": p.get("summary"),
        "steps": p.get("steps", []),
        "operations": p.get("steps", []),
        "assumptions": plan.assumptions or p.get("assumptions", []),
        "limitations": p.get("limitations", []),
        "verification_methods": plan.verification_methods or p.get("verification_methods", []),
        "validation": plan.validation or p.get("validation", {}),
        "clarification_question": p.get("clarification_question"),
        "knowledge_refs": p.get("knowledge_refs", []),
        "model": p.get("model", {}),
        "engine": p.get("engine"),
        "plan": p,
        "approved_at": iso(plan.approved_at),
        "rejected_at": iso(plan.rejected_at),
        "created_at": iso(plan.created_at),
        "updated_at": iso(plan.updated_at),
    }


def analysis_to_dict(db: Session, analysis: Analysis, include_plan: bool = True, include_result: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "analysis_id": analysis.id,
        "session_id": analysis.session_id,
        "dataset_id": analysis.dataset_id,
        "version_id": analysis.version_id,
        "question": analysis.question,
        "original_question": analysis.original_question or analysis.question,
        "status": analysis.status,
        "current_stage": analysis.stage,
        "intent": analysis.intent,
        "trust_label": analysis.trust_label,
        "requires_user_action": analysis.requires_user_action,
        "clarification_question": analysis.clarification_question,
        "error": analysis.error,
        "created_at": iso(analysis.created_at),
        "updated_at": iso(analysis.updated_at),
    }
    if include_plan:
        plan = latest_plan_row(db, analysis.id)
        if plan:
            data["plan"] = plan_to_dict(plan)
    if include_result:
        data["result"] = serialize_result(db, analysis)
    return data


def _latest_execution(db: Session, analysis_id: str) -> Execution | None:
    return db.scalar(select(Execution).where(Execution.analysis_id == analysis_id).order_by(Execution.started_at.desc()))


def serialize_result(db: Session, analysis: Analysis) -> dict[str, Any] | None:
    execution = _latest_execution(db, analysis.id)
    if execution is None or execution.status not in ("completed",):
        return None
    payload = execution.payload or {}
    if "result" not in payload:
        return None
    report = db.scalar(select(VerificationReport).where(VerificationReport.analysis_id == analysis.id).order_by(VerificationReport.created_at.desc()))
    artifacts = db.scalars(select(Artifact).where(Artifact.analysis_id == analysis.id).order_by(Artifact.created_at)).all()
    result = payload.get("result", {})
    return {
        "analysis_id": analysis.id,
        "status": analysis.status,
        "trust_label": analysis.trust_label,
        "question": analysis.question,
        "intent": analysis.intent,
        "headline": result.get("headline", ""),
        "headline_label": result.get("headline_label", ""),
        "summary": result.get("summary", ""),
        "result": result,
        "explanation": payload.get("explanation") or generate_explanation(latest_plan_row(db, analysis.id).plan if latest_plan_row(db, analysis.id) else {}, result, serialize_verification(report) if report else {"trust_label": analysis.trust_label or "warning", "limitations": [], "explanation": ""}),
        "verification": serialize_verification(report) if report else None,
        "execution": {
            "execution_id": execution.id, "status": execution.status, "duration_ms": execution.duration_ms,
            "started_at": iso(execution.started_at), "finished_at": iso(execution.finished_at),
            "plan_id": execution.plan_id, "plan_version": execution.plan_version,
        },
        "artifacts": [{"artifact_id": a.id, "kind": a.kind, "name": a.name, "content": a.content} for a in artifacts],
    }


def serialize_verification(report: VerificationReport | None) -> dict[str, Any] | None:
    if report is None:
        return None
    return {
        "verification_id": report.id, "analysis_id": report.analysis_id, "execution_id": report.execution_id,
        "trust_label": report.trust_label, "summary": report.summary or {}, "checks": report.checks or [],
        "limitations": report.limitations or [], "explanation": report.explanation, "policy_version": report.policy_version,
        "created_at": iso(report.created_at), "engine": "AURELIA deterministic verification engine",
    }


def _assistant_message(db: Session, analysis_id: str) -> Message | None:
    return db.scalar(select(Message).where(Message.analysis_id == analysis_id, Message.role == "assistant").order_by(Message.created_at.desc()))


def _set_assistant_message(db: Session, analysis: Analysis, content: str, trust_label: str | None = None) -> None:
    msg = _assistant_message(db, analysis.id)
    if msg is None:
        return
    msg.content = content[:8000]
    msg.trust_label = trust_label


# --------------------------------------------------------------- sessions
def create_session(db: Session, title: str | None, dataset_id: str | None = None) -> ChatSession:
    if dataset_id and db.get(Dataset, dataset_id) is None:
        raise OrchestratorError("Dataset not found.", "dataset_not_found", 404)
    session = ChatSession(id=new_id("ses"), title=(title or "New analysis")[:200], dataset_id=dataset_id)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def session_to_dict(db: Session, session: ChatSession, detailed: bool = False) -> dict[str, Any]:
    analysis_count = db.scalar(select(func.count()).select_from(Analysis).where(Analysis.session_id == session.id)) or 0
    data: dict[str, Any] = {
        "session_id": session.id, "title": session.title, "dataset_id": session.dataset_id, "status": session.status,
        "analysis_count": int(analysis_count), "created_at": iso(session.created_at), "last_activity_at": iso(session.last_activity_at),
    }
    if detailed:
        analyses = db.scalars(select(Analysis).where(Analysis.session_id == session.id).order_by(Analysis.created_at)).all()
        data["analyses"] = [analysis_to_dict(db, a) for a in analyses]
    return data


def session_messages(db: Session, session_id: str) -> list[dict[str, Any]] | None:
    session = db.get(ChatSession, session_id)
    if session is None:
        return None
    messages = db.scalars(select(Message).where(Message.session_id == session_id).order_by(Message.created_at, Message.id)).all()
    out = []
    for msg in messages:
        item: dict[str, Any] = {
            "message_id": msg.id, "session_id": msg.session_id, "role": msg.role, "content": msg.content,
            "analysis_id": msg.analysis_id, "trust_label": msg.trust_label, "created_at": iso(msg.created_at),
        }
        if msg.analysis_id:
            analysis = db.get(Analysis, msg.analysis_id)
            if analysis:
                item["analysis"] = analysis_to_dict(db, analysis, include_plan=True, include_result=True)
        out.append(item)
    return out


# --------------------------------------------------------------- planning
def _prepare_plan(db: Session, question: str, profile: dict[str, Any], csv_path: str) -> dict[str, Any]:
    columns = [c["name"] for c in profile["column_profiles"]]
    found, cleaned, bare, refusal = row_filters.parse_filters(question, csv_path, columns)
    plan = get_planner().create_plan(cleaned, profile)
    if not refusal and bare and plan.get("intent") != "hypothesis_test":
        refusal = "You named a value in the data, but I cannot tell whether to include or exclude it. Try 'for France' or 'excluding France'."
    if refusal and plan.get("intent") != "unsupported":
        plan.update({"status": "unsupported", "intent": "unsupported", "clarification_question": refusal})
    elif found:
        text = row_filters.describe(found)
        plan["filters"] = found
        plan["summary"] = f"{plan.get('summary') or ''} Only rows where {text}.".strip()
        plan["assumptions"] = [f"Row filter: {text}."] + list(plan.get("assumptions") or [])
    try:
        plan["knowledge_refs"] = get_knowledge_engine().for_plan(db, plan, top_k=2)
    except Exception:
        plan["knowledge_refs"] = []
    return plan


def _store_plan(db: Session, analysis: Analysis, plan_data: dict[str, Any], new_version: bool = True) -> AnalysisPlan:
    if new_version:
        max_version = db.scalar(select(func.max(AnalysisPlan.version)).where(AnalysisPlan.analysis_id == analysis.id)) or 0
        version = int(max_version) + 1
    else:
        version = 1
    workflow_status = {"ready": "awaiting_approval", "needs_clarification": "needs_clarification", "unsupported": "unsupported"}.get(
        plan_data.get("status", "ready"), plan_data.get("status", "awaiting_approval")
    )
    row = AnalysisPlan(
        id=new_id("plan"), analysis_id=analysis.id, version=version, status=workflow_status,
        intent=plan_data.get("intent"), plan=plan_data, assumptions=plan_data.get("assumptions", []),
        verification_methods=plan_data.get("verification_methods", []), validation=plan_data.get("validation", {}),
    )
    db.add(row)
    db.flush()
    return row


def _apply_plan_state(db: Session, analysis: Analysis, plan_row: AnalysisPlan, plan_data: dict[str, Any], emit_events: bool = True) -> None:
    status = plan_data.get("status")
    analysis.intent = plan_data.get("intent")
    analysis.requires_user_action = False
    analysis.clarification_question = None
    analysis.error = None
    analysis.trust_label = None
    if status == "ready":
        analysis.status = "awaiting_approval"
        analysis.stage = "plan_validation"
        analysis.requires_user_action = True
        if emit_events:
            emit(db, analysis.id, "planning.completed", {"analysis_id": analysis.id, "plan_id": plan_row.id, "intent": plan_data.get("intent")})
            emit(db, analysis.id, "approval.required", {"analysis_id": analysis.id, "plan_id": plan_row.id, "summary": plan_data.get("summary")})
        _set_assistant_message(db, analysis, "Proposed analysis: " + (plan_data.get("summary") or "Review the plan and approve it to run."))
    elif status == "needs_clarification":
        analysis.status = "awaiting_clarification"
        analysis.stage = "clarification"
        analysis.requires_user_action = True
        analysis.clarification_question = plan_data.get("clarification_question")
        if emit_events:
            emit(db, analysis.id, "planning.completed", {"analysis_id": analysis.id, "plan_id": plan_row.id, "intent": plan_data.get("intent"), "needs_clarification": True})
            emit(db, analysis.id, "clarification.required", {"analysis_id": analysis.id, "question_id": plan_row.id, "question": analysis.clarification_question})
        _set_assistant_message(db, analysis, analysis.clarification_question or "I need more information to build a valid plan.")
    else:
        analysis.status = "failed"
        analysis.stage = "failed"
        analysis.error = plan_data.get("clarification_question") or "This question cannot be answered from the active dataset."
        analysis.trust_label = "cannot_answer"
        if emit_events:
            emit(db, analysis.id, "analysis.failed", {"analysis_id": analysis.id, "error": analysis.error, "trust_label": "cannot_answer"})
        _set_assistant_message(db, analysis, analysis.error, "cannot_answer")
    analysis.updated_at = utcnow()
    db.commit()


def create_analysis(db: Session, dataset_id: str, question: str, session_id: str | None = None, include_events: bool = True) -> Analysis:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise OrchestratorError("Dataset not found.", "dataset_not_found", 404)
    if dataset.status != "ready":
        raise OrchestratorError("The dataset is not ready for analysis yet.", "dataset_not_ready", 409)
    version = current_version(db, dataset_id)
    profile_row = latest_profile(db, dataset_id)
    if version is None or profile_row is None:
        raise OrchestratorError("The dataset profile is not available.", "profile_not_found", 409)
    profile = profile_row.payload
    if session_id:
        session = db.get(ChatSession, session_id)
        if session is None:
            raise OrchestratorError("Session not found.", "session_not_found", 404)
    else:
        session = ChatSession(id=new_id("ses"), title=question[:70], dataset_id=dataset_id)
        db.add(session)
        db.flush()
    analysis = Analysis(
        id=new_id("ana"), owner_id=dataset.owner_id, session_id=session.id, dataset_id=dataset_id, version_id=version.id,
        question=question, original_question=question, status="planning", stage="planning",
    )
    db.add(analysis)
    db.flush()
    analysis_id = analysis.id
    if include_events:
        emit(db, analysis_id, "analysis.started", {"analysis_id": analysis_id, "status": "planning", "dataset_id": dataset_id})
        emit(db, analysis_id, "planning.started", {"analysis_id": analysis_id, "stage": "planning"})
    plan_data = _prepare_plan(db, question, profile, version.csv_path)
    plan_row = _store_plan(db, analysis, plan_data, new_version=False)
    session.title = (session.title if session.title and session.title != "New analysis" else question[:70])
    session.last_activity_at = utcnow()
    user_msg = Message(id=new_id("msg"), session_id=session.id, role="user", content=question, analysis_id=analysis_id)
    assistant_msg = Message(id=new_id("msg"), session_id=session.id, role="assistant", content="", analysis_id=analysis_id)
    db.add_all([user_msg, assistant_msg])
    db.flush()
    _apply_plan_state(db, analysis, plan_row, plan_data, emit_events=include_events)
    db.refresh(analysis)
    return analysis


def clarify_analysis(db: Session, analysis_id: str, answer: str) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    if analysis.status != "awaiting_clarification":
        raise OrchestratorError("This analysis is not waiting for clarification.", "invalid_state", 409, {"status": analysis.status})
    profile_row = latest_profile(db, analysis.dataset_id)
    if profile_row is None:
        raise OrchestratorError("Dataset profile not found.", "profile_not_found", 409)
    # Accumulate every clarification answer so a multi-step clarification keeps earlier choices.
    previous = analysis.question if "Clarification:" in (analysis.question or "") else analysis.original_question
    combined = f"{previous} Clarification: {answer.strip()}"
    analysis.question = combined
    analysis.status = "planning"
    analysis.stage = "planning"
    analysis.updated_at = utcnow()
    emit(db, analysis.id, "planning.started", {"analysis_id": analysis.id, "stage": "planning", "clarification": True})
    plan_data = _prepare_plan(db, combined, profile_row.payload, (db.get(DatasetVersion, analysis.version_id) if analysis.version_id else current_version(db, analysis.dataset_id)).csv_path)
    plan_row = _store_plan(db, analysis, plan_data, new_version=True)
    _apply_plan_state(db, analysis, plan_row, plan_data)
    db.refresh(analysis)
    return analysis


def edit_plan(db: Session, analysis_id: str, overrides: dict[str, Any]) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    if analysis.status not in ("awaiting_approval", "awaiting_clarification"):
        raise OrchestratorError("The plan can only be edited before execution starts.", "invalid_state", 409, {"status": analysis.status})
    current = latest_plan_row(db, analysis_id)
    profile_row = latest_profile(db, analysis.dataset_id)
    if current is None or profile_row is None:
        raise OrchestratorError("Plan or dataset profile not found.", "plan_not_found", 404)
    plan_data = get_planner().rebuild_plan(current.plan, overrides, profile_row.payload)
    try:
        plan_data["knowledge_refs"] = get_knowledge_engine().for_plan(db, plan_data, top_k=2)
    except Exception:
        plan_data["knowledge_refs"] = []
    plan_row = _store_plan(db, analysis, plan_data, new_version=True)
    analysis.question = analysis.original_question or analysis.question
    _apply_plan_state(db, analysis, plan_row, plan_data)
    db.refresh(analysis)
    return analysis


def approve_plan(db: Session, analysis_id: str, plan_id: str, approved: bool) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    current = latest_plan_row(db, analysis_id)
    if current is None or current.id != plan_id:
        raise OrchestratorError("The plan has changed. Review the latest plan version before approving.", "stale_plan", 409)
    if current.status != "awaiting_approval" or analysis.status != "awaiting_approval":
        raise OrchestratorError("This plan is not awaiting approval.", "invalid_state", 409, {"status": analysis.status, "plan_status": current.status})
    if not approved:
        current.status = "rejected"
        current.rejected_at = utcnow()
        current.updated_at = utcnow()
        analysis.status = "cancelled"
        analysis.stage = "cancelled"
        analysis.requires_user_action = False
        analysis.updated_at = utcnow()
        emit(db, analysis_id, "analysis.cancelled", {"analysis_id": analysis_id, "reason": "Plan rejected by user"})
        _set_assistant_message(db, analysis, "Plan rejected. No analysis was executed.")
        db.commit()
        db.refresh(analysis)
        return analysis
    current.status = "approved"
    current.approved_at = utcnow()
    current.updated_at = utcnow()
    analysis.status = "approved"
    analysis.stage = "approved"
    analysis.requires_user_action = False
    analysis.updated_at = utcnow()
    db.commit()
    db.refresh(analysis)
    return analysis


# -------------------------------------------------------------- execution
def start_execution(db: Session, analysis_id: str, plan_id: str) -> Execution:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    current = latest_plan_row(db, analysis_id)
    if current is None or current.id != plan_id:
        raise OrchestratorError("The plan has changed. Approve the latest plan before execution.", "stale_plan", 409)
    if current.status != "approved" or current.approved_at is None:
        raise OrchestratorError("The plan must be explicitly approved before execution.", "approval_required", 409)
    if analysis.status not in ("approved",):
        raise OrchestratorError("This analysis is not in an executable state.", "invalid_state", 409, {"status": analysis.status})
    dataset = db.get(Dataset, analysis.dataset_id)
    version = db.get(DatasetVersion, analysis.version_id) if analysis.version_id else current_version(db, analysis.dataset_id)
    if dataset is None or version is None or not version.csv_path:
        raise OrchestratorError("The dataset version used by this analysis is unavailable.", "dataset_unavailable", 409)
    execution = Execution(id=new_id("exe"), analysis_id=analysis_id, plan_id=current.id, plan_version=current.version, status="running")
    db.add(execution)
    analysis.status = "executing"
    analysis.stage = "execution"
    analysis.requires_user_action = False
    analysis.updated_at = utcnow()
    db.flush()
    with _cancel_lock:
        _cancel_flags.discard(analysis_id)
    db.commit()
    emit(db, analysis_id, "execution.started", {"analysis_id": analysis_id, "execution_id": execution.id, "stage": "execution", "plan_id": current.id})
    return execution


def _is_cancelled(analysis_id: str) -> bool:
    with _cancel_lock:
        return analysis_id in _cancel_flags


def cancel_analysis(db: Session, analysis_id: str) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    if analysis.status in ("completed", "completed_with_warning", "failed", "cancelled"):
        raise OrchestratorError("This analysis has already finished and cannot be cancelled.", "invalid_state", 409, {"status": analysis.status})
    if analysis.status == "executing":
        with _cancel_lock:
            _cancel_flags.add(analysis_id)
        analysis.stage = "cancellation_requested"
        analysis.updated_at = utcnow()
        db.commit()
        db.refresh(analysis)
        return analysis
    with _cancel_lock:
        _cancel_flags.add(analysis_id)
    analysis.status = "cancelled"
    analysis.stage = "cancelled"
    analysis.requires_user_action = False
    analysis.updated_at = utcnow()
    emit(db, analysis_id, "analysis.cancelled", {"analysis_id": analysis_id, "reason": "Cancelled by user"})
    _set_assistant_message(db, analysis, "Analysis cancelled by the user.")
    db.commit()
    db.refresh(analysis)
    return analysis


def _store_verification(db: Session, analysis: Analysis, execution_id: str, report: dict[str, Any]) -> VerificationReport:
    row = VerificationReport(
        id=report["verification_id"], analysis_id=analysis.id, execution_id=execution_id, trust_label=report["trust_label"],
        summary=report["summary"], checks=report["checks"], limitations=report["limitations"],
        explanation=report["explanation"], policy_version=report["policy_version"],
    )
    db.add(row)
    for check in report["checks"]:
        ev = check.get("evidence", {})
        db.add(
            EvidenceRecord(
                id=check["evidence_id"], analysis_id=analysis.id, report_id=row.id, check_id=check["check_id"],
                category=check["category"], method=ev.get("method", "n/a"), input_refs=ev.get("input_refs", {}),
                expected=ev.get("expected", {}), observed=ev.get("observed", {}), tolerance=ev.get("tolerance", {}),
                status=check["status"], reason=check["reason"], details=ev.get("details", {}),
            )
        )
    db.flush()
    return row


def run_execution_task(analysis_id: str, execution_id: str) -> None:
    """Runs in FastAPI's background thread pool with its own database session."""
    db = SessionLocal()
    try:
        analysis = db.get(Analysis, analysis_id)
        execution = db.get(Execution, execution_id)
        if analysis is None or execution is None:
            return
        plan_row = db.get(AnalysisPlan, execution.plan_id)
        if plan_row is None:
            raise RuntimeError("Approved plan row is missing.")
        plan = dict(plan_row.plan)
        version = db.get(DatasetVersion, analysis.version_id) if analysis.version_id else current_version(db, analysis.dataset_id)
        profile_row = latest_profile(db, analysis.dataset_id, analysis.version_id)
        if version is None or profile_row is None:
            raise RuntimeError("Dataset version or profile is missing.")
        started = time.perf_counter()
        outcome = run_plan(plan, version.csv_path)
        if _is_cancelled(analysis_id):
            execution.status = "cancelled"
            execution.finished_at = utcnow()
            execution.duration_ms = int((time.perf_counter() - started) * 1000)
            analysis.status = "cancelled"
            analysis.stage = "cancelled"
            analysis.requires_user_action = False
            analysis.updated_at = utcnow()
            _set_assistant_message(db, analysis, "Analysis cancelled by the user.")
            db.commit()
            emit(db, analysis_id, "analysis.cancelled", {"analysis_id": analysis_id, "reason": "Cancelled during execution"})
            return
        emit(db, analysis_id, "execution.completed", {"analysis_id": analysis_id, "execution_id": execution.id, "status": outcome.status, "duration_ms": outcome.duration_ms})
        if outcome.status != "completed" or outcome.result is None:
            verification = get_verification_engine().verify(plan, outcome.status, None, version.csv_path, profile_row.payload, f"v{version.version_number}")
            emit(db, analysis_id, "verification.started", {"analysis_id": analysis_id, "stage": "verification"})
            report = _store_verification(db, analysis, execution.id, verification)
            for check in verification["checks"]:
                emit(db, analysis_id, "verification.check", {"analysis_id": analysis_id, "check_id": check["check_id"], "category": check["category"], "status": check["status"]})
            emit(db, analysis_id, "verification.completed", {"analysis_id": analysis_id, "trust_label": verification["trust_label"], "summary": verification["summary"]})
            execution.status = "timed_out" if outcome.status == "timed_out" else "failed"
            execution.error = outcome.error
            execution.finished_at = utcnow()
            execution.duration_ms = outcome.duration_ms
            execution.payload = {"error": outcome.error, "error_type": outcome.error_type, "verification_id": report.id}
            analysis.status = "failed"
            analysis.stage = "timed_out" if outcome.status == "timed_out" else "failed"
            analysis.error = outcome.error or "Execution failed."
            analysis.trust_label = "cannot_answer"
            analysis.requires_user_action = False
            analysis.updated_at = utcnow()
            _set_assistant_message(db, analysis, f"Cannot answer: {analysis.error}", "cannot_answer")
            db.commit()
            emit(db, analysis_id, "analysis.failed", {"analysis_id": analysis_id, "error": analysis.error, "trust_label": "cannot_answer", "execution_status": execution.status})
            return
        result = outcome.result
        emit(db, analysis_id, "verification.started", {"analysis_id": analysis_id, "stage": "verification"})
        analysis.stage = "verification"
        verification = get_verification_engine().verify(plan, "completed", result, version.csv_path, profile_row.payload, f"v{version.version_number}")
        report = _store_verification(db, analysis, execution.id, verification)
        for check in verification["checks"]:
            emit(db, analysis_id, "verification.check", {"analysis_id": analysis_id, "check_id": check["check_id"], "category": check["category"], "name": check["name"], "status": check["status"]})
        emit(db, analysis_id, "verification.completed", {"analysis_id": analysis_id, "trust_label": verification["trust_label"], "summary": verification["summary"]})
        if plan.get("intent") in ("descriptive", "correlation", "hypothesis_test", "regression", "outliers", "forecast", "clustering"):
            emit(db, analysis_id, "statistics.completed", {"analysis_id": analysis_id, "intent": plan.get("intent")})
        # Artifacts: generated Python program and independent SQL.
        python_code = codegen.build_python_artifact(plan)
        sql_code = codegen.build_sql_artifact(plan, source_path=f"<{version.source_filename} as version v{version.version_number}.csv>")
        db.add_all(
            [
                Artifact(id=new_id("art"), analysis_id=analysis_id, execution_id=execution.id, kind="python", name="analysis_worker.py", content=python_code),
                Artifact(id=new_id("art"), analysis_id=analysis_id, execution_id=execution.id, kind="sql", name="independent_verification.sql", content=sql_code),
            ]
        )
        explanation = generate_explanation(plan, result, verification)
        trust = verification["trust_label"]
        finished = utcnow()
        duration_ms = int((time.perf_counter() - started) * 1000)
        execution.status = "completed"
        execution.finished_at = finished
        execution.duration_ms = duration_ms
        execution.payload = {
            "result": result,
            "explanation": explanation,
            "verification_id": report.id,
            "trust_label": trust,
            "runtime": {"engine": outcome.runtime_engine, "version": outcome.runtime_version, "duration_ms": outcome.duration_ms, "rows_read": outcome.rows_read},
        }
        analysis.status = "completed" if trust == "verified" else "completed_with_warning"
        analysis.stage = "completed"
        analysis.trust_label = trust
        analysis.requires_user_action = False
        analysis.error = None
        analysis.updated_at = finished
        _set_assistant_message(db, analysis, result.get("summary", "Analysis completed."), trust)
        db.commit()
        emit(db, analysis_id, "explanation.completed", {"analysis_id": analysis_id, "trust_label": trust})
        emit(db, analysis_id, "analysis.completed", {"analysis_id": analysis_id, "trust_label": trust, "status": analysis.status, "execution_id": execution.id, "duration_ms": duration_ms})
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        try:
            analysis = db.get(Analysis, analysis_id)
            execution = db.get(Execution, execution_id)
            message = f"{type(exc).__name__}: {exc}"
            if execution is not None:
                execution.status = "failed"
                execution.error = message[:1000]
                execution.finished_at = utcnow()
            if analysis is not None:
                analysis.status = "failed"
                analysis.stage = "failed"
                analysis.error = message[:1000]
                analysis.trust_label = "cannot_answer"
                analysis.requires_user_action = False
                analysis.updated_at = utcnow()
                _set_assistant_message(db, analysis, f"Cannot answer: {message[:500]}", "cannot_answer")
            db.commit()
            emit(db, analysis_id, "analysis.failed", {"analysis_id": analysis_id, "error": message[:500], "trust_label": "cannot_answer"})
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _cancel_lock:
            _cancel_flags.discard(analysis_id)


# ---------------------------------------------------------- read helpers
def get_analysis_or_error(db: Session, analysis_id: str) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise OrchestratorError("Analysis not found.", "analysis_not_found", 404)
    return analysis


def get_verification(db: Session, analysis_id: str) -> dict[str, Any] | None:
    report = db.scalar(select(VerificationReport).where(VerificationReport.analysis_id == analysis_id).order_by(VerificationReport.created_at.desc()))
    return serialize_verification(report)


def get_evidence(db: Session, analysis_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(select(EvidenceRecord).where(EvidenceRecord.analysis_id == analysis_id).order_by(EvidenceRecord.created_at)).all()
    return [
        {
            "evidence_id": r.id, "analysis_id": r.analysis_id, "report_id": r.report_id, "check_id": r.check_id,
            "category": r.category, "method": r.method, "input_refs": r.input_refs, "expected": r.expected,
            "observed": r.observed, "tolerance": r.tolerance, "status": r.status, "reason": r.reason,
            "details": r.details, "timestamp": iso(r.created_at),
        }
        for r in rows
    ]


def list_recent_analyses(db: Session, limit: int = 50, verified_only: bool = False) -> list[dict[str, Any]]:
    query = select(Analysis).order_by(Analysis.created_at.desc()).limit(max(1, min(limit, 200)))
    rows = db.scalars(query).all()
    out = []
    for a in rows:
        if verified_only and a.trust_label is None:
            continue
        out.append(analysis_to_dict(db, a, include_plan=False, include_result=False))
    return out
