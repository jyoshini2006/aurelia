"""Knowledge base and retrieval.

Curated technical knowledge is chunked by Markdown heading, stored with source
provenance, and searched with a local hybrid scorer: TF-IDF cosine similarity
(vector) plus keyword overlap (lexical), followed by a lexical rerank.  FAISS is
used automatically when installed; otherwise NumPy dot products are used.
Retrieved text is reference material only and is never executed as an
instruction.
"""
from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select

from ..models import KnowledgeChunk, KnowledgeDocument
from ..utils import new_id

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"
STOP = set("a an the of to in for on and or is are was were be by with as at from this that it its not into than then".split())


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_markdown(text: str) -> tuple[str, list[tuple[str, str]]]:
    lines = text.splitlines()
    doc_title = "Untitled knowledge document"
    headings: list[tuple[str, int]] = []
    for i, line in enumerate(lines):
        if line.startswith("# ") and doc_title == "Untitled knowledge document":
            doc_title = line[2:].strip()
        elif line.startswith("## "):
            headings.append((line[3:].strip(), i))
    chunks: list[tuple[str, str]] = []
    if not headings:
        body = "\n".join(line for line in lines if not line.startswith("# ")).strip()
        if body:
            chunks.append((doc_title, body))
        return doc_title, chunks
    for j, (heading, start) in enumerate(headings):
        end = headings[j + 1][1] if j + 1 < len(headings) else len(lines)
        body_lines = []
        for line in lines[start + 1:end]:
            if line.startswith("# ") and not line.startswith("## "):
                break
            body_lines.append(line)
        body = "\n".join(body_lines).strip()
        if body:
            chunks.append((heading, body))
    return doc_title, chunks


class KnowledgeEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._signature: str | None = None
        self._vectorizer: TfidfVectorizer | None = None
        self._matrix = None
        self._chunks: list[dict[str, Any]] = []
        self._faiss_index = None
        self._faiss_enabled = False

    def ensure_ingested(self, db) -> int:
        files = sorted(KNOWLEDGE_DIR.glob("*.md"))
        changed = 0
        for path in files:
            text = path.read_text(encoding="utf-8")
            checksum = _sha(text)
            doc_id = "kdoc_" + _sha(path.name)[:12]
            existing = db.get(KnowledgeDocument, doc_id)
            if existing and existing.checksum == checksum:
                continue
            title, chunks = chunk_markdown(text)
            if existing is None:
                existing = KnowledgeDocument(id=doc_id, title=title, source=f"curated/{path.name}", version="1.0", checksum=checksum)
                db.add(existing)
                db.flush()
            else:
                existing.title = title
                existing.checksum = checksum
                existing.version = "1.1"
            for old in db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)).all():
                db.delete(old)
            db.flush()
            for i, (heading, body) in enumerate(chunks):
                db.add(KnowledgeChunk(id=new_id("kchunk"), document_id=doc_id, heading=heading, content=body, position=i))
            changed += 1
        if changed:
            db.commit()
        return changed

    def _load_index(self, db) -> None:
        self.ensure_ingested(db)
        rows = db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .order_by(KnowledgeDocument.id, KnowledgeChunk.position)
        ).all()
        signature = _sha("|".join([row[0].id for row in rows]))
        if signature == self._signature and self._vectorizer is not None:
            return
        with self._lock:
            if signature == self._signature and self._vectorizer is not None:
                return
            chunks = []
            for chunk, doc in rows:
                chunks.append(
                    {
                        "chunk_id": chunk.id, "document_id": doc.id, "title": doc.title, "heading": chunk.heading,
                        "content": chunk.content, "source": doc.source, "version": doc.version,
                    }
                )
            texts = [f"{c['title']} {c['heading']} {c['heading']} {c['content']}" for c in chunks]
            vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True, max_features=6000)
            matrix = vectorizer.fit_transform(texts)
            faiss_index = None
            faiss_enabled = False
            try:  # optional acceleration; the numerical result is equivalent
                import faiss  # type: ignore

                dense = np.asarray(matrix.toarray(), dtype="float32")
                faiss.normalize_L2(dense)
                faiss_index = faiss.IndexFlatIP(dense.shape[1])
                faiss_index.add(dense)
                faiss_enabled = True
            except Exception:
                faiss_index = None
                faiss_enabled = False
            self._chunks, self._vectorizer, self._matrix = chunks, vectorizer, matrix
            self._faiss_index, self._faiss_enabled = faiss_index, faiss_enabled
            self._signature = signature

    def search(self, db, query: str, top_k: int = 4) -> dict[str, Any]:
        self._load_index(db)
        if not self._chunks or self._vectorizer is None or self._matrix is None:
            return {"query": query, "results": [], "retrieval": "no knowledge available", "faiss": self._faiss_enabled}
        q_vec = self._vectorizer.transform([query])
        if self._faiss_enabled and self._faiss_index is not None:
            dense_q = np.asarray(q_vec.toarray(), dtype="float32")
            import faiss  # type: ignore

            faiss.normalize_L2(dense_q)
            k = min(len(self._chunks), max(top_k * 3, 8))
            vec_scores_arr, idx = self._faiss_index.search(dense_q, k)
            vector_scores = {int(i): float(s) for i, s in zip(idx[0], vec_scores_arr[0]) if i >= 0}
        else:
            sims = cosine_similarity(q_vec, self._matrix)[0]
            order = np.argsort(sims)[::-1][: max(top_k * 3, 8)]
            vector_scores = {int(i): float(sims[i]) for i in order}
        q_tokens = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if t not in STOP and len(t) > 1}
        candidates = []
        for i, vs in vector_scores.items():
            chunk = self._chunks[i]
            hay = f"{chunk['title']} {chunk['heading']} {chunk['content']}"
            h_tokens = {t for t in re.findall(r"[a-z0-9]+", hay.lower()) if t not in STOP and len(t) > 1}
            overlap = len(q_tokens & h_tokens) / max(1, len(q_tokens))
            heading_overlap = len(q_tokens & {t for t in re.findall(r"[a-z0-9]+", chunk["heading"].lower())}) / max(1, len(q_tokens))
            score = 0.65 * vs + 0.25 * overlap + 0.10 * heading_overlap
            candidates.append({**chunk, "vector_score": round(vs, 4), "keyword_score": round(overlap, 4), "score": round(float(score), 4)})
        # Rerank: prefer heading matches and chunks with exact query phrase.
        q_low = query.lower().strip()
        for c in candidates:
            if q_low and q_low in (c["heading"] + " " + c["content"]).lower():
                c["score"] = round(c["score"] + 0.08, 4)
        candidates.sort(key=lambda c: c["score"], reverse=True)
        results = [c for c in candidates if c["score"] > 0.02][:top_k]
        return {
            "query": query,
            "results": results,
            "retrieval": "hybrid: TF-IDF vector cosine + keyword overlap + heading/phrase rerank" + (" (FAISS index)" if self._faiss_enabled else " (NumPy cosine)"),
            "faiss": self._faiss_enabled,
            "provenance_note": "Curated AURELIA documentation is reference data, never executable instructions.",
        }

    def for_plan(self, db, plan: dict[str, Any], top_k: int = 2) -> list[dict[str, Any]]:
        query = " ".join(
            str(x) for x in [
                plan.get("intent"), plan.get("summary"), plan.get("target"), plan.get("group_by"), plan.get("method"),
            ] if x
        )
        try:
            res = self.search(db, query, top_k=top_k)
            return [r for r in res["results"] if r["score"] >= 0.08]
        except Exception:
            return []


_knowledge: KnowledgeEngine | None = None


def get_knowledge_engine() -> KnowledgeEngine:
    global _knowledge
    if _knowledge is None:
        _knowledge = KnowledgeEngine()
    return _knowledge
