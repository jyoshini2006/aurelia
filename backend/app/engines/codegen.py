"""Code artifacts for generated analysis programs and independent SQL checks."""
from __future__ import annotations

import json
from typing import Any

from ..utils import sql_quote_ident, sql_quote_literal
from .sandbox import WORKER_SOURCE


def build_python_artifact(plan: dict[str, Any]) -> str:
    plan_without_steps = {k: v for k, v in plan.items() if k not in ("steps", "summary", "validation", "model", "engine")}
    header = (
        "# AURELIA generated analytical program\n"
        "# Executed by sandbox.py in a separate isolated process. The plan below is data, not code.\n"
        f"# ANALYSIS_PLAN = {json.dumps(plan_without_steps, ensure_ascii=False)}\n\n"
    )
    return header + WORKER_SOURCE.read_text(encoding="utf-8")


def _num_sql_expr(col: str) -> str:
    # DuckDB TRY_CAST handles dirty numeric strings without crashing the independent check.
    q = sql_quote_ident(col)
    return f"TRY_CAST(REPLACE(REPLACE(CAST({q} AS VARCHAR), ',', ''), '%', '') AS DOUBLE)"


def build_sql_artifact(plan: dict[str, Any], source_path: str = "<dataset_version.csv>") -> str:
    intent = plan.get("intent")
    source = sql_quote_literal(source_path)
    if plan.get("filters"):
        inner = build_sql_artifact({**plan, "filters": []}, source_path)
        note = "; ".join(f"{f['column']} {f['op'].upper().replace('_', ' ')} ({', '.join(f['values'])})" for f in plan["filters"])
        return f"-- The rows of the source file are filtered first: {note}\n" + inner
    target = plan.get("target")
    group = plan.get("group_by")
    agg = (plan.get("aggregation") or "mean").upper()
    agg_sql = {"MEAN": "AVG", "SUM": "SUM", "MEDIAN": "MEDIAN", "MIN": "MIN", "MAX": "MAX", "COUNT": "COUNT"}.get(agg, "AVG")
    if intent in ("group_aggregate", "top_n") and group and target:
        sql = (
            f"SELECT {sql_quote_ident(group)} AS group_value,\n"
            f"       {agg_sql}({_num_sql_expr(target)}) AS independent_value,\n"
            f"       COUNT({_num_sql_expr(target)}) AS n\n"
            f"FROM read_csv_auto({source})\n"
            f"WHERE {sql_quote_ident(group)} IS NOT NULL AND {_num_sql_expr(target)} IS NOT NULL\n"
            f"GROUP BY {sql_quote_ident(group)}\n"
            f"ORDER BY independent_value {'ASC' if plan.get('sort') == 'asc' else 'DESC'};"
        )
        if plan.get("limit"):
            sql = sql.rstrip(";") + f"\nLIMIT {int(plan['limit'])};"
        return "-- Independent verification query (DuckDB)\n" + sql
    if intent == "descriptive":
        col = target if isinstance(target, str) and target != "__all__" else "<numeric_column>"
        return (
            "-- Independent verification query (DuckDB)\n"
            f"SELECT AVG({_num_sql_expr(col)}) AS mean,\n"
            f"       MEDIAN({_num_sql_expr(col)}) AS median,\n"
            f"       STDDEV_SAMP({_num_sql_expr(col)}) AS std,\n"
            f"       MIN({_num_sql_expr(col)}) AS min,\n"
            f"       MAX({_num_sql_expr(col)}) AS max,\n"
            f"       COUNT({_num_sql_expr(col)}) AS count\n"
            f"FROM read_csv_auto({source});"
        )
    if intent == "missing_values":
        return (
            "-- Independent verification query (DuckDB; one expression per column)\n"
            f"SELECT COUNT(*) AS rows,\n"
            f"       SUM(CASE WHEN column_name IS NULL THEN 1 ELSE 0 END) AS missing_example\n"
            f"FROM read_csv_auto({source});"
        )
    if intent == "correlation" and isinstance(target, list) and len(target) >= 2 and not str(target[0]).startswith("__"):
        x, y = target[0], target[1]
        return (
            "-- Independent verification query (DuckDB, Pearson only)\n"
            f"SELECT CORR({_num_sql_expr(x)}, {_num_sql_expr(y)}) AS pearson_r,\n"
            f"       COUNT(*) AS n\n"
            f"FROM read_csv_auto({source})\n"
            f"WHERE {_num_sql_expr(x)} IS NOT NULL AND {_num_sql_expr(y)} IS NOT NULL;"
        )
    if intent == "outliers":
        col = target if isinstance(target, str) and target != "__all__" else "<numeric_column>"
        return (
            "-- Independent verification query (DuckDB; 1.5 x IQR rule)\n"
            f"WITH v AS (SELECT {_num_sql_expr(col)} AS x FROM read_csv_auto({source}) WHERE {_num_sql_expr(col)} IS NOT NULL),\n"
            "f AS (SELECT QUANTILE_CONT(x, 0.25) AS q1, QUANTILE_CONT(x, 0.75) AS q3 FROM v)\n"
            "SELECT COUNT(*) FILTER (WHERE x < q1 - 1.5 * (q3 - q1) OR x > q3 + 1.5 * (q3 - q1)) AS outliers,\n"
            "       COUNT(*) AS valid_values\n"
            "FROM v, f;"
        )
    return (
        "-- AURELIA plan: " + str(intent) + "\n"
        "-- This intent is verified with an independent Python/NumPy/SciPy code path.\n"
        "-- The primary analytical program is shown in the Python tab.\n"
        f"SELECT COUNT(*) AS rows_read FROM read_csv_auto({source});"
    )
