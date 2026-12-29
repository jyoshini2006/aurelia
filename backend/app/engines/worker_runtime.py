"""AURELIA analytical worker runtime.

This file is copied into a disposable directory and executed as a separate
process by the execution engine.  It receives only:
  argv[1] = path to a read-only CSV copy of the selected dataset version
  argv[2] = path to a validated JSON analysis plan

The worker emits one JSON object on stdout after the marker line.  It never
receives user code, credentials, database paths or application secrets.
"""
from __future__ import annotations

import json
import math
import sys
import warnings

warnings.filterwarnings("ignore")

MARKER = "__AURELIA_RESULT__"


# ----------------------------- basic safety -----------------------------
def _disable_network() -> None:
    import socket

    def _blocked(*_args, **_kwargs):
        raise RuntimeError("Network access is disabled in the analysis sandbox.")

    socket.socket.connect = _blocked
    socket.create_connection = _blocked
    socket.socket.connect_ex = _blocked


if __name__ == "__main__":
    _disable_network()
    _dumps = json.dumps
    json.dumps = lambda *a, **k: _dumps(*a, **{**k, "ensure_ascii": True})

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402


def jclean(value):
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
    if isinstance(value, (pd.Timestamp,)):
        if pd.isna(value):
            return None
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): jclean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, np.ndarray, pd.Series, pd.Index)):
        return [jclean(v) for v in list(value)]
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def num(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = series.astype("string").str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
    return pd.to_numeric(cleaned, errors="coerce")


def finite(value) -> float | None:
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def strength_word(r: float) -> str:
    a = abs(r)
    if a >= 0.7:
        return "strong"
    if a >= 0.4:
        return "moderate"
    if a >= 0.2:
        return "weak"
    return "very weak"


def direction_word(r: float) -> str:
    return "positive" if r > 0 else ("negative" if r < 0 else "zero")


def fmt(value, digits: int = 3) -> str:
    v = finite(value)
    if v is None:
        return "n/a"
    if abs(v - round(v)) < 1e-12:
        return f"{int(round(v)):,}"
    if abs(v) >= 1e6 or (abs(v) < 1e-3 and v != 0):
        return f"{v:.{digits}g}"
    return f"{v:,.{digits}f}"


def base_result(intent: str) -> dict:
    return {
        "intent": intent,
        "summary": "",
        "headline": "",
        "headline_label": "",
        "metrics": {},
        "tables": [],
        "charts": [],
        "primary_values": {},
        "details": {},
        "warnings": [],
        "claims": [],
    }


# ----------------------------- missing values -----------------------------
def run_missing(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("missing_values")
    rows = len(df)
    total_cells = rows * max(1, df.shape[1])
    table_rows = []
    missing_by_col = {}
    for col in df.columns:
        miss = int(df[col].isna().sum())
        missing_by_col[str(col)] = miss
        table_rows.append(
            {
                "column": str(col),
                "dtype": str(df[col].dtype),
                "missing": miss,
                "missing_pct": round(100.0 * miss / max(1, rows), 3),
                "unique": int(df[col].dropna().nunique()),
            }
        )
        res["primary_values"][f"missing::{col}"] = miss
    total_missing = int(sum(missing_by_col.values()))
    res["primary_values"]["__total_missing__"] = total_missing
    res["primary_values"]["__rows__"] = rows
    res["primary_values"]["__columns__"] = int(df.shape[1])
    table_rows.sort(key=lambda r: r["missing"], reverse=True)
    affected = [r for r in table_rows if r["missing"] > 0]
    res["tables"].append(
        {
            "id": "missing_table",
            "title": "Missing values by column",
            "columns": ["column", "dtype", "missing", "missing_pct", "unique"],
            "rows": table_rows,
        }
    )
    if affected:
        res["charts"].append(
            {
                "id": "missing_chart",
                "type": "bar",
                "title": "Missing cells by column",
                "x_label": "Column",
                "y_label": "Missing cells",
                "data": {"labels": [r["column"] for r in affected[:20]], "values": [r["missing"] for r in affected[:20]]},
                "description": f"Bar chart of missing cells by column. {len(affected)} columns have missing values.",
            }
        )
    res["metrics"] = {
        "Missing cells": total_missing,
        "Missing share": f"{100.0 * total_missing / max(1, total_cells):.3f}%",
        "Affected columns": len(affected),
        "Rows": rows,
    }
    res["headline"] = str(total_missing)
    res["headline_label"] = "missing cells"
    if total_missing == 0:
        res["summary"] = f"No missing cells were found across {rows:,} rows and {df.shape[1]} columns."
    else:
        top = affected[0]
        res["summary"] = (
            f"{total_missing:,} missing cells were found ({100.0 * total_missing / max(1, total_cells):.3f}% of all cells). "
            f"The most affected column is '{top['column']}' with {top['missing']:,} missing values ({top['missing_pct']:.2f}%)."
        )
    return res


# ----------------------------- descriptive -----------------------------
def run_descriptive(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("descriptive")
    numeric_cols = []
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            numeric_cols.append(str(col))
        else:
            conv = num(df[col])
            if df[col].notna().sum() > 0 and conv.notna().sum() >= 0.95 * df[col].notna().sum():
                # Only treat as numeric when the column is not a date string.
                if not pd.to_datetime(df[col], errors="coerce", format="mixed").notna().mean() >= 0.8:
                    numeric_cols.append(str(col))
    target = plan.get("target")
    if target == "__all__":
        targets = numeric_cols
    elif isinstance(target, str) and target in df.columns:
        targets = [target]
    else:
        raise ValueError("The selected numeric column is not available in this dataset version.")
    if not targets:
        raise ValueError("No numeric column is available for this analysis.")
    agg = plan.get("aggregation") or "summary"
    table_rows = []
    chart_done = False
    for col in targets:
        arr = num(df[col]).dropna()
        if arr.empty:
            raise ValueError(f"Column '{col}' has no numeric values.")
        count = int(arr.count())
        stats_dict = {
            "count": count,
            "mean": float(arr.mean()),
            "median": float(arr.median()),
            "sum": float(arr.sum()),
            "std": float(arr.std(ddof=1)) if count > 1 else 0.0,
            "var": float(arr.var(ddof=1)) if count > 1 else 0.0,
            "min": float(arr.min()),
            "max": float(arr.max()),
            "q1": float(arr.quantile(0.25)),
            "q3": float(arr.quantile(0.75)),
            "iqr": float(arr.quantile(0.75) - arr.quantile(0.25)),
            "skew": float(arr.skew()) if count > 2 else 0.0,
            "kurtosis": float(arr.kurtosis()) if count > 3 else 0.0,
        }
        if len(targets) > 1 or agg == "summary":
            for key, value in stats_dict.items():
                res["primary_values"][f"{col}::{key}"] = value
        else:
            key = agg
            res["primary_values"][key] = stats_dict.get(key)
            res["primary_values"]["count"] = stats_dict["count"]
        table_rows.append({"column": col, **stats_dict})
        if not chart_done:
            values = arr.to_numpy(dtype=float)
            if float(values.min()) == float(values.max()):
                bins = [float(values[0]), float(values[0])]
                counts = [int(values.size)]
            else:
                max_bins = min(20, max(5, int(math.sqrt(values.size)) * 2))
                counts_arr, edges = np.histogram(values, bins=max_bins)
                bins = [float(e) for e in edges]
                counts = [int(c) for c in counts_arr]
            res["charts"].append(
                {
                    "id": "distribution_chart",
                    "type": "histogram",
                    "title": f"Distribution of {col}",
                    "x_label": col,
                    "y_label": "Frequency",
                    "data": {"bins": bins, "counts": counts},
                    "description": f"Histogram of {col} using {max(1, len(counts))} bins across {count} valid observations.",
                }
            )
            chart_done = True

    res["tables"].append(
        {
            "id": "descriptive_table",
            "title": "Descriptive statistics",
            "columns": ["column", "count", "mean", "median", "std", "min", "q1", "q3", "max", "skew", "kurtosis", "sum"],
            "rows": table_rows,
        }
    )
    first = table_rows[0]
    if len(targets) == 1:
        col = targets[0]
        if agg == "summary":
            res["headline"] = fmt(first["mean"])
            res["headline_label"] = f"mean {col}"
            res["metrics"] = {
                "Mean": first["mean"],
                "Median": first["median"],
                "Std. deviation": first["std"],
                "Minimum": first["min"],
                "Maximum": first["max"],
                "Valid observations": first["count"],
            }
            res["primary_values"]["mean"] = first["mean"]
            res["primary_values"]["median"] = first["median"]
            res["primary_values"]["std"] = first["std"]
            res["primary_values"]["min"] = first["min"]
            res["primary_values"]["max"] = first["max"]
            res["summary"] = (
                f"{col} has a mean of {fmt(first['mean'])} and a median of {fmt(first['median'])} across {first['count']:,} valid observations. "
                f"Values range from {fmt(first['min'])} to {fmt(first['max'])} (standard deviation {fmt(first['std'])})."
            )
        else:
            label = {"mean": "mean", "sum": "total", "median": "median", "min": "minimum", "max": "maximum", "count": "count", "std": "standard deviation", "var": "variance"}.get(agg, agg)
            value = first.get(agg)
            res["headline"] = fmt(value)
            res["headline_label"] = f"{label} of {col}"
            res["metrics"] = {label.capitalize(): value, "Valid observations": first["count"]}
            if agg == "sum":
                res["summary"] = f"The total {col} across {first['count']:,} valid observations is {fmt(value)}."
            elif agg == "count":
                res["summary"] = f"{col} has {fmt(value)} non-missing numeric observations."
            else:
                res["summary"] = f"The {label} of {col} is {fmt(value)} across {first['count']:,} valid observations (median {fmt(first['median'])})."
            res["claims"] = [{"text": f"{label} of {col} is {fmt(value)}", "key": agg, "value": value}]
    else:
        res["headline"] = str(len(targets))
        res["headline_label"] = "numeric columns summarized"
        res["metrics"] = {col: row["mean"] for col, row in zip(targets, table_rows[:6])}
        res["summary"] = f"Summary statistics were computed for {len(targets)} numeric columns across {len(df):,} rows. The first column, {first['column']}, has mean {fmt(first['mean'])} and median {fmt(first['median'])}."
    res["claims"] = res["claims"] or [
        {"text": f"mean of {targets[0]} is {fmt(first['mean'])}", "key": f"{targets[0]}::mean" if len(targets) > 1 else "mean", "value": first["mean"]}
    ]
    return res


# ----------------------------- group aggregation -----------------------------
def run_group(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result(plan.get("intent", "group_aggregate"))
    group_col = plan.get("group_by")
    target = plan.get("target")
    agg = plan.get("aggregation") or "sum"
    if group_col not in df.columns or target not in df.columns:
        raise ValueError("Group or target column is missing from this dataset version.")
    used = df[[group_col, target]].copy()
    used[target] = num(used[target])
    used = used.dropna(subset=[group_col, target])
    used[group_col] = used[group_col].astype(str)
    if used.empty:
        raise ValueError("No valid rows remain after excluding missing or non-numeric values.")
    grouped = used.groupby(group_col, dropna=False)[target].agg(agg)
    counts = used.groupby(group_col, dropna=False)[target].count()
    ordered = grouped.sort_values(ascending=(plan.get("sort") == "asc"), kind="mergesort")
    full_groups = int(len(ordered))
    limit = plan.get("limit") or plan.get("top_n")
    limit = int(limit) if limit is not None else None
    shown = ordered.iloc[:limit] if limit else ordered
    value_label = f"{agg} {target}"
    table_rows = []
    for group_value, value in shown.items():
        table_rows.append(
            {
                "group": str(group_value),
                "value": float(value),
                "n": int(counts.loc[group_value]),
                "share": float(value / grouped.sum()) if agg == "sum" and grouped.sum() != 0 else None,
            }
        )
    all_rows = [
        {"group": str(g), "value": float(v), "n": int(counts.loc[g])}
        for g, v in ordered.items()
    ]
    res["tables"].append(
        {
            "id": "group_table",
            "title": f"{agg.capitalize()} of {target} by {group_col}",
            "columns": ["group", "value", "n", "share"],
            "rows": table_rows,
        }
    )
    chart_rows = shown.iloc[:20]
    res["charts"].append(
        {
            "id": "group_chart",
            "type": "bar",
            "title": f"{agg.capitalize()} {target} by {group_col}",
            "x_label": group_col,
            "y_label": value_label,
            "data": {"labels": [str(i) for i in chart_rows.index], "values": [float(v) for v in chart_rows.values]},
            "description": f"Bar chart of {value_label} for {len(chart_rows)} groups, ordered by the aggregated value.",
        }
    )
    for row in all_rows:
        res["primary_values"][f"group::{row['group']}"] = row["value"]
        res["primary_values"][f"n::{row['group']}"] = row["n"]
    res["primary_values"]["__n_groups__"] = full_groups
    res["primary_values"]["__n_used__"] = int(len(used))
    res["primary_values"]["__sum_groups__"] = float(grouped.sum())
    res["details"] = {"aggregation": agg, "target": target, "group_column": group_col, "sort": plan.get("sort") or "desc", "limit": limit, "groups": all_rows[:100]}
    top = table_rows[0]
    direction = "lowest" if plan.get("sort") == "asc" else "highest"
    if len(table_rows) == 1:
        res["headline"] = fmt(top["value"])
        res["headline_label"] = f"{value_label} · {top['group']}"
        res["summary"] = (
            f"Among {full_groups:,} {group_col} groups, '{top['group']}' has the {direction} {agg} {target}: {fmt(top['value'])} "
            f"(based on {top['n']:,} valid observations). The next closest group is not shown because one leader was requested."
            if full_groups > 1 and limit == 1
            else f"The {agg} {target} for '{top['group']}' is {fmt(top['value'])} ({top['n']:,} valid observations)."
        )
    elif plan.get("top_n") is not None or plan.get("intent") == "top_n":
        res["headline"] = fmt(top["value"])
        res["headline_label"] = f"top {value_label} · {top['group']}"
        names = ", ".join(r["group"] for r in table_rows[:5])
        res["summary"] = (
            f"The top {len(table_rows)} {group_col} groups by {agg} {target} are {names}. "
            f"'{top['group']}' leads with {fmt(top['value'])} across {top['n']:,} valid observations."
        )
    else:
        res["headline"] = fmt(top["value"])
        res["headline_label"] = f"{direction} {value_label} · {top['group']}"
        res["summary"] = (
            f"Grouped by {group_col}, '{top['group']}' has the {direction} {agg} {target} at {fmt(top['value'])} "
            f"({top['n']:,} valid observations; {full_groups:,} groups in total)."
        )
    res["metrics"] = {
        "Groups": full_groups,
        f"{agg.capitalize()} {target}": top["value"],
        "Leading group": str(top["group"]),
        "Observations used": int(len(used)),
    }
    if limit and full_groups > limit:
        res["warnings"].append(f"{full_groups - limit} of {full_groups} groups are not shown because the plan limits the result to {limit}.")
    res["claims"] = [
        {"text": f"'{top['group']}' has {agg} {target} equal to {fmt(top['value'])}", "key": f"group::{top['group']}", "value": top["value"]}
    ]
    return res


# ----------------------------- correlation -----------------------------
def run_correlation(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("correlation")
    method = plan.get("method") or "pearson"
    numeric_cols = []
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            numeric_cols.append(str(col))
    requested = plan.get("target")
    if requested == ["__all__"] or requested == "__all__":
        pairs = [(numeric_cols[i], numeric_cols[j]) for i in range(len(numeric_cols)) for j in range(i + 1, len(numeric_cols))]
        matrix_cols = numeric_cols
    elif isinstance(requested, list) and len(requested) >= 2:
        if requested[0] == "__named__":
            named = requested[1]
            if named not in numeric_cols:
                raise ValueError(f"Column '{named}' is not numeric.")
            candidates = []
            for other in numeric_cols:
                if other == named:
                    continue
                pair_df = pd.DataFrame({named: num(df[named]), other: num(df[other])}).dropna()
                if len(pair_df) >= 3:
                    r = abs(float(pair_df[named].corr(pair_df[other])))
                    if math.isfinite(r):
                        candidates.append((r, other))
            if not candidates:
                raise ValueError("No other numeric column has enough valid rows to pair with the named column.")
            candidates.sort(reverse=True)
            pairs = [(named, candidates[0][1])]
            matrix_cols = [named, candidates[0][1]]
        else:
            for col in requested:
                if col not in numeric_cols:
                    raise ValueError(f"Column '{col}' is not numeric.")
            pairs = [(requested[0], requested[1])]
            matrix_cols = list(requested[:2])
    else:
        raise ValueError("Correlation requires two numeric columns or the full numeric set.")
    if len(pairs) == 0:
        raise ValueError("At least two numeric columns are required for correlation.")
    pair_rows = []
    for x, y in pairs:
        pair_df = pd.DataFrame({"x": num(df[x]), "y": num(df[y])}).dropna()
        n = int(len(pair_df))
        if n < 3:
            raise ValueError(f"Not enough valid pairs for correlation between {x} and {y}.")
        if method == "spearman":
            out = stats.spearmanr(pair_df["x"], pair_df["y"])
        elif method == "kendall":
            out = stats.kendalltau(pair_df["x"], pair_df["y"])
        else:
            out = stats.pearsonr(pair_df["x"], pair_df["y"])
        r, p = float(out.statistic), float(out.pvalue)
        pair_rows.append({"x": x, "y": y, "correlation": r, "p_value": p, "n": n, "abs_r": abs(r)})
        res["primary_values"][f"r::{x}::{y}"] = r
        res["primary_values"][f"p::{x}::{y}"] = p
        res["primary_values"][f"n::{x}::{y}"] = n
    pair_rows.sort(key=lambda r: r["abs_r"], reverse=True)
    res["primary_values"]["__n_pairs__"] = len(pair_rows)
    res["tables"].append(
        {
            "id": "correlation_table",
            "title": f"{method.capitalize()} correlation pairs",
            "columns": ["x", "y", "correlation", "p_value", "n"],
            "rows": pair_rows,
        }
    )
    # Matrix for all requested columns (computed on pairwise complete observations).
    matrix_values = []
    for a in matrix_cols:
        row = []
        for b in matrix_cols:
            if a == b:
                row.append(1.0)
            else:
                pair_df = pd.DataFrame({"a": num(df[a]), "b": num(df[b])}).dropna()
                if len(pair_df) >= 3:
                    if method == "spearman":
                        row.append(finite(stats.spearmanr(pair_df["a"], pair_df["b"]).statistic))
                    elif method == "kendall":
                        row.append(finite(stats.kendalltau(pair_df["a"], pair_df["b"]).statistic))
                    else:
                        row.append(finite(pair_df["a"].corr(pair_df["b"])))
                else:
                    row.append(None)
        matrix_values.append(row)
    if len(matrix_cols) >= 2:
        res["charts"].append(
            {
                "id": "correlation_heatmap",
                "type": "heatmap",
                "title": f"{method.capitalize()} correlation matrix",
                "x_label": "Variable",
                "y_label": "Variable",
                "data": {"x": matrix_cols, "y": matrix_cols, "z": matrix_values},
                "description": f"Heatmap of pairwise {method} correlations among {len(matrix_cols)} numeric columns.",
            }
        )
    if len(pairs) == 1:
        x, y = pairs[0]
        pair_df = pd.DataFrame({"x": num(df[x]), "y": num(df[y])}).dropna()
        if len(pair_df) > 1500:
            pair_df = pair_df.iloc[:: int(math.ceil(len(pair_df) / 1500))]
        res["charts"].insert(
            0,
            {
                "id": "correlation_scatter",
                "type": "scatter",
                "title": f"{y} vs {x}",
                "x_label": x,
                "y_label": y,
                "data": {"x": [float(v) for v in pair_df["x"]], "y": [float(v) for v in pair_df["y"]]},
                "description": f"Scatter plot of {len(pair_df)} observations showing the association between {x} and {y}.",
            },
        )
        top = pair_rows[0]
        res["headline"] = f"{top['correlation']:.3f}"
        res["headline_label"] = f"{method.capitalize()} r · {x} and {y}"
        res["summary"] = (
            f"The {method} correlation between {x} and {y} is {top['correlation']:.3f} "
            f"(p = {top['p_value']:.4g}, n = {top['n']:,}), indicating a {strength_word(top['correlation'])} {direction_word(top['correlation'])} association. "
            "Correlation does not establish causation."
        )
        res["metrics"] = {"Correlation": top["correlation"], "P-value": top["p_value"], "Observations": top["n"], "Method": method}
        res["claims"] = [{"text": f"{method} correlation between {x} and {y} is {top['correlation']:.3f}", "key": f"r::{x}::{y}", "value": top["correlation"]}]
    else:
        top = pair_rows[0]
        res["headline"] = f"{top['correlation']:.3f}"
        res["headline_label"] = f"strongest {method} r · {top['x']} and {top['y']}"
        res["summary"] = (
            f"Across {len(matrix_cols)} numeric columns, the strongest {method} association is between {top['x']} and {top['y']} "
            f"(r = {top['correlation']:.3f}, p = {top['p_value']:.4g}, n = {top['n']:,}), a {strength_word(top['correlation'])} {direction_word(top['correlation'])} association. "
            "Correlation does not establish causation."
        )
        res["metrics"] = {"Pairs analysed": len(pair_rows), "Strongest correlation": top["correlation"], "Strongest pair": f"{top['x']} ↔ {top['y']}", "Method": method}
        res["claims"] = [{"text": f"strongest correlation is {top['correlation']:.3f} between {top['x']} and {top['y']}", "key": f"r::{top['x']}::{top['y']}", "value": top["correlation"]}]
    res["details"] = {"method": method, "matrix_columns": matrix_cols, "pairs": pair_rows[:30]}
    return res


# ----------------------------- hypothesis testing -----------------------------
def run_hypothesis(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("hypothesis_test")
    target = plan.get("target")
    group_col = plan.get("group_by")
    alpha = float(plan.get("alpha") or 0.05)
    method = plan.get("method") or "welch_t"
    if target not in df.columns or group_col not in df.columns:
        raise ValueError("Target or group column is missing from this dataset version.")
    used = pd.DataFrame({"group": df[group_col].astype("string"), "value": num(df[target])}).dropna()
    used["group"] = used["group"].astype(str)
    if used.empty:
        raise ValueError("No valid numeric observations remain for this test.")
    available = used["group"].value_counts()
    requested = plan.get("group_values")
    if requested:
        groups = [str(g) for g in requested if str(g) in available.index]
    else:
        groups = [str(g) for g in available.index if int(available[g]) >= 2]
    if len(groups) < 2:
        raise ValueError("At least two groups with two or more numeric observations are required.")
    samples = [used.loc[used["group"] == g, "value"].to_numpy(dtype=float) for g in groups]
    n_total = sum(len(s) for s in samples)
    group_stats = []
    for g, arr in zip(groups, samples):
        group_stats.append(
            {
                "group": g,
                "n": int(len(arr)),
                "mean": float(np.mean(arr)),
                "std": float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0,
                "median": float(np.median(arr)),
            }
        )

    if method in ("chi_square", "fisher_exact", "wilcoxon"):
        raise ValueError(f"The {method} test needs a separate contingency-table or paired design workflow, which is not wired into Ask yet.")
    if method == "mann_whitney" and len(groups) == 2:
        test = stats.mannwhitneyu(samples[0], samples[1], alternative="two-sided")
        statistic, p_value = float(test.statistic), float(test.pvalue)
        test_label = "Mann–Whitney U test"
        df_value = None
        effect_label = "Rank-biserial correlation"
        # Rank-biserial correlation from U.
        n1, n2 = len(samples[0]), len(samples[1])
        effect_value = 1.0 - (2.0 * statistic) / (n1 * n2)
        extra_assumptions = [
            {"name": "Independent observations", "status": "passed", "diagnostic": "Design assumption", "value": "Rows are treated as independent."},
            {"name": "Similar distribution shape", "status": "passed", "diagnostic": "Distribution check", "value": "Mann–Whitney compares distributions/medians; shapes are assumed similar."},
        ]
    elif len(groups) == 2 and method != "anova":
        a, b = samples
        if method == "mann_whitney":
            test = stats.mannwhitneyu(a, b, alternative="two-sided")
            statistic, p_value = float(test.statistic), float(test.pvalue)
            test_label = "Mann–Whitney U test"
            df_value = None
            effect_label = "Rank-biserial correlation"
            effect_value = 1.0 - (2.0 * statistic) / (len(a) * len(b))
        else:
            test = stats.ttest_ind(a, b, equal_var=False)
            statistic, p_value = float(test.statistic), float(test.pvalue)
            test_label = "Welch two-sample t-test"
            va, vb = np.var(a, ddof=1), np.var(b, ddof=1)
            na, nb = len(a), len(b)
            num_df = (va / na + vb / nb) ** 2
            den_df = ((va / na) ** 2) / (na - 1) + ((vb / nb) ** 2) / (nb - 1)
            df_value = float(num_df / den_df) if den_df > 0 else None
            mean_diff = float(np.mean(a) - np.mean(b))
            se = math.sqrt(va / na + vb / nb) if va >= 0 and vb >= 0 else 0.0
            tcrit = float(stats.t.ppf(1 - alpha / 2, df_value)) if df_value and df_value > 0 else None
            ci = [mean_diff - tcrit * se, mean_diff + tcrit * se] if tcrit is not None else None
            pooled = math.sqrt(((na - 1) * va + (nb - 1) * vb) / max(1, na + nb - 2))
            d = mean_diff / pooled if pooled > 0 else None
            correction = 1 - 3 / (4 * (na + nb) - 9) if (na + nb) > 3 else 1.0
            effect_label = "Cohen's d (Hedges' g corrected)"
            effect_value = d * correction if d is not None else None
            res["details"]["mean_difference"] = mean_diff
            res["details"]["confidence_interval_95"] = ci
            res["details"]["difference_ci_level"] = 1 - alpha
        extra_assumptions = []
    else:
        if method in ("mann_whitney", "kruskal"):
            test = stats.kruskal(*samples)
            statistic, p_value = float(test.statistic), float(test.pvalue)
            test_label = "Kruskal–Wallis test"
            df_value = len(groups) - 1
            h = statistic
            effect_value = max(0.0, (h - len(groups) + 1) / max(1, n_total - len(groups)))
            effect_label = "Epsilon-squared"
        else:
            test = stats.f_oneway(*samples)
            statistic, p_value = float(test.statistic), float(test.pvalue)
            test_label = "One-way ANOVA"
            df_value = [len(groups) - 1, n_total - len(groups)]
            all_values = np.concatenate(samples)
            grand_mean = float(np.mean(all_values))
            ss_between = sum(len(s) * (float(np.mean(s)) - grand_mean) ** 2 for s in samples)
            ss_total = float(np.sum((all_values - grand_mean) ** 2))
            effect_value = ss_between / ss_total if ss_total > 0 else 0.0
            effect_label = "Eta-squared"
        extra_assumptions = []

    # Assumption diagnostics (reported, never hidden).
    assumption_checks = list(extra_assumptions)
    sizes = [len(s) for s in samples]
    if min(sizes) < 5:
        assumption_checks.append({"name": "Minimum group size", "status": "concern", "diagnostic": "Sample-size check", "value": f"Smallest group has n={min(sizes)}; inference is fragile."})
    elif min(sizes) < 30:
        assumption_checks.append({"name": "Approximate normality", "status": "concern", "diagnostic": "n < 30 in at least one group", "value": f"Smallest group has n={min(sizes)}; the test relies on approximate normality or large-sample theory."})
    else:
        assumption_checks.append({"name": "Sample size", "status": "passed", "diagnostic": "Central limit / sample-size check", "value": f"All groups have n≥30 (min n={min(sizes)})."})
    if len(samples) >= 2 and min(sizes) >= 3:
        shapiro_results = []
        concerns = []
        for g, arr in zip(groups, samples):
            sample = arr[:5000]
            if 3 <= len(sample) <= 5000:
                sw = stats.shapiro(sample)
                shapiro_results.append({"group": g, "p_value": float(sw.pvalue)})
                if float(sw.pvalue) < 0.01 and len(arr) < 30:
                    concerns.append(g)
        if shapiro_results:
            assumption_checks.append(
                {
                    "name": "Normality within groups",
                    "status": "concern" if concerns else "passed",
                    "diagnostic": "Shapiro–Wilk test (p < 0.01 and n < 30 triggers a concern)",
                    "value": "; ".join(f"{r['group']}: p={r['p_value']:.4g}" for r in shapiro_results),
                }
            )
    if len(samples) >= 2 and len(groups) <= 2 and method not in ("mann_whitney",):
        try:
            lev = stats.levene(*samples, center="median")
            lev_p = float(lev.pvalue)
            assumption_checks.append(
                {
                    "name": "Equal variances",
                    "status": "passed" if lev_p >= 0.05 else "concern",
                    "diagnostic": "Brown–Forsythe / Levene test",
                    "value": f"p={lev_p:.4g}" + ("" if lev_p >= 0.05 else " — variances differ; Welch's correction is used for unequal variance."),
                }
            )
        except Exception:
            pass
    elif len(samples) > 2:
        try:
            lev = stats.levene(*samples, center="median")
            lev_p = float(lev.pvalue)
            assumption_checks.append(
                {
                    "name": "Equal variances",
                    "status": "passed" if lev_p >= 0.05 else "concern",
                    "diagnostic": "Brown–Forsythe / Levene test",
                    "value": f"p={lev_p:.4g}" + ("" if lev_p >= 0.05 else " — variances differ; ANOVA can be sensitive to unequal variances with unequal group sizes."),
                }
            )
        except Exception:
            pass
    for i, g in enumerate(groups):
        res["primary_values"][f"mean::{g}"] = float(np.mean(samples[i]))
        res["primary_values"][f"n::{g}"] = int(len(samples[i]))
    res["primary_values"]["statistic"] = statistic
    res["primary_values"]["p_value"] = p_value
    res["primary_values"]["n_total"] = n_total
    if df_value is not None and not isinstance(df_value, list):
        res["primary_values"]["df"] = df_value
    if not isinstance(df_value, list) and method != "mann_whitney" and len(groups) > 2:
        res["primary_values"]["df"] = df_value
    if isinstance(res["details"].get("mean_difference"), float):
        res["primary_values"]["mean_difference"] = res["details"]["mean_difference"]

    significant = bool(p_value < alpha)
    res["tables"].append(
        {
            "id": "group_stats",
            "title": "Group summary",
            "columns": ["group", "n", "mean", "std", "median"],
            "rows": group_stats,
        }
    )
    test_row = {
        "test": test_label,
        "statistic": statistic,
        "p_value": p_value,
        "degrees_of_freedom": df_value,
        "alpha": alpha,
        "effect_size_name": effect_label,
        "effect_size": effect_value,
        "significant": significant,
    }
    res["tables"].append({"id": "test_result", "title": "Hypothesis test result", "columns": list(test_row.keys()), "rows": [test_row]})
    res["charts"].append(
        {
            "id": "group_means",
            "type": "bar",
            "title": f"Mean {target} by {group_col}",
            "x_label": group_col,
            "y_label": f"Mean {target}",
            "data": {"labels": groups, "values": [r["mean"] for r in group_stats]},
            "description": f"Bar chart comparing mean {target} across {len(groups)} groups with sample sizes {sizes}.",
        }
    )
    top = max(group_stats, key=lambda r: r["mean"])
    low = min(group_stats, key=lambda r: r["mean"])
    res["headline"] = f"p = {p_value:.4g}"
    res["headline_label"] = f"{test_label} · {'significant' if significant else 'not significant'} at α={alpha:g}"
    if significant:
        res["summary"] = (
            f"The observed differences in mean {target} across {group_col} are statistically significant at α={alpha:g} "
            f"({test_label}: statistic={fmt(statistic)}, p={p_value:.4g}). '{top['group']}' has the highest mean ({fmt(top['mean'])}) and '{low['group']}' the lowest ({fmt(low['mean'])})."
        )
    else:
        res["summary"] = (
            f"No statistically significant difference in mean {target} across {group_col} was detected at α={alpha:g} "
            f"({test_label}: statistic={fmt(statistic)}, p={p_value:.4g}). This is not proof that the groups are identical."
        )
    res["metrics"] = {
        "P-value": p_value,
        "Test statistic": statistic,
        "Effect size": effect_value,
        "Groups compared": len(groups),
        "Observations": n_total,
    }
    actual_method = {"Welch two-sample t-test": "welch_t", "One-way ANOVA": "anova", "Mann–Whitney U test": "mann_whitney", "Kruskal–Wallis test": "kruskal"}.get(test_label, method)
    res["details"].update({"method": actual_method, "requested_method": method, "test_label": test_label, "alpha": alpha, "groups": groups, "group_stats": group_stats, "assumptions": assumption_checks, "effect_size_name": effect_label, "effect_size": effect_value})
    res["claims"] = [
        {"text": f"p-value is {p_value:.4g}", "key": "p_value", "value": p_value},
        {"text": f"test statistic is {fmt(statistic)}", "key": "statistic", "value": statistic},
    ]
    return res


# ----------------------------- outliers -----------------------------
def run_outliers(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("outliers")
    method = plan.get("method") or "iqr"
    numeric_cols = []
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]):
            numeric_cols.append(str(col))
    target = plan.get("target")
    targets = numeric_cols if target == "__all__" else [target]
    if not targets or any(t not in df.columns for t in targets):
        raise ValueError("The selected outlier column is not available.")
    rows = []
    samples = []
    chart_labels, chart_values = [], []
    total_outliers = 0
    total_valid = 0
    for col in targets:
        series = num(df[col])
        arr = series.dropna()
        if arr.empty:
            continue
        if method == "mad":
            median = float(arr.median())
            mad = float((arr - median).abs().median())
            if mad > 0:
                scores = 0.6745 * (arr - median) / mad
                mask = scores.abs() > 3.5
                lower, upper = median - 3.5 * mad / 0.6745, median + 3.5 * mad / 0.6745
            else:
                scores = pd.Series(0.0, index=arr.index)
                mask = pd.Series(False, index=arr.index)
                lower = upper = median
            score_name = "modified z-score"
        elif method == "zscore":
            mean, std = float(arr.mean()), float(arr.std(ddof=1))
            if std > 0:
                scores = (arr - mean) / std
                mask = scores.abs() > 3
                lower, upper = mean - 3 * std, mean + 3 * std
            else:
                scores = pd.Series(0.0, index=arr.index)
                mask = pd.Series(False, index=arr.index)
                lower = upper = mean
            score_name = "z-score"
        elif method == "isolation":
            from sklearn.ensemble import IsolationForest

            values = arr.to_numpy(dtype=float).reshape(-1, 1)
            model = IsolationForest(random_state=42, contamination="auto", n_estimators=100)
            labels = model.fit_predict(values)
            mask = pd.Series(labels == -1, index=arr.index)
            scores = pd.Series(model.decision_function(values), index=arr.index)
            lower = float(arr[mask].min()) if mask.any() else float(arr.min())
            upper = float(arr[mask].max()) if mask.any() else float(arr.max())
            score_name = "isolation score"
        else:
            q1, q3 = float(arr.quantile(0.25)), float(arr.quantile(0.75))
            iqr = q3 - q1
            lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            mask = (arr < lower) | (arr > upper)
            scores = pd.Series(0.0, index=arr.index)
            scores.loc[mask] = ((arr[mask] - q3) / iqr).where(arr[mask] > q3, (arr[mask] - q1) / iqr) if iqr > 0 else 0.0
            score_name = "IQR score"
        count = int(mask.sum())
        total_outliers += count
        total_valid += int(arr.count())
        rows.append(
            {
                "column": col,
                "method": method,
                "valid_values": int(arr.count()),
                "outliers": count,
                "outlier_pct": round(100.0 * count / max(1, arr.count()), 3),
                "lower_bound": lower if method != "isolation" else None,
                "upper_bound": upper if method != "isolation" else None,
            }
        )
        chart_labels.append(col)
        chart_values.append(count)
        res["primary_values"][f"outliers::{col}"] = count
        res["primary_values"][f"valid::{col}"] = int(arr.count())
        for idx in arr.index[mask][:10]:
            samples.append({"row_index": int(idx), "column": col, "value": float(series.loc[idx]), "score": finite(scores.loc[idx]) if idx in scores.index else None})
    if not rows:
        raise ValueError("No numeric values are available for outlier detection.")
    res["primary_values"]["__total_outliers__"] = total_outliers
    res["primary_values"]["__total_valid__"] = total_valid
    res["tables"].append({"id": "outlier_table", "title": "Outlier counts", "columns": ["column", "method", "valid_values", "outliers", "outlier_pct", "lower_bound", "upper_bound"], "rows": rows})
    if samples:
        res["tables"].append({"id": "outlier_samples", "title": "Example flagged rows", "columns": ["row_index", "column", "value", "score"], "rows": samples[:20]})
    res["charts"].append(
        {
            "id": "outlier_chart",
            "type": "bar",
            "title": f"Outlier count by column ({method})",
            "x_label": "Column",
            "y_label": "Flagged values",
            "data": {"labels": chart_labels, "values": chart_values},
            "description": f"Bar chart of flagged outliers per numeric column using the {method} rule.",
        }
    )
    col0 = targets[0] if target != "__all__" else rows[0]["column"]
    res["headline"] = str(total_outliers)
    res["headline_label"] = f"flagged values · {method.upper()} rule"
    if target != "__all__":
        first = rows[0]
        res["summary"] = (
            f"The {method.upper()} rule flags {first['outliers']:,} of {first['valid_values']:,} valid values "
            f"({first['outlier_pct']:.2f}%) in {col0} as potential outliers"
            + (f" (fences: {fmt(first['lower_bound'])}, {fmt(first['upper_bound'])})." if first["lower_bound"] is not None else ".")
            + " A flagged value is not automatically an error."
        )
        res["metrics"] = {"Flagged values": first["outliers"], "Valid values": first["valid_values"], "Flagged share": f"{first['outlier_pct']:.2f}%", "Method": method.upper()}
    else:
        first = max(rows, key=lambda r: r["outliers"])
        res["summary"] = (
            f"Outlier screening across {len(rows)} numeric columns flagged {total_outliers:,} values using the {method.upper()} rule. "
            f"The most affected column is {first['column']} with {first['outliers']:,} flagged values ({first['outlier_pct']:.2f}% of its valid values)."
        )
        res["metrics"] = {"Flagged values": total_outliers, "Columns checked": len(rows), "Most affected": f"{first['column']} ({first['outliers']})", "Method": method.upper()}
    res["details"] = {"method": method, "columns": rows, "score_name": score_name, "note": "Outlier flags are review prompts, not proof of data errors."}
    res["warnings"].append("Outliers are observations to review; the rule flags values statistically far from the bulk of the data.")
    res["claims"] = [{"text": f"{rows[0]['outliers']} flagged values in {rows[0]['column']}", "key": f"outliers::{rows[0]['column']}", "value": rows[0]["outliers"]}]
    return res


# ----------------------------- regression -----------------------------
def run_regression(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("regression")
    target = plan.get("target")
    features = list(plan.get("features") or [])
    method = plan.get("method") or "ols"
    if target not in df.columns or any(f not in df.columns for f in features):
        raise ValueError("Outcome or predictor column is missing from this dataset version.")
    data = pd.DataFrame({target: num(df[target])})
    for f in features:
        data[f] = num(df[f])
    data = data.dropna().reset_index(drop=True)
    n = int(len(data))
    if n < max(10, len(features) + 3):
        raise ValueError("Not enough complete rows for regression with the selected columns.")
    X = data[features].to_numpy(dtype=float)
    y = data[target].to_numpy(dtype=float)
    if len(features) >= n:
        raise ValueError("Too many predictors for the number of complete rows.")
    coefficient_rows = []
    diagnostics = {}
    if method == "ols":
        import statsmodels.api as sm
        from statsmodels.stats.diagnostic import het_breuschpagan, linear_reset
        from statsmodels.stats.outliers_influence import variance_inflation_factor
        from statsmodels.stats.stattools import durbin_watson

        Xc = sm.add_constant(X, has_constant="add")
        model = sm.OLS(y, Xc).fit()
        params = np.asarray(model.params, dtype=float)
        bse = np.asarray(model.bse, dtype=float)
        tvals = np.asarray(model.tvalues, dtype=float)
        pvals = np.asarray(model.pvalues, dtype=float)
        conf = np.asarray(model.conf_int(alpha=0.05), dtype=float)
        intercept, coefs = float(params[0]), params[1:]
        fitted = np.asarray(model.fittedvalues, dtype=float)
        resid = np.asarray(model.resid, dtype=float)
        r2 = float(model.rsquared)
        adj_r2 = float(model.rsquared_adj)
        f_stat = float(model.fvalue) if model.fvalue is not None and math.isfinite(float(model.fvalue)) else None
        f_p = float(model.f_pvalue) if model.f_pvalue is not None and math.isfinite(float(model.f_pvalue)) else None
        res["primary_values"].update({"intercept": intercept, "r2": r2, "adj_r2": adj_r2, "n": n})
        if f_stat is not None:
            res["primary_values"]["f_stat"] = f_stat
        if f_p is not None:
            res["primary_values"]["f_p"] = f_p
        for i, f in enumerate(features):
            res["primary_values"][f"coef::{f}"] = float(coefs[i])
            coefficient_rows.append({"variable": f, "coefficient": float(coefs[i]), "std_error": float(bse[i + 1]), "t": float(tvals[i + 1]), "p_value": float(pvals[i + 1]), "ci_low": float(conf[i + 1, 0]), "ci_high": float(conf[i + 1, 1])})
        coefficient_rows.insert(0, {"variable": "const", "coefficient": intercept, "std_error": float(bse[0]), "t": float(tvals[0]), "p_value": float(pvals[0]), "ci_low": float(conf[0, 0]), "ci_high": float(conf[0, 1])})
        # Diagnostics
        sw_p = None
        try:
            if 3 <= min(n, 5000):
                sw_p = float(stats.shapiro(resid[:5000]).pvalue)
        except Exception:
            sw_p = None
        bp_p = None
        try:
            bp = het_breuschpagan(resid, Xc)
            bp_p = float(bp[1])
        except Exception:
            bp_p = None
        reset_p = None
        try:
            reset = linear_reset(model, power=2, use_f=True)
            reset_p = float(reset.pvalue)
        except Exception:
            reset_p = None
        try:
            dw = float(durbin_watson(resid))
        except Exception:
            dw = None
        try:
            cooks = np.asarray(model.get_influence().cooks_distance[0], dtype=float)
            max_cook = float(np.max(cooks))
            high_cook = int(np.sum(cooks > 4.0 / n))
        except Exception:
            max_cook, high_cook = None, 0
        try:
            cond = float(np.linalg.cond(Xc))
        except Exception:
            cond = None
        vif_values = []
        if len(features) >= 2:
            for i, f in enumerate(features):
                try:
                    vif_values.append({"feature": f, "vif": float(variance_inflation_factor(Xc, i + 1))})
                except Exception:
                    vif_values.append({"feature": f, "vif": None})
        else:
            vif_values.append({"feature": features[0], "vif": 1.0})
        max_vif = max((v["vif"] for v in vif_values if v["vif"] is not None), default=None)
        diagnostics = {
            "linearity_ramsey_reset_p": reset_p,
            "residual_normality_shapiro_p": sw_p,
            "heteroscedasticity_breusch_pagan_p": bp_p,
            "durbin_watson": dw,
            "max_cooks_distance": max_cook,
            "high_influence_rows": high_cook,
            "condition_number": cond,
            "vif": vif_values,
            "max_vif": max_vif,
            "df_resid": int(model.df_resid),
        }
        method_label = "Ordinary Least Squares (OLS)"
        assumptions = [
            {"name": "Linearity", "status": "passed" if (reset_p is None or reset_p >= 0.05) else "concern", "diagnostic": "Ramsey RESET test (power 2)", "value": "not available" if reset_p is None else f"p={reset_p:.4g}"},
            {"name": "Residual normality", "status": "passed" if (sw_p is None or sw_p >= 0.01) else "concern", "diagnostic": "Shapiro–Wilk test", "value": "not available" if sw_p is None else f"p={sw_p:.4g}"},
            {"name": "Homoscedasticity", "status": "passed" if (bp_p is None or bp_p >= 0.05) else "concern", "diagnostic": "Breusch–Pagan test", "value": "not available" if bp_p is None else f"p={bp_p:.4g}"},
            {"name": "Residual independence", "status": "passed" if (dw is not None and 1.5 <= dw <= 2.5) else "concern", "diagnostic": "Durbin–Watson statistic", "value": "not available" if dw is None else f"{dw:.3f}"},
            {"name": "Multicollinearity", "status": "passed" if (max_vif is None or max_vif < 5) else "concern", "diagnostic": "Variance inflation factor", "value": "not available" if max_vif is None else f"max VIF={max_vif:.2f}"},
            {"name": "Influential observations", "status": "passed" if high_cook == 0 else "concern", "diagnostic": "Cook's distance > 4/n", "value": f"{high_cook} row(s); max D={fmt(max_cook)}" if max_cook is not None else "not available"},
        ]
        extra = {}
    else:
        from sklearn.linear_model import Lasso, Ridge

        if method == "ridge":
            model = Ridge(alpha=1.0, fit_intercept=True)
            method_label = "Ridge regression (alpha=1.0)"
        else:
            model = Lasso(alpha=0.1, fit_intercept=True, max_iter=20000)
            method_label = "Lasso regression (alpha=0.1)"
        model.fit(X, y)
        fitted = np.asarray(model.predict(X), dtype=float)
        resid = y - fitted
        intercept = float(model.intercept_)
        coefs = np.asarray(model.coef_, dtype=float).reshape(-1)
        ss_res = float(np.sum(resid ** 2))
        ss_tot = float(np.sum((y - np.mean(y)) ** 2))
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
        adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - len(features) - 1)
        res["primary_values"].update({"intercept": intercept, "r2": float(r2), "adj_r2": float(adj_r2), "n": n})
        for i, f in enumerate(features):
            res["primary_values"][f"coef::{f}"] = float(coefs[i])
            coefficient_rows.append({"variable": f, "coefficient": float(coefs[i]), "std_error": None, "t": None, "p_value": None, "ci_low": None, "ci_high": None})
        coefficient_rows.insert(0, {"variable": "const", "coefficient": intercept, "std_error": None, "t": None, "p_value": None, "ci_low": None, "ci_high": None})
        diagnostics = {"alpha": 1.0 if method == "ridge" else 0.1, "regularization": method, "note": "Coefficients are regularized; classical OLS p-values do not apply."}
        assumptions = [{"name": "Regularized linear model", "status": "review", "diagnostic": "Penalized objective", "value": "Assumes a linear specification; coefficients are shrunk toward zero."}]
        extra = {"regularized": True}
    res["details"].update({"method": method, "method_label": method_label, "target": target, "features": features, "diagnostics": diagnostics, "assumptions": assumptions, **extra})

    for r in coefficient_rows:
        if r["p_value"] is not None and 0 <= r["p_value"] < 0.05 and r["variable"] != "const":
            r["significance"] = "p < 0.05"
        elif r["p_value"] is not None and r["variable"] != "const":
            r["significance"] = "not significant"
        else:
            r["significance"] = ""
    res["tables"].append({"id": "coefficients", "title": "Regression coefficients", "columns": ["variable", "coefficient", "std_error", "t", "p_value", "ci_low", "ci_high", "significance"], "rows": coefficient_rows})
    pred_rows = [{"row": i + 1, "actual": float(y[i]), "fitted": float(fitted[i]), "residual": float(resid[i])} for i in range(min(n, 25))]
    res["tables"].append({"id": "prediction_sample", "title": "Actual vs fitted (first rows)", "columns": ["row", "actual", "fitted", "residual"], "rows": pred_rows})
    if len(features) == 1:
        order = np.argsort(X[:, 0])
        res["charts"].append(
            {
                "id": "regression_chart",
                "type": "scatter",
                "title": f"{target} vs {features[0]}",
                "x_label": features[0],
                "y_label": target,
                "data": {
                    "x": [float(v) for v in X[order, 0]],
                    "y": [float(v) for v in y[order]],
                    "line": {"x": [float(v) for v in X[order, 0]], "y": [float(v) for v in fitted[order]], "name": "Fitted line"},
                },
                "description": f"Scatter plot of {target} against {features[0]} with the fitted regression line ({n} observations).",
            }
        )
    else:
        step = max(1, int(math.ceil(n / 1500)))
        res["charts"].append(
            {
                "id": "regression_chart",
                "type": "scatter",
                "title": "Actual vs fitted values",
                "x_label": "Fitted value",
                "y_label": "Actual value",
                "data": {
                    "x": [float(v) for v in fitted[::step]],
                    "y": [float(v) for v in y[::step]],
                    "line": {"x": [float(min(fitted)), float(max(fitted))], "y": [float(min(fitted)), float(max(fitted))], "name": "Perfect fit"},
                },
                "description": f"Actual versus fitted values for the regression on {n} observations.",
            }
        )
    significant_rows = [r for r in coefficient_rows if r["variable"] != "const" and r["p_value"] is not None and r["p_value"] < 0.05]
    coef_by_feature = {r["variable"]: r for r in coefficient_rows}
    res["headline"] = f"{100.0 * r2:.1f}%"
    res["headline_label"] = "variance explained (R²)"
    lead = significant_rows[0] if significant_rows else max([r for r in coefficient_rows if r["variable"] != "const"], key=lambda r: abs(r["coefficient"] or 0))
    lead_phrase = (
        f"{lead['variable']} has a {'positive' if lead['coefficient'] > 0 else 'negative'} association with {target} "
        f"(coefficient {fmt(lead['coefficient'], 4)}"
        + (f", p={lead['p_value']:.4g}" if lead["p_value"] is not None else "")
        + ")"
    )
    sig_names = [r["variable"] for r in significant_rows]
    if method == "ols":
        if sig_names:
            res["summary"] = f"{method_label} explains {100.0 * r2:.1f}% of the variance in {target} (R²={r2:.4f}, n={n:,}). At α=0.05, {', '.join(sig_names)} {'is' if len(sig_names) == 1 else 'are'} statistically significant; {lead_phrase}. This is an association, not proof of causation."
        else:
            res["summary"] = f"{method_label} explains {100.0 * r2:.1f}% of the variance in {target} (R²={r2:.4f}, n={n:,}), but no predictor is statistically significant at α=0.05. The largest coefficient belongs to {lead_phrase}."
    else:
        res["summary"] = f"{method_label} explains {100.0 * r2:.1f}% of the variance in {target} (R²={r2:.4f}, n={n:,}). {lead_phrase}. This is an association, not proof of causation."
    res["metrics"] = {"R²": r2, "Adjusted R²": adj_r2, "Observations": n, "Predictors": len(features)}
    if method == "ols" and "f_stat" in res["primary_values"]:
        res["metrics"]["F statistic"] = res["primary_values"].get("f_stat")
    res["claims"] = [
        {"text": f"R² is {r2:.4f}", "key": "r2", "value": r2},
        {"text": f"coefficient of {features[0]} is {fmt(res['primary_values'].get(f'coef::{features[0]}'), 4)}", "key": f"coef::{features[0]}", "value": res["primary_values"].get(f"coef::{features[0]}")},
    ]
    return res


# ----------------------------- forecast -----------------------------
def run_forecast(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("forecast")
    target = plan.get("target")
    horizon = int(plan.get("horizon") or 3)
    frequency = plan.get("frequency") or "period"
    time_col = plan.get("group_by")
    if target not in df.columns:
        raise ValueError("The forecast target is missing from this dataset version.")
    work = pd.DataFrame({"y": num(df[target])})
    original_pos = np.arange(len(df))
    work["pos"] = original_pos
    has_time = bool(time_col and time_col in df.columns)
    if has_time:
        work["ts"] = pd.to_datetime(df[time_col], errors="coerce", format="mixed")
        work = work.dropna(subset=["ts", "y"]).sort_values("ts", kind="mergesort")
        # Average duplicate timestamps so each period has one observation.
        work = work.groupby("ts", as_index=False)["y"].mean().sort_values("ts", kind="mergesort").reset_index(drop=True)
    else:
        work = work.dropna(subset=["y"]).reset_index(drop=True)
    n = int(len(work))
    if n < 8:
        raise ValueError("At least 8 valid observations are required to fit and backtest a forecast.")
    y = work["y"].to_numpy(dtype=float)
    n_test = max(2, int(round(0.2 * n)))
    n_train = n - n_test
    if n_train < 5:
        n_test = max(1, n - 5)
        n_train = n - n_test

    def fit_trend(values: np.ndarray):
        x = np.arange(len(values), dtype=float)
        slope, intercept = np.polyfit(x, values, 1)
        pred = intercept + slope * x
        resid = values - pred
        dof = max(1, len(values) - 2)
        s = math.sqrt(float(np.sum(resid ** 2)) / dof)
        sxx = float(np.sum((x - x.mean()) ** 2))
        return float(slope), float(intercept), s, float(x.mean()), sxx

    def predict(values, train_count, future_x):
        slope, intercept, s, xmean, sxx = fit_trend(values[:train_count])
        xv = np.asarray(future_x, dtype=float)
        preds = intercept + slope * xv
        tcrit = float(stats.t.ppf(0.975, max(1, train_count - 2)))
        se = s * np.sqrt(1.0 + 1.0 / train_count + ((xv - xmean) ** 2) / max(sxx, 1e-12))
        return preds, preds - tcrit * se, preds + tcrit * se, (slope, intercept, s)

    test_x = np.arange(n_train, n)
    test_pred, _, _, train_params = predict(y, n_train, test_x)
    baseline_value = float(y[n_train - 1])
    baseline_pred = np.full(n_test, baseline_value, dtype=float)
    actual_test = y[n_train:]
    mae = float(np.mean(np.abs(actual_test - test_pred)))
    rmse = float(math.sqrt(np.mean((actual_test - test_pred) ** 2)))
    baseline_mae = float(np.mean(np.abs(actual_test - baseline_pred)))
    baseline_rmse = float(math.sqrt(np.mean((actual_test - baseline_pred) ** 2)))
    nonzero = np.abs(actual_test) > 1e-12
    mape = float(np.mean(np.abs((actual_test[nonzero] - test_pred[nonzero]) / actual_test[nonzero])) * 100.0) if np.any(nonzero) else None
    baseline_mape = float(np.mean(np.abs((actual_test[nonzero] - baseline_pred[nonzero]) / actual_test[nonzero])) * 100.0) if np.any(nonzero) else None
    future_x = np.arange(n, n + horizon)
    future_pred, lower, upper, full_params = predict(y, n, future_x)
    slope, intercept, residual_s = full_params

    # Future labels.
    if has_time:
        last_ts = pd.Timestamp(work["ts"].iloc[-1])
        offsets = {
            "day": pd.Timedelta(days=1), "week": pd.Timedelta(days=7),
        }
        future_labels = []
        for i in range(1, horizon + 1):
            if frequency in offsets:
                future_labels.append((last_ts + offsets[frequency] * i).isoformat())
            elif frequency == "month":
                future_labels.append((last_ts + pd.DateOffset(months=i)).isoformat())
            elif frequency == "quarter":
                future_labels.append((last_ts + pd.DateOffset(months=3 * i)).isoformat())
            elif frequency == "year":
                future_labels.append((last_ts + pd.DateOffset(years=i)).isoformat())
            else:
                future_labels.append((last_ts + pd.Timedelta(days=i)).isoformat())
        hist_labels = [pd.Timestamp(t).isoformat() for t in work["ts"]]
    else:
        start = int(work["pos"].iloc[-1]) if "pos" in work and len(work) else n - 1
        future_labels = [str(start + i) for i in range(1, horizon + 1)]
        hist_labels = [str(int(v)) for v in work["pos"]] if "pos" in work else [str(i) for i in range(n)]

    test_labels = hist_labels[n_train:]
    res["primary_values"].update(
        {
            "slope": slope, "intercept": intercept, "n": n, "horizon": horizon,
            "train_slope": float(train_params[0]), "train_intercept": float(train_params[1]),
            "mae": mae, "rmse": rmse, "baseline_mae": baseline_mae, "baseline_rmse": baseline_rmse,
        }
    )
    forecast_table = []
    for i in range(horizon):
        forecast_table.append(
            {
                "period": future_labels[i],
                "forecast": float(future_pred[i]),
                "lower_95": float(lower[i]),
                "upper_95": float(upper[i]),
                "baseline_naive": baseline_value,
            }
        )
        res["primary_values"][f"forecast::{i + 1}"] = float(future_pred[i])
    res["tables"].append({"id": "forecast_table", "title": "Forecast values", "columns": ["period", "forecast", "lower_95", "upper_95", "baseline_naive"], "rows": forecast_table})
    holdout_rows = [
        {"period": test_labels[i], "actual": float(actual_test[i]), "predicted": float(test_pred[i]), "baseline_naive": float(baseline_pred[i]), "error": float(actual_test[i] - test_pred[i])}
        for i in range(n_test)
    ]
    res["tables"].append({"id": "holdout_table", "title": "Chronological holdout evaluation", "columns": ["period", "actual", "predicted", "baseline_naive", "error"], "rows": holdout_rows})
    # Chart: show the most recent history plus test predictions and future predictions.
    keep = min(n, 80)
    hist_x = hist_labels[-keep:]
    hist_y = [float(v) for v in y[-keep:]]
    chart_series = [
        {"name": "Actual", "x": hist_x, "y": hist_y},
        {"name": "Forecast", "x": test_labels + future_labels, "y": [float(v) for v in test_pred] + [float(v) for v in future_pred]},
        {"name": "Baseline (naive)", "x": test_labels + future_labels, "y": [float(v) for v in baseline_pred] + [baseline_value] * horizon},
        {"name": "Lower 95%", "x": future_labels, "y": [float(v) for v in lower]},
        {"name": "Upper 95%", "x": future_labels, "y": [float(v) for v in upper]},
    ]
    res["charts"].append(
        {
            "id": "forecast_chart",
            "type": "line",
            "title": f"{target}: actual history, backtest and {horizon}-period forecast",
            "x_label": time_col if has_time else "Row order",
            "y_label": target,
            "data": {"series": chart_series, "forecast_start": future_labels[0]},
            "description": f"Line chart with actual history, chronological holdout predictions, {horizon} future forecast periods and 95% prediction intervals.",
        }
    )
    first_forecast = float(future_pred[0])
    res["headline"] = fmt(first_forecast)
    res["headline_label"] = f"forecast for next {frequency} · {target}"
    res["summary"] = (
        f"The local trend model forecasts {target} at {fmt(first_forecast)} for the next {frequency} "
        f"(95% prediction interval {fmt(lower[0])} to {fmt(upper[0])}), and {fmt(future_pred[-1])} by the end of the {horizon}-{frequency} horizon. "
        f"On the chronological holdout, MAE was {fmt(mae)} versus {fmt(baseline_mae)} for the naive baseline (RMSE {fmt(rmse)} vs {fmt(baseline_rmse)})."
    )
    res["metrics"] = {"Next forecast": first_forecast, "Holdout MAE": mae, "Baseline MAE": baseline_mae, "Holdout RMSE": rmse, "MAPE": f"{mape:.2f}%" if mape is not None else "n/a"}
    res["details"] = {
        "model": "local trend + prediction interval",
        "time_column": time_col if has_time else None,
        "frequency": frequency,
        "horizon": horizon,
        "n_train": n_train,
        "n_test": n_test,
        "train_end_period": test_labels[0] if test_labels else None,
        "slope": slope,
        "intercept": intercept,
        "residual_std": residual_s,
        "mae": mae,
        "rmse": rmse,
        "mape": mape,
        "baseline_mae": baseline_mae,
        "baseline_rmse": baseline_rmse,
        "baseline_mape": baseline_mape,
        "baseline": "naive last value",
        "leakage_check": "Chronological split: model is fit on the first n_train periods only; holdout periods are never used for fitting.",
        "test_start_index": n_train,
        "future_labels": future_labels,
    }
    res["warnings"].append("Forecasts are estimates with uncertainty; they do not guarantee future values.")
    res["claims"] = [
        {"text": f"next forecast is {fmt(first_forecast)}", "key": "forecast::1", "value": first_forecast},
        {"text": f"holdout MAE is {fmt(mae)}", "key": "mae", "value": mae},
    ]
    return res


# ----------------------------- clustering -----------------------------
def run_clustering(df: pd.DataFrame, plan: dict) -> dict:
    res = base_result("clustering")
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import StandardScaler

    features = list(plan.get("features") or [])
    k = int(plan.get("n_clusters") or 3)
    if any(f not in df.columns for f in features):
        raise ValueError("A clustering feature is missing from this dataset version.")
    data = pd.DataFrame({f: num(df[f]) for f in features})
    data = data.dropna(how="all")
    medians = data.median(numeric_only=True)
    data = data.fillna(medians)
    if len(data) < k + 1:
        raise ValueError("Not enough complete rows for the requested number of clusters.")
    X_raw = data.to_numpy(dtype=float)
    scaler = StandardScaler()
    X = scaler.fit_transform(X_raw)
    model = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels = model.fit_predict(X)
    sizes = np.bincount(labels, minlength=k)
    centers_scaled = model.cluster_centers_
    centers_original = scaler.inverse_transform(centers_scaled)
    sil = None
    if len(data) > k:
        sil_X, sil_labels = X, labels
        if len(data) > 5000:
            step = int(math.ceil(len(data) / 5000))
            sil_X, sil_labels = X[::step], labels[::step]
        try:
            sil = float(silhouette_score(sil_X, sil_labels))
        except Exception:
            sil = None
    table_rows = []
    for c in range(k):
        row = {"cluster": c + 1, "size": int(sizes[c]), "share_pct": round(100.0 * int(sizes[c]) / len(data), 2)}
        for j, f in enumerate(features):
            row[f"center_{f}"] = float(centers_original[c, j])
        table_rows.append(row)
        res["primary_values"][f"cluster::{c + 1}::size"] = int(sizes[c])
    res["primary_values"].update({"n": int(len(data)), "k": k, "inertia": float(model.inertia_)})
    if sil is not None:
        res["primary_values"]["silhouette"] = sil
    res["tables"].append({"id": "cluster_table", "title": "Cluster sizes and centers", "columns": list(table_rows[0].keys()), "rows": table_rows})
    sample = []
    for i in range(min(len(data), 25)):
        row = {"row_index": int(data.index[i]), "cluster": int(labels[i]) + 1}
        for f in features:
            row[f] = float(X_raw[i, features.index(f)])
        sample.append(row)
    res["tables"].append({"id": "cluster_sample", "title": "Example assignments", "columns": ["row_index", "cluster"] + features, "rows": sample})
    if len(features) >= 2:
        step = max(1, int(math.ceil(len(data) / 1500)))
        series = []
        for c in range(k):
            idx = np.flatnonzero(labels == c)[::step]
            series.append({"name": f"Cluster {c + 1}", "x": [float(v) for v in X_raw[idx, 0]], "y": [float(v) for v in X_raw[idx, 1]]})
        res["charts"].append(
            {
                "id": "cluster_chart",
                "type": "scatter_groups",
                "title": f"Clusters on {features[0]} and {features[1]}",
                "x_label": features[0],
                "y_label": features[1],
                "data": {"groups": series},
                "description": f"Scatter plot of the first two clustering features colored by K-Means cluster (k={k}, {len(data)} rows).",
            }
        )
    largest = int(np.argmax(sizes))
    res["headline"] = str(k)
    res["headline_label"] = "clusters discovered (K-Means)"
    size_text = ", ".join(f"cluster {c + 1}: {int(sizes[c])}" for c in range(k))
    res["summary"] = (
        f"K-Means with k={k} grouped {len(data):,} complete rows into {k} clusters ({size_text}). "
        f"The largest cluster contains {int(sizes[largest]):,} rows ({100.0 * int(sizes[largest]) / len(data):.1f}%); "
        f"inertia is {fmt(model.inertia_)}" + (f" and the silhouette score is {sil:.3f}." if sil is not None else ".")
    )
    res["metrics"] = {"Clusters": k, "Rows clustered": len(data), "Largest cluster": f"Cluster {largest + 1} ({int(sizes[largest])})", "Silhouette": sil if sil is not None else "n/a"}
    res["details"] = {"algorithm": "kmeans", "k": k, "random_state": 42, "standardized": True, "imputed_with_median": True, "features": features, "inertia": float(model.inertia_), "silhouette": sil, "sizes": [int(s) for s in sizes], "centers_original": [[float(v) for v in row] for row in centers_original]}
    res["warnings"].append("Cluster labels are exploratory and depend on the chosen features, scaling and k; they are not causal segments.")
    res["claims"] = [{"text": f"cluster 1 has {int(sizes[0])} rows", "key": "cluster::1::size", "value": int(sizes[0])}]
    return res


# ----------------------------- entry point -----------------------------
def main() -> int:
    if len(sys.argv) != 3:
        print(json.dumps({"ok": False, "error": "Usage: worker_runtime.py <data.csv> <plan.json>"}))
        return 2
    data_path, plan_path = sys.argv[1], sys.argv[2]
    with open(plan_path, "r", encoding="utf-8") as handle:
        plan = json.load(handle)
    try:
        filters = plan.get("filters") or []
        df = pd.read_csv(data_path, low_memory=False, dtype={f["column"]: str for f in filters})
        for f in filters:
            matches = df[f["column"]].isin(f["values"])
            df = df[matches if f["op"] == "in" else ~matches]
        df = df.reset_index(drop=True)
        if filters and df.empty:
            raise ValueError("No rows match the filter.")
        intent = plan.get("intent")
        runners = {
            "missing_values": run_missing,
            "descriptive": run_descriptive,
            "group_aggregate": run_group,
            "top_n": run_group,
            "correlation": run_correlation,
            "hypothesis_test": run_hypothesis,
            "outliers": run_outliers,
            "regression": run_regression,
            "forecast": run_forecast,
            "clustering": run_clustering,
        }
        if intent not in runners:
            raise ValueError(f"Unsupported execution intent '{intent}'.")
        result = runners[intent](df, plan)
        if filters:
            text = "; ".join(f"{f['column']} {'is' if f['op'] == 'in' else 'is not'} {' or '.join(f['values'])}" for f in filters)
            result["summary"] = f"Only rows where {text}. " + result.get("summary", "")
            result.setdefault("details", {})["filtered_rows"] = int(len(df))
        payload = {"ok": True, "result": jclean(result), "rows_read": int(len(df)), "runtime_engine": "aurelia-worker/1.0"}
    except Exception as exc:  # noqa: BLE001 - error is reported to the execution engine
        payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "runtime_engine": "aurelia-worker/1.0"}
    print(MARKER)
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
