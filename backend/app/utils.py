from __future__ import annotations

import math
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from .config import DEFAULT_OWNER


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def jsonable(value: Any) -> Any:
    """Convert numpy / pandas / datetime values into strict JSON-safe values."""
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        v = float(value)
        return v if math.isfinite(v) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        if pd.isna(value):
            return None
        return iso(value.to_pydatetime() if isinstance(value, pd.Timestamp) else value)
    if isinstance(value, (date,)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, np.ndarray, pd.Series, pd.Index)):
        return [jsonable(v) for v in list(value)]
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def ok(data: Any = None) -> dict:
    return {"success": True, "data": jsonable(data)}


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def safe_float(value: Any) -> float | None:
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def sanitize_filename(name: str) -> str:
    name = (name or "dataset").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")
    return name[:180] or "dataset"


def sql_quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def sql_quote_literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def owner_default() -> str:
    return DEFAULT_OWNER


def fmt_num(value: Any, digits: int = 2) -> str:
    v = safe_float(value)
    if v is None:
        return "n/a"
    if abs(v - round(v)) < 1e-12:
        return f"{int(round(v)):,}"
    return f"{v:,.{digits}f}"
