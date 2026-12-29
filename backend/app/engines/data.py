"""Engine 1 — Data Intelligence.

Deterministic ingestion, schema inference, profiling, quality scoring and cleaning.
Every number is computed from the actual dataset rows.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.api import types as ptypes

from ..config import MAX_COLUMNS, MAX_ROWS
from ..utils import clamp, jsonable, new_id, safe_float

CSV_ENCODINGS = ("utf-8-sig", "utf-8", "latin-1")


class DataValidationError(Exception):
    pass


def read_dataframe(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        last_error: Exception | None = None
        for encoding in CSV_ENCODINGS:
            try:
                return pd.read_csv(path, encoding=encoding, low_memory=False)
            except UnicodeDecodeError as exc:
                last_error = exc
                continue
            except Exception as exc:
                raise DataValidationError(f"Could not parse CSV file: {exc}") from exc
        raise DataValidationError(f"Could not decode CSV file: {last_error}")
    if suffix == ".xlsx":
        try:
            return pd.read_excel(path, engine="openpyxl")
        except Exception as exc:
            raise DataValidationError(f"Could not parse XLSX file: {exc}") from exc
    if suffix == ".xls":
        try:
            return pd.read_excel(path, engine="xlrd")
        except Exception as exc:
            raise DataValidationError(f"Could not parse XLS file: {exc}") from exc
    raise DataValidationError("Unsupported file format. Use CSV, XLSX or XLS.")


def validate_dataframe(df: pd.DataFrame) -> None:
    if df is None or df.empty:
        raise DataValidationError("The dataset has no data rows.")
    if df.shape[1] == 0:
        raise DataValidationError("The dataset has no columns.")
    if df.shape[0] > MAX_ROWS:
        raise DataValidationError(f"Dataset has {df.shape[0]:,} rows; the limit is {MAX_ROWS:,} rows.")
    if df.shape[1] > MAX_COLUMNS:
        raise DataValidationError(f"Dataset has {df.shape[1]} columns; the limit is {MAX_COLUMNS} columns.")
    df.columns = [str(c).strip() or f"column_{i + 1}" for i, c in enumerate(df.columns)]
    # Keep column names unique and predictable for the JSON API.
    seen: dict[str, int] = {}
    fixed: list[str] = []
    for col in df.columns:
        if col in seen:
            seen[col] += 1
            fixed.append(f"{col}_{seen[col]}")
        else:
            seen[col] = 0
            fixed.append(col)
    df.columns = fixed


def to_numeric(series: pd.Series) -> pd.Series:
    if ptypes.is_numeric_dtype(series) and not ptypes.is_bool_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = series.astype("string").str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
    return pd.to_numeric(cleaned, errors="coerce")


def to_datetime(series: pd.Series) -> pd.Series:
    try:
        return pd.to_datetime(series, errors="coerce", format="mixed")
    except (TypeError, ValueError):
        return pd.to_datetime(series, errors="coerce")


def semantic_type(series: pd.Series, name: str = "") -> str:
    if ptypes.is_bool_dtype(series):
        return "boolean"
    if ptypes.is_datetime64_any_dtype(series):
        return "datetime"
    if ptypes.is_numeric_dtype(series):
        return "numeric"
    non_null = series.dropna()
    if non_null.empty:
        return "empty"
    # Numeric-looking text: at least 95% of non-null values parse.
    numeric = to_numeric(non_null)
    if numeric.notna().mean() >= 0.95:
        # Avoid treating identifier-like labels with leading zeros as numeric.
        as_text = non_null.astype(str).str.strip()
        if not as_text.str.fullmatch(r"0\d+").any():
            return "numeric"
    lname = name.lower()
    date_hint = any(token in lname for token in ("date", "time", "day", "month", "year", "timestamp"))
    as_text = non_null.astype(str)
    looks_date = as_text.str.contains(r"[-/:]", regex=True).mean() >= 0.6
    if (date_hint and looks_date) or (looks_date and as_text.str.match(r"^\d{4}-\d{1,2}-\d{1,2}").mean() >= 0.6):
        parsed = to_datetime(non_null)
        if parsed.notna().mean() >= 0.9:
            return "datetime"
    unique = non_null.nunique()
    if unique <= max(20, int(len(non_null) * 0.05)):
        return "categorical"
    return "text"


def column_schema(df: pd.DataFrame) -> list[dict[str, Any]]:
    schema = []
    for col in df.columns:
        sem = semantic_type(df[col], str(col))
        schema.append(
            {
                "name": str(col),
                "dtype": str(df[col].dtype),
                "semantic_type": sem,
                "nullable": bool(df[col].isna().any()),
            }
        )
    return schema


def _histogram(values: pd.Series, bins: int = 12) -> dict[str, Any]:
    arr = values.dropna().to_numpy(dtype=float)
    if arr.size == 0:
        return {"bins": [], "counts": []}
    if float(np.nanmin(arr)) == float(np.nanmax(arr)):
        return {"bins": [float(arr[0]), float(arr[0])], "counts": [int(arr.size)]}
    counts, edges = np.histogram(arr, bins=min(bins, max(4, int(math.sqrt(arr.size)) * 2)))
    return {
        "bins": [round(float(e), 6) for e in edges],
        "counts": [int(c) for c in counts],
    }


def _profile_column(series: pd.Series, name: str) -> dict[str, Any]:
    sem = semantic_type(series, name)
    total = int(len(series))
    missing = int(series.isna().sum())
    non_null = series.dropna()
    unique = int(non_null.nunique()) if not non_null.empty else 0
    top = non_null.astype(str).value_counts().head(10)
    top_values = [
        {"value": str(idx)[:120], "count": int(cnt), "pct": round(100.0 * cnt / max(1, total), 3)}
        for idx, cnt in top.items()
    ]
    info: dict[str, Any] = {
        "name": str(name),
        "dtype": str(series.dtype),
        "semantic_type": sem,
        "missing_count": missing,
        "missing_pct": round(100.0 * missing / max(1, total), 3),
        "unique_count": unique,
        "unique_pct": round(100.0 * unique / max(1, total), 3),
        "top_values": top_values,
        "numeric": None,
        "datetime": None,
        "histogram": {"bins": [], "counts": []},
        "sample_values": [str(v)[:120] for v in non_null.head(5).tolist()],
        "anomalies": [],
    }
    if sem == "numeric":
        vals = to_numeric(series)
        arr = vals.dropna().astype(float)
        if not arr.empty:
            q1, q3 = float(arr.quantile(0.25)), float(arr.quantile(0.75))
            iqr = q3 - q1
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            iqr_mask = (arr < low) | (arr > high)
            median = float(arr.median())
            mad = float((arr - median).abs().median())
            if mad > 0:
                mod_z = 0.6745 * (arr - median) / mad
                mad_mask = mod_z.abs() > 3.5
            else:
                mad_mask = pd.Series(False, index=arr.index)
            info["numeric"] = {
                "count": int(arr.count()),
                "mean": float(arr.mean()),
                "median": median,
                "std": float(arr.std(ddof=1)) if arr.count() > 1 else 0.0,
                "min": float(arr.min()),
                "max": float(arr.max()),
                "sum": float(arr.sum()),
                "q1": q1,
                "q3": q3,
                "iqr": iqr,
                "lower_fence": low,
                "upper_fence": high,
                "skew": float(arr.skew()) if arr.count() > 2 else 0.0,
                "kurtosis": float(arr.kurtosis()) if arr.count() > 3 else 0.0,
                "outliers_iqr": int(iqr_mask.sum()),
                "outliers_mad": int(mad_mask.sum()),
                "zeros": int((arr == 0).sum()),
                "negative": int((arr < 0).sum()),
            }
            info["histogram"] = _histogram(arr)
            if info["numeric"]["outliers_iqr"] > 0:
                info["anomalies"].append(
                    f"{info['numeric']['outliers_iqr']} possible outliers by the 1.5 × IQR rule"
                )
        info["type_inconsistent"] = int(series.notna().sum() - vals.notna().sum())
    elif sem == "datetime":
        parsed = to_datetime(series).dropna()
        if not parsed.empty:
            info["datetime"] = {"min": parsed.min(), "max": parsed.max(), "count": int(parsed.count())}
        info["type_inconsistent"] = int(series.notna().sum() - parsed.notna().sum())
    else:
        info["type_inconsistent"] = 0
        if unique == 1 and total > 1:
            info["anomalies"].append("Column has a single constant value")
    info["role_hint"] = (
        "identifier"
        if unique >= 0.98 * max(1, len(non_null)) and sem != "numeric" and len(non_null) > 20
        else sem
    )
    return info


def _quality_components(profile: dict[str, Any], df: pd.DataFrame) -> dict[str, Any]:
    total_cells = max(1, profile["rows"] * profile["columns"])
    missing_pct = 100.0 * profile["missing_cells"] / total_cells
    duplicate_pct = 100.0 * profile["duplicate_rows"] / max(1, profile["rows"])
    numeric_cells = 0
    outlier_cells = 0
    constant_columns = 0
    type_issues = 0
    for col in profile["column_profiles"]:
        if col["numeric"] is not None:
            numeric_cells += int(col["numeric"]["count"])
            outlier_cells += int(col["numeric"]["outliers_iqr"])
        if col["unique_count"] == 1 and col["missing_count"] == 0:
            constant_columns += 1
        type_issues += int(col.get("type_inconsistent") or 0)
    outlier_pct = 100.0 * outlier_cells / max(1, numeric_cells)
    completeness = clamp(100.0 - missing_pct)
    uniqueness = clamp(100.0 - duplicate_pct)
    validity = clamp(100.0 - 2.0 * outlier_pct)
    consistency = clamp(100.0 - 8.0 * constant_columns)
    type_conformity = clamp(100.0 - 100.0 * type_issues / max(1, total_cells))
    overall = (
        0.35 * completeness
        + 0.20 * uniqueness
        + 0.20 * validity
        + 0.15 * consistency
        + 0.10 * type_conformity
    )
    return {
        "completeness": round(completeness, 2),
        "uniqueness": round(uniqueness, 2),
        "validity": round(validity, 2),
        "consistency": round(consistency, 2),
        "type_conformity": round(type_conformity, 2),
        "overall": round(clamp(overall), 2),
        "missing_pct": round(missing_pct, 4),
        "duplicate_pct": round(duplicate_pct, 4),
        "outlier_pct": round(outlier_pct, 4),
        "constant_columns": constant_columns,
    }


def _quality_issues(profile: dict[str, Any], components: dict[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    rows = max(1, profile["rows"])
    for col in profile["column_profiles"]:
        name = col["name"]
        miss = col["missing_count"]
        if miss > 0:
            pct = col["missing_pct"]
            if pct >= 20:
                severity = "high"
            elif pct >= 5:
                severity = "medium"
            else:
                severity = "low"
            if col["semantic_type"] == "numeric":
                op = {"operation": "fill_missing", "column": name, "method": "median"}
                action = "Impute missing numeric cells with the column median, or drop affected rows."
            elif col["semantic_type"] in ("categorical", "boolean"):
                op = {"operation": "fill_missing", "column": name, "method": "mode"}
                action = "Impute missing categories with the most frequent value."
            else:
                op = {"operation": "drop_missing_rows", "columns": [name]}
                action = "Review and remove rows with missing values."
            issues.append(
                {
                    "issue_id": new_id("issue"),
                    "category": "missing_values",
                    "severity": severity,
                    "column": name,
                    "affected_rows": miss,
                    "affected_pct": round(100.0 * miss / rows, 2),
                    "explanation": f"{miss:,} of {rows:,} rows ({pct:.2f}%) are empty in '{name}'.",
                    "suggested_action": action,
                    "operation": op,
                    "preview": col["sample_values"][:3],
                }
            )
        num = col.get("numeric")
        if num and num["outliers_iqr"] > 0:
            pct_rows = 100.0 * num["outliers_iqr"] / rows
            severity = "high" if pct_rows >= 10 else ("medium" if pct_rows >= 2 else "low")
            issues.append(
                {
                    "issue_id": new_id("issue"),
                    "category": "outliers",
                    "severity": severity,
                    "column": name,
                    "affected_rows": int(num["outliers_iqr"]),
                    "affected_pct": round(pct_rows, 2),
                    "explanation": (
                        f"{num['outliers_iqr']:,} values in '{name}' fall outside "
                        f"[{num['lower_fence']:.4g}, {num['upper_fence']:.4g}] using the 1.5 × IQR rule."
                    ),
                    "suggested_action": "Inspect these observations. Winsorize or remove them only with approval.",
                    "operation": {"operation": "clip_outliers", "column": name, "method": "iqr"},
                    "preview": [],
                }
            )
        if col["unique_count"] == 1 and col["missing_count"] == 0 and profile["rows"] > 1:
            issues.append(
                {
                    "issue_id": new_id("issue"),
                    "category": "consistency",
                    "severity": "low",
                    "column": name,
                    "affected_rows": profile["rows"],
                    "affected_pct": 100.0,
                    "explanation": f"'{name}' contains one constant value and adds no analytical variation.",
                    "suggested_action": "Drop the column if it is not needed for identification.",
                    "operation": {"operation": "drop_column", "column": name},
                    "preview": [],
                }
            )
    if profile["duplicate_rows"] > 0:
        pct = 100.0 * profile["duplicate_rows"] / rows
        issues.append(
            {
                "issue_id": new_id("issue"),
                "category": "duplicates",
                "severity": "high" if pct >= 10 else ("medium" if pct >= 2 else "low"),
                "column": None,
                "affected_rows": int(profile["duplicate_rows"]),
                "affected_pct": round(pct, 2),
                "explanation": f"{profile['duplicate_rows']:,} fully duplicated rows were found.",
                "suggested_action": "Remove exact duplicate rows after previewing the change.",
                "operation": {"operation": "remove_duplicates"},
                "preview": [],
            }
        )
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda item: (order.get(item["severity"], 3), -item["affected_rows"]))
    return issues


def profile_dataframe(df: pd.DataFrame, dataset_id: str = "") -> dict[str, Any]:
    validate_dataframe(df)
    rows, cols = int(df.shape[0]), int(df.shape[1])
    missing_cells = int(df.isna().sum().sum())
    duplicate_rows = int(df.duplicated().sum())
    column_profiles = [_profile_column(df[col], str(col)) for col in df.columns]

    numeric_data: dict[str, pd.Series] = {}
    for col in df.columns:
        if semantic_type(df[col], str(col)) == "numeric":
            numeric_data[str(col)] = to_numeric(df[col])
    corr_matrix = None
    corr_pairs: list[dict[str, Any]] = []
    numeric_cols = list(numeric_data.keys())
    if len(numeric_cols) >= 2:
        ndf = pd.DataFrame(numeric_data)
        corr = ndf.corr(method="pearson")
        corr_matrix = {
            "columns": numeric_cols,
            "values": [[safe_float(corr.iloc[i, j]) for j in range(len(numeric_cols))] for i in range(len(numeric_cols))],
        }
        spearman = ndf.corr(method="spearman")
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                r = safe_float(corr.iloc[i, j])
                rho = safe_float(spearman.iloc[i, j])
                if r is None:
                    continue
                corr_pairs.append(
                    {"x": numeric_cols[i], "y": numeric_cols[j], "pearson": r, "spearman": rho, "abs_r": abs(r)}
                )
        corr_pairs.sort(key=lambda p: p["abs_r"], reverse=True)

    profile: dict[str, Any] = {
        "dataset_id": dataset_id,
        "rows": rows,
        "columns": cols,
        "missing_cells": missing_cells,
        "duplicate_rows": duplicate_rows,
        "memory_bytes": int(df.memory_usage(deep=True).sum()),
        "column_profiles": column_profiles,
        "correlations": corr_matrix,
        "correlation_pairs": corr_pairs[:15],
        "numeric_columns": numeric_cols,
        "categorical_columns": [
            c["name"] for c in column_profiles if c["semantic_type"] in ("categorical", "boolean", "text")
        ],
        "datetime_columns": [c["name"] for c in column_profiles if c["semantic_type"] == "datetime"],
    }
    components = _quality_components(profile, df)
    issues = _quality_issues(profile, components)
    profile["quality"] = {
        **components,
        "band": "excellent" if components["overall"] >= 90 else ("good" if components["overall"] >= 75 else ("fair" if components["overall"] >= 55 else "poor")),
        "issue_counts": {
            "high": sum(1 for i in issues if i["severity"] == "high"),
            "medium": sum(1 for i in issues if i["severity"] == "medium"),
            "low": sum(1 for i in issues if i["severity"] == "low"),
        },
    }
    profile["issues"] = issues
    profile["suggestions"] = build_suggestions(profile)
    return jsonable(profile)


def build_suggestions(profile: dict[str, Any]) -> list[str]:
    numeric = profile.get("numeric_columns", [])
    categorical = profile.get("categorical_columns", [])
    suggestions: list[str] = []
    # Prefer readable categorical columns that are not identifier-like.
    by_name = {c["name"]: c for c in profile["column_profiles"]}
    good_cat = [c for c in categorical if by_name[c]["unique_count"] <= 50 and by_name[c]["unique_count"] >= 2]
    # Prefer a meaningful business/measure column for suggested questions.
    preferred_terms = ("sales", "revenue", "profit", "marks", "score", "salary", "price", "spend", "volume", "value", "rating", "age")
    primary_metric = None
    for term in preferred_terms:
        primary_metric = next((c for c in numeric if term in c.lower()), None)
        if primary_metric:
            break
    primary_metric = primary_metric or (numeric[0] if numeric else None)
    secondary_metrics = [c for c in numeric if c != primary_metric]
    if primary_metric:
        suggestions.append(f"What are the key statistics for {primary_metric}?")
    if good_cat and primary_metric:
        suggestions.append(f"Which {good_cat[0]} has the highest average {primary_metric}?")
        suggestions.append(f"Show total {primary_metric} by {good_cat[0]}.")
    if primary_metric and secondary_metrics:
        suggestions.append(f"Show the correlation between {primary_metric} and {secondary_metrics[0]}.")
    if any(i["category"] == "missing_values" for i in profile.get("issues", [])):
        suggestions.append("Find missing values.")
    if any(i["category"] == "outliers" for i in profile.get("issues", [])):
        suggestions.append("Identify unusual observations.")
    if len(numeric) >= 2 and len(suggestions) < 5:
        suggestions.append(f"Does {secondary_metrics[0] if secondary_metrics else numeric[1]} predict {primary_metric or numeric[0]}?")
    if len(suggestions) < 5 and primary_metric:
        suggestions.append(f"Identify unusual observations in {primary_metric}.")
    return suggestions[:5]


def _column_kind(profile: dict[str, Any], name: str) -> str | None:
    for col in profile["column_profiles"]:
        if col["name"] == name:
            return col["semantic_type"]
    return None


def _coerce_operation(df: pd.DataFrame, op: dict[str, Any], profile: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    kind = op.get("operation")
    df = df.copy()
    if kind == "fill_missing":
        column = op.get("column")
        if column not in df.columns:
            raise DataValidationError(f"Column '{column}' does not exist.")
        missing_mask = df[column].isna()
        affected = int(missing_mask.sum())
        method = (op.get("method") or "median").lower()
        before = df[column].copy()
        if method == "median":
            fill_value = to_numeric(df[column]).median()
        elif method == "mean":
            fill_value = to_numeric(df[column]).mean()
        elif method == "mode":
            modes = df[column].mode(dropna=True)
            fill_value = modes.iloc[0] if not modes.empty else None
        elif method == "value":
            fill_value = op.get("value")
        else:
            raise DataValidationError(f"Unsupported fill method '{method}'.")
        if fill_value is None or (isinstance(fill_value, float) and math.isnan(fill_value)):
            raise DataValidationError(f"Cannot compute a fill value for column '{column}'.")
        if method in ("median", "mean"):
            numeric = to_numeric(df[column])
            df[column] = numeric.fillna(float(fill_value))
        else:
            df[column] = df[column].fillna(fill_value)
        changed = [(before.iloc[i], df[column].iloc[i]) for i in np.flatnonzero(missing_mask.to_numpy())[:3]]
        return df, {
            "operation": kind,
            "column": column,
            "method": method,
            "fill_value": jsonable(fill_value),
            "affected_rows": affected,
            "description": f"Fill {affected:,} missing cells in '{column}' with {method} ({jsonable(fill_value)}).",
            "changes": [{"before": jsonable(a), "after": jsonable(b)} for a, b in changed],
        }
    if kind == "remove_duplicates":
        columns = op.get("columns") or op.get("column")
        if isinstance(columns, str):
            columns = [columns]
        if columns:
            missing = [c for c in columns if c not in df.columns]
            if missing:
                raise DataValidationError(f"Column(s) not found: {', '.join(missing)}")
        mask = df.duplicated(subset=columns, keep="first")
        affected = int(mask.sum())
        sample = df.loc[mask].head(2).to_dict(orient="records")
        df = df.loc[~mask].reset_index(drop=True)
        return df, {
            "operation": kind,
            "columns": columns,
            "affected_rows": affected,
            "description": f"Remove {affected:,} duplicated rows" + (f" using {', '.join(columns)}." if columns else " across all columns."),
            "changes": [{"removed_row": jsonable(r)} for r in sample],
        }
    if kind == "drop_column":
        column = op.get("column")
        if column not in df.columns:
            raise DataValidationError(f"Column '{column}' does not exist.")
        affected = int(len(df))
        df = df.drop(columns=[column])
        return df, {
            "operation": kind,
            "column": column,
            "affected_rows": affected,
            "description": f"Drop column '{column}' ({affected:,} cells removed).",
            "changes": [],
        }
    if kind == "clip_outliers":
        column = op.get("column")
        if column not in df.columns:
            raise DataValidationError(f"Column '{column}' does not exist.")
        if _column_kind(profile, column) != "numeric":
            raise DataValidationError(f"Column '{column}' is not numeric.")
        numeric = to_numeric(df[column])
        q1, q3 = float(numeric.quantile(0.25)), float(numeric.quantile(0.75))
        iqr = q3 - q1
        low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (numeric < low) | (numeric > high)
        affected = int(mask.sum())
        before = numeric.copy()
        df[column] = numeric.clip(lower=low, upper=high)
        changed = [(before.iloc[i], df[column].iloc[i]) for i in np.flatnonzero(mask.to_numpy())[:3]]
        return df, {
            "operation": kind,
            "column": column,
            "method": "iqr",
            "lower_fence": low,
            "upper_fence": high,
            "affected_rows": affected,
            "description": f"Winsorize {affected:,} outlier values in '{column}' to [{low:.4g}, {high:.4g}].",
            "changes": [{"before": jsonable(a), "after": jsonable(b)} for a, b in changed],
        }
    if kind == "drop_missing_rows":
        columns = op.get("columns") or op.get("column")
        if isinstance(columns, str):
            columns = [columns]
        if not columns:
            columns = list(df.columns)
        missing = [c for c in columns if c not in df.columns]
        if missing:
            raise DataValidationError(f"Column(s) not found: {', '.join(missing)}")
        mask = df[columns].isna().any(axis=1)
        affected = int(mask.sum())
        df = df.loc[~mask].reset_index(drop=True)
        return df, {
            "operation": kind,
            "columns": columns,
            "affected_rows": affected,
            "description": f"Remove {affected:,} rows with missing values in {', '.join(columns)}.",
            "changes": [],
        }
    raise DataValidationError(f"Unsupported cleaning operation '{kind}'.")


def apply_operations(df: pd.DataFrame, operations: list[dict[str, Any]], profile: dict[str, Any]) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    working = df.copy()
    summaries: list[dict[str, Any]] = []
    before = {"rows": int(len(df)), "columns": int(df.shape[1]), "missing_cells": int(df.isna().sum().sum()), "duplicate_rows": int(df.duplicated().sum())}
    for op in operations:
        working, summary = _coerce_operation(working, op, profile)
        summaries.append(summary)
    if working.empty:
        raise DataValidationError("The selected cleaning operations would remove every row.")
    if working.shape[1] == 0:
        raise DataValidationError("The selected cleaning operations would remove every column.")
    after = {"rows": int(len(working)), "columns": int(working.shape[1]), "missing_cells": int(working.isna().sum().sum()), "duplicate_rows": int(working.duplicated().sum())}
    return working, summaries, {"before": before, "after": after}
