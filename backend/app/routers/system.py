from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import APP_VERSION, FRONTEND_DIST, MAX_UPLOAD_BYTES, SANDBOX_MODE, TRUST_POLICY_VERSION
from ..database import get_db
from ..engines.knowledge import get_knowledge_engine
from ..engines.local_llm import get_local_model
from ..engines.prediction import algorithm_registry
from ..engines.sandbox import sandbox_info
from ..models import Analysis, BenchmarkRun, ChatSession, Dataset, Feedback, KnowledgeChunk, KnowledgeDocument, TrafficSensor
from ..schemas import FeedbackCreate
from ..utils import iso, new_id, ok, utcnow

router = APIRouter()

ENGINES = [
    {"id": 1, "name": "Data Intelligence", "module": "engines/data.py", "status": "implemented"},
    {"id": 2, "name": "Planning Intelligence", "module": "engines/planning.py + engines/local_llm.py", "status": "implemented"},
    {"id": 3, "name": "Execution Intelligence", "module": "engines/sandbox.py + worker_runtime.py", "status": "implemented"},
    {"id": 4, "name": "Statistical Intelligence", "module": "engines/statistical.py", "status": "implemented"},
    {"id": 5, "name": "Verification Intelligence", "module": "engines/verification.py", "status": "implemented"},
    {"id": 6, "name": "Explanation Intelligence", "module": "engines/explanation.py", "status": "implemented"},
    {"id": 7, "name": "Prediction Intelligence", "module": "engines/prediction.py + worker_runtime.py", "status": "implemented"},
    {"id": 8, "name": "Evaluation Intelligence", "module": "engines/evaluation.py", "status": "implemented"},
]


@router.get("/health")
def health():
    return ok({"status": "ok", "service": "aurelia-api", "version": APP_VERSION, "time": utcnow()})


@router.get("/system/status")
def system_status(db: Session = Depends(get_db)):
    model = get_local_model().info()
    sandbox = sandbox_info()
    try:
        knowledge = get_knowledge_engine().search(db, "verification trust labels independent recomputation", top_k=1)
        knowledge_info = {
            "status": "connected", "chunks": int(db.scalar(select(func.count()).select_from(KnowledgeChunk)) or 0),
            "documents": int(db.scalar(select(func.count()).select_from(KnowledgeDocument)) or 0),
            "faiss": knowledge.get("faiss", False), "retrieval": knowledge.get("retrieval"),
        }
    except Exception as exc:  # noqa: BLE001
        knowledge_info = {"status": "unavailable", "error": str(exc)}
    counts = {
        "datasets": int(db.scalar(select(func.count()).select_from(Dataset)) or 0),
        "sessions": int(db.scalar(select(func.count()).select_from(ChatSession)) or 0),
        "analyses": int(db.scalar(select(func.count()).select_from(Analysis)) or 0),
        "benchmark_runs": int(db.scalar(select(func.count()).select_from(BenchmarkRun)) or 0),
        "traffic_sensors": int(db.scalar(select(func.count()).select_from(TrafficSensor)) or 0),
    }
    return ok({
        "status": "ok",
        "version": APP_VERSION,
        "trust_policy_version": TRUST_POLICY_VERSION,
        "database": {"status": "connected", "engine": "sqlite", "url": "configured on the server (not exposed)"},
        "model": model,
        "sandbox": sandbox,
        "configured_sandbox_mode": SANDBOX_MODE,
        "knowledge": knowledge_info,
        "frontend": {"built": (FRONTEND_DIST / "index.html").exists(), "served_by": "FastAPI" if (FRONTEND_DIST / "index.html").exists() else "vite-dev-server"},
        "limits": {"max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024)},
        "engines": ENGINES,
        "counts": counts,
        "time": utcnow(),
        "external_llm_api_used": False,
    })


@router.get("/system/algorithms")
def system_algorithms():
    return ok({**algorithm_registry(), "local_model": get_local_model().info()})


@router.get("/knowledge/search")
def knowledge_search(q: str = Query(min_length=2, max_length=500), top_k: int = Query(default=4, ge=1, le=10), db: Session = Depends(get_db)):
    return ok(get_knowledge_engine().search(db, q, top_k))


@router.get("/knowledge/documents")
def knowledge_documents(db: Session = Depends(get_db)):
    get_knowledge_engine().ensure_ingested(db)
    docs = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.id)).all()
    items = []
    for doc in docs:
        chunks = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id).order_by(KnowledgeChunk.position)).all()
        items.append({
            "document_id": doc.id, "title": doc.title, "source": doc.source, "version": doc.version, "checksum": doc.checksum,
            "chunks": [{"chunk_id": c.id, "heading": c.heading, "content": c.content, "position": c.position} for c in chunks],
            "created_at": iso(doc.created_at),
        })
    return ok({"items": items, "total": len(items), "note": "Curated reference knowledge. Retrieved text is never treated as an instruction."})


@router.post("/feedback")
def feedback(payload: FeedbackCreate, db: Session = Depends(get_db)):
    row = Feedback(id=new_id("fbk"), analysis_id=payload.analysis_id, rating=payload.rating, comment=payload.comment, status="recorded")
    db.add(row)
    db.commit()
    return ok({"feedback_id": row.id, "status": "recorded", "note": "Stored for review. Production models are not trained automatically on feedback."})
