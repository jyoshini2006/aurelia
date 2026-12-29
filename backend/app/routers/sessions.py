from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ChatSession, Dataset
from ..orchestrator import OrchestratorError, create_session, session_messages, session_to_dict
from ..schemas import SessionCreate
from ..utils import ok

router = APIRouter()


@router.post("/sessions")
def create_session_endpoint(payload: SessionCreate, db: Session = Depends(get_db)):
    session = create_session(db, payload.title, payload.dataset_id)
    return ok(session_to_dict(db, session))


@router.get("/sessions")
def list_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    query = select(ChatSession)
    count_query = select(func.count()).select_from(ChatSession)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(ChatSession.title.ilike(pattern))
        count_query = count_query.where(ChatSession.title.ilike(pattern))
    total = int(db.scalar(count_query) or 0)
    rows = db.scalars(query.order_by(ChatSession.last_activity_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return ok({"items": [session_to_dict(db, s) for s in rows], "total": total, "page": page, "page_size": page_size})


@router.get("/sessions/{session_id}")
def get_session(session_id: str, db: Session = Depends(get_db)):
    session = db.get(ChatSession, session_id)
    if session is None:
        raise OrchestratorError("Session not found.", "session_not_found", 404)
    return ok(session_to_dict(db, session, detailed=True))


@router.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str, db: Session = Depends(get_db)):
    messages = session_messages(db, session_id)
    if messages is None:
        raise OrchestratorError("Session not found.", "session_not_found", 404)
    session = db.get(ChatSession, session_id)
    return ok({"session_id": session_id, "title": session.title if session else "", "messages": messages, "total": len(messages)})
