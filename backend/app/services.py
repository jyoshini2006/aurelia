from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import delete, select

from .config import DEFAULT_OWNER, MAX_UPLOAD_BYTES, UPLOAD_DIR, VERSION_DIR
from .engines.data import DataValidationError, profile_dataframe, read_dataframe, validate_dataframe
from .models import Dataset, DatasetProfile, DatasetVersion, QualityIssue
from .samples import BENCHMARK_CASES, GOLDEN_DATASETS, PRIMARY_SAMPLE_NAME, build_sample
from .utils import new_id, sanitize_filename, utcnow

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def _store_initial_version(db, dataset: Dataset, df: pd.DataFrame, original_path: str | None, filename: str) -> DatasetVersion:
    version = DatasetVersion(
        id=new_id("dsv"), dataset_id=dataset.id, version_number=1, label="v1 — original upload",
        note="Original dataset is preserved. This immutable version is used by analyses.",
        source_filename=filename, original_path=original_path,
        csv_path=str(VERSION_DIR / f"{dataset.id}_v1.csv"), rows=int(len(df)), columns=int(df.shape[1]),
        file_size_bytes=int(Path(original_path).stat().st_size) if original_path and Path(original_path).exists() else int(df.memory_usage(deep=True).sum()),
    )
    _write_csv(df, Path(version.csv_path))
    db.add(version)
    db.flush()
    return version


def profile_and_store(db, dataset: Dataset, version: DatasetVersion, df: pd.DataFrame) -> dict[str, Any]:
    profile = profile_dataframe(df, dataset.id)
    dataset.rows = profile["rows"]
    dataset.columns = profile["columns"]
    dataset.quality_score = profile["quality"]["overall"]
    dataset.quality_status = profile["quality"]["band"]
    dataset.profile_status = "completed"
    dataset.status = "ready"
    dataset.updated_at = utcnow()
    # One active profile per dataset version.
    old_profiles = db.scalars(select(DatasetProfile).where(DatasetProfile.version_id == version.id)).all()
    for old in old_profiles:
        db.delete(old)
    db.add(
        DatasetProfile(
            id=new_id("dsp"), dataset_id=dataset.id, version_id=version.id, rows=profile["rows"], columns=profile["columns"],
            missing_cells=profile["missing_cells"], duplicate_rows=profile["duplicate_rows"],
            quality_score=profile["quality"]["overall"], payload=profile,
        )
    )
    db.execute(delete(QualityIssue).where(QualityIssue.version_id == version.id))
    for issue in profile["issues"]:
        db.add(
            QualityIssue(
                id=issue["issue_id"], dataset_id=dataset.id, version_id=version.id, category=issue["category"],
                severity=issue["severity"], column=issue.get("column"), affected_rows=issue["affected_rows"],
                explanation=issue["explanation"], suggested_action=issue["suggested_action"], payload=issue,
            )
        )
    db.flush()
    return profile


def create_dataset_from_dataframe(db, name: str, description: str, df: pd.DataFrame, fmt: str = "csv", is_sample: bool = False, filename: str | None = None) -> Dataset:
    validate_dataframe(df)
    dataset_id = new_id("ds")
    safe_name = sanitize_filename(filename or f"{name}.csv")
    dataset = Dataset(
        id=dataset_id, owner_id=DEFAULT_OWNER, name=name, description=description, format=fmt, is_sample=is_sample,
        file_size_bytes=int(df.memory_usage(deep=True).sum()), status="profiling", profile_status="pending",
        quality_status="pending", current_version=1,
    )
    db.add(dataset)
    db.flush()
    original = UPLOAD_DIR / f"{dataset_id}_{safe_name}"
    _write_csv(df, original)
    dataset.file_size_bytes = int(original.stat().st_size)
    version = _store_initial_version(db, dataset, df, str(original), safe_name)
    profile_and_store(db, dataset, version, df)
    db.commit()
    db.refresh(dataset)
    return dataset


def create_dataset_from_bytes(db, filename: str, content: bytes, name: str | None = None, description: str = "") -> Dataset:
    safe_name = sanitize_filename(filename)
    suffix = Path(safe_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise DataValidationError("Unsupported file type. Upload a CSV, XLSX or XLS file.")
    if not content:
        raise DataValidationError("The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise DataValidationError(f"File is too large. The maximum upload size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    dataset_id = new_id("ds")
    original = UPLOAD_DIR / f"{dataset_id}_{safe_name}"
    original.write_bytes(content)
    try:
        df = read_dataframe(original)
        validate_dataframe(df)
    except Exception:
        original.unlink(missing_ok=True)
        raise
    fmt = suffix.lstrip(".")
    dataset = Dataset(
        id=dataset_id, owner_id=DEFAULT_OWNER, name=name or safe_name, description=description, format=fmt,
        file_size_bytes=len(content), status="profiling", profile_status="pending", quality_status="pending", current_version=1,
    )
    db.add(dataset)
    db.flush()
    version = _store_initial_version(db, dataset, df, str(original), safe_name)
    profile_and_store(db, dataset, version, df)
    db.commit()
    db.refresh(dataset)
    return dataset


def current_version(db, dataset_id: str) -> DatasetVersion | None:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        return None
    return db.scalar(
        select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id, DatasetVersion.version_number == dataset.current_version)
    )


def get_version_by_id(db, version_id: str) -> DatasetVersion | None:
    return db.get(DatasetVersion, version_id)


def latest_profile(db, dataset_id: str, version_id: str | None = None) -> DatasetProfile | None:
    version = db.get(DatasetVersion, version_id) if version_id else current_version(db, dataset_id)
    if version is None:
        return None
    return db.scalar(select(DatasetProfile).where(DatasetProfile.version_id == version.id).order_by(DatasetProfile.created_at.desc()))


def dataset_serialize(dataset: Dataset) -> dict[str, Any]:
    return {
        "dataset_id": dataset.id, "name": dataset.name, "description": dataset.description, "format": dataset.format,
        "file_size_bytes": dataset.file_size_bytes, "rows": dataset.rows, "columns": dataset.columns,
        "status": dataset.status, "profile_status": dataset.profile_status, "quality_status": dataset.quality_status,
        "quality_score": dataset.quality_score, "current_version": dataset.current_version, "is_sample": dataset.is_sample,
        "created_at": dataset.created_at, "updated_at": dataset.updated_at,
    }


def load_sample_dataset(db, key: str) -> Dataset:
    name, desc, df, filename = build_sample(key)
    return create_dataset_from_dataframe(db, name, desc, df, fmt="csv", is_sample=True, filename=filename)


def seed_primary_sample(db) -> int:
    """Make sure a friendly, non-benchmark sample dataset exists on a fresh install."""
    existing = db.scalar(select(Dataset).where(Dataset.name == PRIMARY_SAMPLE_NAME))
    if existing is not None:
        return 0
    load_sample_dataset(db, "sales")
    return 1


def seed_golden_datasets(db) -> int:
    created = 0
    for filename, (name, desc, df) in GOLDEN_DATASETS.items():
        existing = db.scalar(select(Dataset).where(Dataset.name == name, Dataset.description == desc))
        if existing is not None:
            continue
        create_dataset_from_dataframe(db, name, desc, df.copy(), fmt="csv", is_sample=True, filename=filename)
        created += 1
    return created


def find_golden_dataset(db, filename: str) -> Dataset | None:
    name, desc, _ = GOLDEN_DATASETS[filename]
    return db.scalar(select(Dataset).where(Dataset.name == name, Dataset.description == desc))
