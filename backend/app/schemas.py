from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class AnalysisCreate(BaseModel):
    session_id: str | None = None
    dataset_id: str
    question: str = Field(min_length=3, max_length=2000)
    explain_method: bool = True
    show_code: bool = True
    verification_required: bool = True

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("Question must contain at least 3 characters.")
        return value


class PlanEditRequest(BaseModel):
    overrides: dict[str, Any] = Field(default_factory=dict)
    operations: list[dict[str, Any]] | None = None


class ClarifyRequest(BaseModel):
    question_id: str | None = None
    answer: str = Field(min_length=1, max_length=1000)


class ApproveRequest(BaseModel):
    plan_id: str
    approved: bool = True


class ExecuteRequest(BaseModel):
    plan_id: str


class CleaningOperation(BaseModel):
    operation: Literal["fill_missing", "remove_duplicates", "drop_column", "clip_outliers", "drop_missing_rows"]
    column: str | None = None
    columns: list[str] | None = None
    method: str | None = None
    value: Any = None


class CleanPreviewRequest(BaseModel):
    operations: list[CleaningOperation] = Field(min_length=1, max_length=20)


class CleanApplyRequest(BaseModel):
    preview_id: str
    approved: bool = True


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    dataset_id: str | None = None


class ForecastRequest(BaseModel):
    sensor_id: str
    horizon_minutes: Literal[15, 30, 60] = 30
    model_preference: str = "automatic"


class BenchmarkRunRequest(BaseModel):
    benchmark_name: str = Field(default="AURELIA V1", max_length=120)
    categories: list[str] | None = None
    systems: list[Literal["plain_llm", "llm_with_code", "aurelia"]] | None = None


class FeedbackCreate(BaseModel):
    analysis_id: str
    rating: Literal["helpful", "not_helpful"]
    comment: str = Field(default="", max_length=2000)


class KnowledgeSearchQuery(BaseModel):
    q: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=4, ge=1, le=10)
