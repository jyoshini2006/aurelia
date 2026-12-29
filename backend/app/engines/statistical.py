"""Engine 4 — Statistical Intelligence.

Reusable, deterministic statistical helpers.  The Ask workflow executes its
primary calculation in the sandbox worker; this module supplies independent
SQL/NumPy/SciPy recomputation and the wider statistical test catalogue.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from ..utils import sql_quote_ident, sql_quote_literal


def num_expr(col: str) -> str:
    q = sql_quote_ident(col)
    return f"TRY_CAST(REPLACE(REPLACE(CAST({q} AS VARCHAR), ',', ''), '%', '') AS DOUBLE)"


def duck_query(csv_path: str | Path, sql: str) -> list[tuple]:
    con = duckdb.connect(database=":memory:")
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _source(csv_path: str | Path) -> str:
    return f"read_csv_auto({sql_quote_literal(str(csv_path))})"


def compare_values(primary: Any, independent: Any, atol: float = 1e-6, rtol: float = 1e-6) -> dict[str, Any]:
    p = _to_float(primary)
    i = _to_float(independent)
    if p is None or i is None:
        return {"comparable": False, "abs_diff": None, "rel_diff": None, "tolerance": {"atol": atol, "rtol": rtol}, "agrees": False}
    abs_diff = abs(p - i)
    rel_diff = abs_diff / abs(i) if abs(i) > 1e-15 else (0.0 if abs_diff == 0 else None)
    agrees = abs_diff <= atol + rtol * abs(i)
    return {"comparable": True, "abs_diff": abs_diff, "rel_diff": rel_diff, "tolerance": {"atol": atol, "rtol": rtol}, "agrees": bool(agrees), "primary": p, "independent": i}


def _to_float(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def wilson_interval(successes: int, total: int, z: float = 1.96) -> dict[str, float] | None:
    if total <= 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denom
    return {"low": max(0.0, center - margin), "high": min(1.0, center + margin)}


def read_numeric_columns(csv_path: str | Path, columns: list[str]) -> pd.DataFrame:
    df = pd.read_csv(csv_path, low_memory=False)
    out = pd.DataFrame(index=df.index)
    for col in columns:
        if col not in df.columns:
            continue
        s = df[col]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            out[col] = pd.to_numeric(s, errors="coerce")
        else:
            cleaned = s.astype("string").str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
            out[col] = pd.to_numeric(cleaned, errors="coerce")
    return out


# ---------- DuckDB independent recomputation helpers ----------
def duck_descriptive(csv_path: str | Path, col: str) -> dict[str, Any]:
    e = num_expr(col)
    rows = duck_query(
        csv_path,
        f"SELECT AVG({e}), MEDIAN({e}), STDDEV_SAMP({e}), VAR_SAMP({e}), MIN({e}), MAX({e}), SUM({e}), COUNT({e}) FROM {_source(csv_path)}",
    )
    r = rows[0]
    return {"mean": r[0], "median": r[1], "std": r[2], "var": r[3], "min": r[4], "max": r[5], "sum": r[6], "count": r[7]}


def duck_groups(csv_path: str | Path, group_col: str, target: str, agg: str) -> tuple[dict[str, float], dict[str, int]]:
    agg_sql = {"mean": "AVG", "sum": "SUM", "median": "MEDIAN", "min": "MIN", "max": "MAX", "count": "COUNT"}[agg]
    g, t = sql_quote_ident(group_col), num_expr(target)
    rows = duck_query(
        csv_path,
        f"SELECT CAST({g} AS VARCHAR) AS g, {agg_sql}({t}) AS v, COUNT({t}) AS n FROM {_source(csv_path)} "
        f"WHERE {g} IS NOT NULL AND {t} IS NOT NULL GROUP BY CAST({g} AS VARCHAR)",
    )
    values = {str(row[0]): float(row[1]) for row in rows if row[1] is not None}
    counts = {str(row[0]): int(row[2]) for row in rows}
    return values, counts


def duck_missing(csv_path: str | Path, columns: list[str]) -> dict[str, int]:
    exprs = [f"SUM(CASE WHEN {sql_quote_ident(c)} IS NULL THEN 1 ELSE 0 END)" for c in columns]
    rows = duck_query(csv_path, f"SELECT COUNT(*), {', '.join(exprs)} FROM {_source(csv_path)}")
    row = rows[0]
    result = {"__rows__": int(row[0])}
    for i, c in enumerate(columns):
        result[str(c)] = int(row[i + 1] or 0)
    return result


def duck_correlation(csv_path: str | Path, x: str, y: str) -> tuple[float | None, int]:
    ex, ey = num_expr(x), num_expr(y)
    rows = duck_query(
        csv_path,
        f"SELECT CORR({ex}, {ey}), COUNT(*) FILTER (WHERE {ex} IS NOT NULL AND {ey} IS NOT NULL) FROM {_source(csv_path)}",
    )
    return _to_float(rows[0][0]), int(rows[0][1] or 0)


def duck_iqr_outliers(csv_path: str | Path, col: str) -> tuple[int, int]:
    e = num_expr(col)
    rows = duck_query(
        csv_path,
        f"WITH v AS (SELECT {e} AS x FROM {_source(csv_path)} WHERE {e} IS NOT NULL), "
        "f AS (SELECT QUANTILE_CONT(x, 0.25) AS q1, QUANTILE_CONT(x, 0.75) AS q3 FROM v) "
        "SELECT COUNT(*) FILTER (WHERE x < q1 - 1.5 * (q3 - q1) OR x > q3 + 1.5 * (q3 - q1)), COUNT(*) FROM v, f",
    )
    return int(rows[0][0] or 0), int(rows[0][1] or 0)


def duck_mad_outliers(csv_path: str | Path, col: str) -> tuple[int, int]:
    e = num_expr(col)
    rows = duck_query(
        csv_path,
        f"WITH v AS (SELECT {e} AS x FROM {_source(csv_path)} WHERE {e} IS NOT NULL), "
        "m AS (SELECT MEDIAN(x) AS med FROM v), "
        "d AS (SELECT x, med, ABS(x - med) AS dev FROM v, m), "
        "mad AS (SELECT MEDIAN(dev) AS madv FROM d) "
        "SELECT COUNT(*) FILTER (WHERE madv > 0 AND ABS(0.6745 * (x - med) / madv) > 3.5), COUNT(*) FROM d, mad",
    )
    return int(rows[0][0] or 0), int(rows[0][1] or 0)


def duck_zscore_outliers(csv_path: str | Path, col: str) -> tuple[int, int]:
    e = num_expr(col)
    rows = duck_query(
        csv_path,
        f"WITH v AS (SELECT {e} AS x FROM {_source(csv_path)} WHERE {e} IS NOT NULL), "
        "s AS (SELECT AVG(x) AS mean, STDDEV_SAMP(x) AS sd FROM v) "
        "SELECT COUNT(*) FILTER (WHERE sd > 0 AND ABS((x - mean) / sd) > 3), COUNT(*) FROM v, s",
    )
    return int(rows[0][0] or 0), int(rows[0][1] or 0)


def ols_numpy(X: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    """Independent OLS using NumPy least squares (no statsmodels)."""
    n, p = X.shape
    Xc = np.column_stack([np.ones(n), X])
    params, *_ = np.linalg.lstsq(Xc, y, rcond=None)
    fitted = Xc @ params
    resid = y - fitted
    sse = float(np.sum(resid ** 2))
    sst = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - sse / sst if sst > 0 else 0.0
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - p - 1)
    result: dict[str, Any] = {
        "intercept": float(params[0]),
        "coefficients": [float(v) for v in params[1:]],
        "r2": float(r2),
        "adj_r2": float(adj_r2),
        "n": int(n),
        "sse": sse,
    }
    if p >= 1 and n > p + 1 and sst > 0:
        ssr = sst - sse
        f_stat = (ssr / p) / (sse / (n - p - 1)) if sse > 0 else (float("inf") if ssr > 0 else 0.0)
        result["f_stat"] = float(f_stat)
        if math.isfinite(f_stat) and f_stat >= 0:
            result["f_p"] = float(stats.f.sf(f_stat, p, n - p - 1))
    return result


def ridge_closed_form(X: np.ndarray, y: np.ndarray, alpha: float = 1.0) -> dict[str, Any]:
    n = len(y)
    x_mean = X.mean(axis=0)
    y_mean = float(y.mean())
    Xc = X - x_mean
    yc = y - y_mean
    p = X.shape[1]
    coef = np.linalg.solve(Xc.T @ Xc + alpha * np.eye(p), Xc.T @ yc)
    intercept = float(y_mean - x_mean @ coef)
    fitted = intercept + X @ coef
    sse = float(np.sum((y - fitted) ** 2))
    sst = float(np.sum((y - y_mean) ** 2))
    r2 = 1.0 - sse / sst if sst > 0 else 0.0
    return {"intercept": intercept, "coefficients": [float(v) for v in coef], "r2": float(r2), "n": int(n)}


# ---------- wider statistical catalogue (Engine 4) ----------
def paired_t_test(a: list[float], b: list[float], alpha: float = 0.05) -> dict[str, Any]:
    res = stats.ttest_rel(a, b)
    return {"test": "paired_t", "statistic": float(res.statistic), "p_value": float(res.pvalue), "n": len(a), "alpha": alpha, "significant": bool(res.pvalue < alpha)}


def wilcoxon_signed_rank(a: list[float], b: list[float], alpha: float = 0.05) -> dict[str, Any]:
    res = stats.wilcoxon(a, b)
    return {"test": "wilcoxon_signed_rank", "statistic": float(res.statistic), "p_value": float(res.pvalue), "n": len(a), "alpha": alpha, "significant": bool(res.pvalue < alpha)}


def chi_square_contingency(table: list[list[float]], alpha: float = 0.05) -> dict[str, Any]:
    arr = np.asarray(table, dtype=float)
    res = stats.chi2_contingency(arr)
    n = float(arr.sum())
    k = min(arr.shape) - 1
    cramers_v = math.sqrt(float(res.statistic) / (n * max(1, k))) if n > 0 and k > 0 else None
    return {
        "test": "chi_square", "statistic": float(res.statistic), "p_value": float(res.pvalue),
        "dof": int(res.dof), "cramers_v": cramers_v, "n": int(n), "alpha": alpha, "significant": bool(res.pvalue < alpha),
    }


def fisher_exact_test(table: list[list[float]], alpha: float = 0.05) -> dict[str, Any]:
    arr = np.asarray(table, dtype=float)
    res = stats.fisher_exact(arr)
    return {"test": "fisher_exact", "odds_ratio": float(res.statistic), "p_value": float(res.pvalue), "n": int(arr.sum()), "alpha": alpha, "significant": bool(res.pvalue < alpha)}


def welch_anova(groups: list[np.ndarray]) -> dict[str, Any]:
    """Welch's heterogeneous-variance ANOVA (independent implementation)."""
    k = len(groups)
    n_i = np.array([len(g) for g in groups], dtype=float)
    means = np.array([np.mean(g) for g in groups], dtype=float)
    vars_ = np.array([np.var(g, ddof=1) for g in groups], dtype=float)
    weights = n_i / vars_
    weighted_mean = float(np.sum(weights * means) / np.sum(weights))
    a = np.sum(weights * (means - weighted_mean) ** 2) / (k - 1)
    term = np.sum(((1 - weights / np.sum(weights)) ** 2) / (n_i - 1))
    b = 1 + (2 * (k - 2) / (k * k - 1)) * term
    f_stat = a / b if b > 0 else float("nan")
    df2 = (k * k - 1) / (3 * term) if term > 0 else float("nan")
    p_value = float(stats.f.sf(f_stat, k - 1, df2)) if math.isfinite(f_stat) and math.isfinite(df2) else None
    return {"test": "welch_anova", "statistic": float(f_stat), "df1": k - 1, "df2": float(df2), "p_value": p_value}
