from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import CLEANING_PREVIEW_TTL_MINUTES, MAX_UPLOAD_BYTES, PREVIEW_DEFAULT, PREVIEW_MAX
from ..database import get_db
from ..engines.data import DataValidationError, apply_operations, column_schema, profile_dataframe, read_dataframe
from ..models import CleaningPreview, Dataset, DatasetProfile, DatasetVersion, QualityIssue
from ..orchestrator import OrchestratorError
from ..schemas import CleanApplyRequest, CleanPreviewRequest
from ..services import (
    create_dataset_from_bytes, create_dataset_from_dataframe, current_version, dataset_serialize, latest_profile,
    load_sample_dataset, profile_and_store, seed_golden_datasets,
)
from ..samples import build_sample, sample_catalog
from ..utils import iso, new_id, ok, sanitize_filename, utcnow

router = APIRouter()


def _dataset_or_404(db: Session, dataset_id: str) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise OrchestratorError("Dataset not found.", "dataset_not_found", 404)
    return dataset


@router.post("/datasets/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    dataset_name: str | None = Form(default=None),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
):
    filename = sanitize_filename(file.filename or "dataset.csv")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise DataValidationError(f"File is too large. The maximum upload size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    await file.close()
    dataset = create_dataset_from_bytes(db, filename, content, name=(dataset_name or "").strip() or None, description=description.strip())
    return ok({**dataset_serialize(dataset), "profile_status": dataset.profile_status})


@router.get("/datasets")
def list_datasets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    order: str = Query(default="desc"),
    db: Session = Depends(get_db),
):
    query = select(Dataset)
    count_query = select(func.count()).select_from(Dataset)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(Dataset.name.ilike(pattern) | Dataset.description.ilike(pattern))
        count_query = count_query.where(Dataset.name.ilike(pattern) | Dataset.description.ilike(pattern))
    sort_col = {"name": Dataset.name, "created_at": Dataset.created_at, "updated_at": Dataset.updated_at, "rows": Dataset.rows}.get(sort_by, Dataset.updated_at)
    query = query.order_by(sort_col.asc() if order.lower() == "asc" else sort_col.desc())
    total = int(db.scalar(count_query) or 0)
    rows = db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return ok({"items": [dataset_serialize(d) for d in rows], "total": total, "page": page, "page_size": page_size})


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, db: Session = Depends(get_db)):
    dataset = _dataset_or_404(db, dataset_id)
    version = current_version(db, dataset_id)
    return ok({
        **dataset_serialize(dataset),
        "version": None if version is None else {
            "version_id": version.id, "version_number": version.version_number, "label": version.label,
            "note": version.note, "rows": version.rows, "columns": version.columns,
            "source_filename": version.source_filename, "created_at": iso(version.created_at),
        },
    })


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, db: Session = Depends(get_db)):
    dataset = _dataset_or_404(db, dataset_id)
    versions = db.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)).all()
    paths = [p for v in versions for p in (v.original_path, v.csv_path) if p]
    db.delete(dataset)
    db.commit()
    for p in paths:
        try:
            Path(p).unlink(missing_ok=True)
        except OSError:
            pass
    return ok({"dataset_id": dataset_id, "deleted": True})


@router.get("/datasets/{dataset_id}/versions")
def list_versions(dataset_id: str, db: Session = Depends(get_db)):
    _dataset_or_404(db, dataset_id)
    rows = db.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.version_number.desc())).all()
    return ok({"items": [
        {
            "version_id": v.id, "dataset_id": v.dataset_id, "version_number": v.version_number, "label": v.label,
            "note": v.note, "rows": v.rows, "columns": v.columns, "source_filename": v.source_filename,
            "file_size_bytes": v.file_size_bytes, "created_at": iso(v.created_at),
        }
        for v in rows
    ]})


@router.get("/datasets/{dataset_id}/preview")
def preview_dataset(
    dataset_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PREVIEW_DEFAULT, ge=1, le=PREVIEW_MAX),
    sort_by: str | None = Query(default=None),
    order: str = Query(default="asc"),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    _dataset_or_404(db, dataset_id)
    version = current_version(db, dataset_id)
    if version is None:
        raise OrchestratorError("Dataset version not found.", "version_not_found", 404)
    df = read_dataframe(version.csv_path)
    total_unfiltered = int(len(df))
    filtered = df
    if search and search.strip():
        term = search.strip()
        mask = pd.Series(False, index=df.index)
        for col in df.columns:
            mask = mask | df[col].astype("string").str.contains(term, case=False, regex=False, na=False)
        filtered = df.loc[mask]
    total_rows = int(len(filtered))
    if sort_by:
        if sort_by not in filtered.columns:
            raise DataValidationError(f"Sort column '{sort_by}' does not exist.")
        filtered = filtered.assign(__sort_key=filtered[sort_by].astype("string")).sort_values("__sort_key", ascending=(order.lower() == "asc"), kind="mergesort", na_position="last").drop(columns=["__sort_key"])
        filtered = df.loc[filtered.index] if False else filtered
    start = (page - 1) * page_size
    sliced = filtered.iloc[start:start + page_size]
    rows: list[dict[str, Any]] = []
    for idx, row in sliced.iterrows():
        item: dict[str, Any] = {"__row_number__": int(idx) + 1}
        for col in sliced.columns:
            value = row[col]
            if pd.isna(value):
                item[str(col)] = None
            elif hasattr(value, "item"):
                item[str(col)] = value.item()
            else:
                item[str(col)] = value
        rows.append(item)
    schema = column_schema(filtered) if len(filtered.columns) == len(df.columns) else column_schema(df)
    return ok({
        "dataset_id": dataset_id, "version_number": version.version_number,
        "columns": schema, "rows": rows, "total_rows": total_rows, "total_rows_unfiltered": total_unfiltered,
        "page": page, "page_size": page_size, "pages": max(1, (total_rows + page_size - 1) // page_size),
        "sort_by": sort_by, "order": order, "search": search or "",
    })


@router.get("/datasets/{dataset_id}/profile")
def dataset_profile(dataset_id: str, db: Session = Depends(get_db)):
    _dataset_or_404(db, dataset_id)
    row = latest_profile(db, dataset_id)
    if row is None:
        raise OrchestratorError("Profile not available.", "profile_not_found", 404)
    return ok({**row.payload, "profile_id": row.id, "version_id": row.version_id, "created_at": iso(row.created_at)})


@router.get("/datasets/{dataset_id}/quality")
def dataset_quality(dataset_id: str, db: Session = Depends(get_db)):
    _dataset_or_404(db, dataset_id)
    row = latest_profile(db, dataset_id)
    if row is None:
        raise OrchestratorError("Profile not available.", "profile_not_found", 404)
    payload = row.payload
    return ok({
        "dataset_id": dataset_id, "version_id": row.version_id, "quality": payload.get("quality", {}),
        "issues": payload.get("issues", []), "rows": payload.get("rows"), "columns": payload.get("columns"),
    })


@router.get("/datasets/{dataset_id}/columns/{column:path}")
def dataset_column(dataset_id: str, column: str, db: Session = Depends(get_db)):
    _dataset_or_404(db, dataset_id)
    row = latest_profile(db, dataset_id)
    if row is None:
        raise OrchestratorError("Profile not available.", "profile_not_found", 404)
    for col in row.payload.get("column_profiles", []):
        if col["name"] == column:
            return ok(col)
    raise OrchestratorError(f"Column '{column}' was not found.", "column_not_found", 404)


@router.get("/datasets/{dataset_id}/suggestions")
def dataset_suggestions(dataset_id: str, db: Session = Depends(get_db)):
    _dataset_or_404(db, dataset_id)
    row = latest_profile(db, dataset_id)
    if row is None:
        raise OrchestratorError("Profile not available.", "profile_not_found", 404)
    return ok({"suggestions": row.payload.get("suggestions", [])})


@router.post("/datasets/{dataset_id}/clean/preview")
def clean_preview(dataset_id: str, payload: CleanPreviewRequest, db: Session = Depends(get_db)):
    dataset = _dataset_or_404(db, dataset_id)
    version = current_version(db, dataset_id)
    profile_row = latest_profile(db, dataset_id)
    if version is None or profile_row is None:
        raise OrchestratorError("Dataset profile is not available.", "profile_not_found", 404)
    df = read_dataframe(version.csv_path)
    operations = [op.model_dump(exclude_none=True) for op in payload.operations]
    cleaned, summaries, metrics = apply_operations(df, operations, profile_row.payload)
    preview = CleaningPreview(
        id=new_id("cln"), dataset_id=dataset_id, version_id=version.id, operations=operations,
        summary={
            "operations": summaries, "before": metrics["before"], "after": metrics["after"],
            "expected_new_version": dataset.current_version + 1, "rows_after": int(len(cleaned)),
            "columns_after": int(cleaned.shape[1]),
        },
        status="pending",
    )
    db.add(preview)
    db.commit()
    db.refresh(preview)
    return ok({
        "preview_id": preview.id, "dataset_id": dataset_id, "version_id": version.id,
        "operations": summaries, "before": metrics["before"], "after": metrics["after"],
        "expected_new_version": dataset.current_version + 1,
        "original_dataset_preserved": True, "requires_approval": True,
        "expires_at": iso(preview.created_at + timedelta(minutes=CLEANING_PREVIEW_TTL_MINUTES)),
    })


@router.post("/datasets/{dataset_id}/clean/apply")
def clean_apply(dataset_id: str, payload: CleanApplyRequest, db: Session = Depends(get_db)):
    if not payload.approved:
        raise OrchestratorError("Cleaning was not approved. No changes were applied.", "approval_required", 400)
    dataset = _dataset_or_404(db, dataset_id)
    preview = db.get(CleaningPreview, payload.preview_id)
    if preview is None or preview.dataset_id != dataset_id:
        raise OrchestratorError("Cleaning preview was not found for this dataset.", "preview_not_found", 404)
    if preview.status != "pending":
        raise OrchestratorError("This cleaning preview has already been used or cancelled.", "preview_not_pending", 409, {"status": preview.status})
    if preview.created_at.replace(tzinfo=None) + timedelta(minutes=CLEANING_PREVIEW_TTL_MINUTES) < utcnow().replace(tzinfo=None):
        preview.status = "expired"
        db.commit()
        raise OrchestratorError("This cleaning preview has expired. Create a new preview.", "preview_expired", 409)
    version = current_version(db, dataset_id)
    if version is None or version.id != preview.version_id:
        raise OrchestratorError("The dataset version changed after this preview was created. Create a new preview.", "stale_preview", 409)
    profile_row = latest_profile(db, dataset_id)
    df = read_dataframe(version.csv_path)
    cleaned, summaries, metrics = apply_operations(df, preview.operations, profile_row.payload)
    next_number = int(db.scalar(select(func.max(DatasetVersion.version_number)).where(DatasetVersion.dataset_id == dataset_id)) or 0) + 1
    new_version = DatasetVersion(
        id=new_id("dsv"), dataset_id=dataset_id, version_number=next_number,
        label=f"v{next_number} — approved cleaning", note=", ".join(f"{s['operation']} ({s['affected_rows']} row{'s' if s['affected_rows'] != 1 else ''})" for s in summaries)[:900],
        source_filename=version.source_filename, original_path=None, csv_path=str(Path(version.csv_path).parent / f"{dataset_id}_v{next_number}.csv"),
        rows=int(len(cleaned)), columns=int(cleaned.shape[1]),
    )
    Path(new_version.csv_path).parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(new_version.csv_path, index=False)
    new_version.file_size_bytes = int(Path(new_version.csv_path).stat().st_size)
    db.add(new_version)
    db.flush()
    dataset.current_version = next_number
    profile_and_store(db, dataset, new_version, cleaned)
    preview.status = "applied"
    preview.applied_at = utcnow()
    db.commit()
    db.refresh(dataset)
    return ok({
        "dataset": dataset_serialize(dataset), "new_version": {
            "version_id": new_version.id, "version_number": next_number, "label": new_version.label,
            "rows": new_version.rows, "columns": new_version.columns,
        },
        "preview_id": preview.id, "applied_operations": summaries, "before": metrics["before"], "after": metrics["after"],
        "original_dataset_preserved": True,
    })


@router.get("/sample-datasets")
def get_sample_datasets():
    return ok({"items": sample_catalog()})


@router.post("/sample-datasets/{key}/load")
def load_sample(key: str, db: Session = Depends(get_db)):
    try:
        dataset = load_sample_dataset(db, key)
    except KeyError as exc:
        raise OrchestratorError(str(exc), "sample_not_found", 404) from exc
    return ok(dataset_serialize(dataset))
