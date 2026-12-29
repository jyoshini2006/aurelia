"""Engine 5 — Verification Intelligence.

Independently recomputes important results and converts evidence into a
deterministic trust label.  The language layer never controls this decision.
"""
from __future__ import annotations

import shutil
from . import filters as row_filters

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from ..config import TRUST_POLICY_VERSION
from ..utils import fmt_num, new_id
from . import statistical as st

CRITICAL_CATEGORIES = {
    "schema_validation", "input_validation", "execution_validation", "numerical_verification",
    "mathematical_invariants", "claim_validation",
}
ASSUMPTION_INTENTS = {"descriptive", "group_aggregate", "top_n", "correlation", "hypothesis_test", "outliers", "regression", "forecast", "clustering"}
SENSITIVITY_INTENTS = {"group_aggregate", "top_n", "correlation", "regression"}


def _evidence(method: str, input_refs: dict, expected: Any, observed: Any, tolerance: Any, details: dict | None = None) -> dict[str, Any]:
    return {
        "evidence_id": new_id("ev"),
        "method": method,
        "input_refs": input_refs,
        "expected": expected,
        "observed": observed,
        "tolerance": tolerance,
        "details": details or {},
    }


def _check(category: str, name: str, status: str, description: str, expected: Any, observed: Any, reason: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "check_id": new_id("chk"),
        "category": category,
        "name": name,
        "status": status,  # passed | failed | warning | not_applicable
        "description": description,
        "expected": expected,
        "observed": observed,
        "reason": reason,
        "evidence_id": evidence["evidence_id"],
        "evidence": evidence,
    }


def _num(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _value_concerns(plan, csv_path):
    import pandas as pd
    if plan.get("intent") in ("outliers", "missing_values"):
        return []
    wanted = []
    for key in ("target", "columns", "features", "column"):
        value = plan.get(key)
        wanted += value if isinstance(value, list) else [value]
    header = pd.read_csv(csv_path, nrows=0).columns
    cols = [c for c in header if c in wanted]
    if not cols:
        return []
    data = pd.read_csv(csv_path, usecols=cols, low_memory=False)
    rows = []
    for col in cols:
        values = pd.to_numeric(data[col], errors="coerce").dropna()
        if values.empty:
            continue
        q1, q3 = values.quantile([0.25, 0.75])
        spread = q3 - q1
        negative = int((values < 0).sum())
        extreme = 0
        if spread > 0:
            extreme = int(((values < q1 - 3 * spread) | (values > q3 + 3 * spread)).sum())
        if 0 < negative < 0.05 * len(values) or extreme > 0.01 * len(values):
            rows.append({"assumption": f"Check unusual values in {col}", "diagnostic": "Negative and extreme value screen", "status": "concern", "value": f"{negative:,} negative, {extreme:,} extreme"})
    return rows


class VerificationEngine:
    def __init__(self) -> None:
        self.policy_version = TRUST_POLICY_VERSION

    # ------------------------------------------------------------------ public
    def verify(self, plan: dict[str, Any], execution_status: str, result: dict[str, Any] | None, csv_path: str | Path, profile: dict[str, Any], dataset_version: str = "v1") -> dict[str, Any]:
        """Filter independently first, so every later check sees only the filtered rows."""
        filters = plan.get("filters") or []
        if not filters:
            return self._verify_rows(plan, execution_status, result, csv_path, profile, dataset_version)
        path, rows = row_filters.filtered_copy(str(csv_path), filters)
        try:
            worker_rows = (result or {}).get("details", {}).get("filtered_rows")
            evidence = _evidence("Independent DuckDB row filter", {"dataset_version": dataset_version, "filters": filters},
                                 {"rows": rows}, {"rows": worker_rows}, {"exact_match": True})
            check = _check("numerical_verification", "Row filter applied consistently",
                           "passed" if worker_rows == rows else "failed",
                           "The pandas and DuckDB filters must keep the same number of rows.", evidence["expected"], evidence["observed"],
                           f"Worker kept {worker_rows} rows; independent filter kept {rows}.", evidence)
            return self._verify_rows(plan, execution_status, result, path, {**profile, "rows": rows}, dataset_version, [check])
        finally:
            shutil.rmtree(Path(path).parent, ignore_errors=True)

    def _verify_rows(self, plan: dict[str, Any], execution_status: str, result: dict[str, Any] | None, csv_path: str | Path, profile: dict[str, Any], dataset_version: str = "v1", extra_checks: list | None = None) -> dict[str, Any]:
        intent = plan.get("intent")
        checks: list[dict[str, Any]] = list(extra_checks or [])
        context = {
            "dataset_version": dataset_version,
            "intent": intent,
            "source": str(csv_path),
            "plan": plan,
        }
        checks.append(self._schema_check(plan, profile, context))
        checks.append(self._input_check(plan, result, profile, csv_path, context))
        checks.append(self._execution_check(execution_status, result, context))
        if execution_status != "completed" or result is None:
            # Still provide an explicit verification report for failed runs.
            checks.append(self._failed_numeric_placeholder(context))
            checks.append(self._failed_invariants_placeholder(context))
            checks.append(self._claim_check(plan, None, context))
            report = self._finalize(checks, result, plan, execution_status, profile)
            return report
        checks.append(self._numerical_check(plan, result, csv_path, context))
        checks.append(self._invariants_check(plan, result, csv_path, profile, context))
        if intent in ASSUMPTION_INTENTS:
            checks.append(self._assumptions_check(plan, result, csv_path, context))
        if intent in SENSITIVITY_INTENTS:
            checks.append(self._sensitivity_check(plan, result, csv_path, context))
        checks.append(self._claim_check(plan, result, context))
        return self._finalize(checks, result, plan, execution_status, profile)

    # ------------------------------------------------------------- basic checks
    def _required_columns(self, plan: dict[str, Any], profile: dict[str, Any]) -> tuple[list[str], list[str]]:
        intent = plan.get("intent")
        cols: list[str] = []
        numeric: list[str] = []
        target = plan.get("target")
        if intent == "missing_values":
            pass
        elif intent == "descriptive":
            if isinstance(target, str) and target != "__all__":
                cols.append(target); numeric.append(target)
        elif intent in ("group_aggregate", "top_n"):
            cols += [plan.get("group_by"), target]; numeric.append(target)
        elif intent == "correlation":
            if isinstance(target, list):
                if target and target[0] == "__all__":
                    cols += profile.get("numeric_columns", []); numeric += profile.get("numeric_columns", [])
                elif target and target[0] == "__named__":
                    cols += [target[1]]; numeric += [target[1]]
                    other = profile.get("numeric_columns", [])
                    if other:
                        cols += other; numeric += other
                else:
                    cols += target; numeric += target
        elif intent == "hypothesis_test":
            cols += [plan.get("group_by"), target]; numeric.append(target)
        elif intent == "outliers":
            if isinstance(target, str) and target != "__all__":
                cols.append(target); numeric.append(target)
            else:
                cols += profile.get("numeric_columns", []); numeric += profile.get("numeric_columns", [])
        elif intent == "regression":
            cols += [target] + list(plan.get("features") or [])
            numeric += [target] + list(plan.get("features") or [])
        elif intent == "forecast":
            cols.append(target); numeric.append(target)
            if plan.get("group_by"):
                cols.append(plan["group_by"])
        elif intent == "clustering":
            cols += list(plan.get("features") or []); numeric += list(plan.get("features") or [])
        return [c for c in cols if c], [c for c in numeric if c]

    def _schema_check(self, plan: dict[str, Any], profile: dict[str, Any], context: dict) -> dict:
        required, numeric = self._required_columns(plan, profile)
        names = {c["name"] for c in profile["column_profiles"]}
        numeric_names = set(profile.get("numeric_columns", []))
        missing = sorted({c for c in required if c not in names})
        not_numeric = sorted({c for c in numeric if c in names and c not in numeric_names})
        ok = not missing and not not_numeric
        status = "passed" if ok else "failed"
        reason = "All required columns exist with suitable types." if ok else f"Missing columns: {missing or 'none'}; non-numeric required columns: {not_numeric or 'none'}."
        evidence = _evidence(
            "Schema validation against dataset profile",
            {"dataset_version": context["dataset_version"], "columns": required},
            {"required_columns": required, "numeric_columns": numeric},
            {"missing": missing, "not_numeric": not_numeric, "available_columns": sorted(names)[:40]},
            {"exact_match": True},
            {"intent": plan.get("intent")},
        )
        return _check("schema_validation", "Schema and column types", status, "Required columns exist and have the expected analytical types.", evidence["expected"], evidence["observed"], reason, evidence)

    def _input_check(self, plan: dict[str, Any], result: dict[str, Any] | None, profile: dict[str, Any], csv_path: str | Path, context: dict) -> dict:
        required, numeric = self._required_columns(plan, profile)
        total_rows = int(profile.get("rows", 0))
        primary = (result or {}).get("primary_values", {})
        n_used = None
        for key in ("__n_used__", "n", "n_total"):
            if isinstance(primary.get(key), (int, float)):
                n_used = int(primary[key])
                break
        if n_used is None and plan.get("intent") == "descriptive":
            for key, value in primary.items():
                if key == "count" or key.endswith("::count"):
                    n_used = int(value)
                    break
        target = plan.get("target")
        target_missing_pct = None
        by_name = {c["name"]: c for c in profile["column_profiles"]}
        if isinstance(target, str) and target in by_name:
            target_missing_pct = float(by_name[target]["missing_pct"])
        dataset_missing_pct = float(profile.get("quality", {}).get("missing_pct", 0.0))
        warnings: list[str] = []
        failed_reason = None
        if n_used is not None and n_used <= 0:
            failed_reason = "No usable rows remain for the selected columns."
        if n_used is not None:
            if n_used < 30:
                warnings.append(f"Only {n_used:,} rows were used; small-sample results are more uncertain.")
            dropped = total_rows - n_used
            intentional_group_subset = plan.get("intent") == "hypothesis_test" and bool(plan.get("group_values"))
            if dropped > 0 and dropped / max(1, total_rows) > 0.05 and not intentional_group_subset:
                warnings.append(f"{dropped:,} rows ({100.0 * dropped / max(1, total_rows):.1f}%) were excluded because required values were missing or invalid.")

        if target_missing_pct is not None and target_missing_pct >= 20:
            warnings.append(f"Target column '{target}' is {target_missing_pct:.1f}% missing.")
        if dataset_missing_pct >= 10 and not warnings:
            warnings.append(f"Dataset is {dataset_missing_pct:.1f}% empty overall.")
        status = "failed" if failed_reason else ("warning" if warnings else "passed")
        reason = failed_reason or (" ".join(warnings) if warnings else "Required inputs contain usable rows; no material exclusion was detected.")
        evidence = _evidence(
            "Row-count and missingness validation",
            {"dataset_version": context["dataset_version"], "columns": required},
            {"usable_rows_minimum": 1, "rows_used": n_used if n_used is not None else "not reported"},
            {"total_rows": total_rows, "rows_used": n_used, "rows_excluded": (total_rows - n_used) if n_used is not None else None, "target_missing_pct": target_missing_pct, "dataset_missing_pct": dataset_missing_pct},
            {"exact_row_count_available": True},
            {"warnings": warnings},
        )
        return _check("input_validation", "Input completeness and row coverage", status, "Check that required inputs have usable rows and report exclusions.", evidence["expected"], evidence["observed"], reason, evidence)

    def _execution_check(self, execution_status: str, result: dict | None, context: dict) -> dict:
        ok = execution_status == "completed" and result is not None
        evidence = _evidence(
            "Sandbox execution status",
            {"dataset_version": context["dataset_version"]},
            {"execution_status": "completed", "result_present": True},
            {"execution_status": execution_status, "result_present": result is not None},
            {"exact_match": True},
        )
        return _check("execution_validation", "Analytical execution completed", "passed" if ok else "failed", "The isolated analytical worker completed and returned structured output.", evidence["expected"], evidence["observed"], "Execution completed with a structured result." if ok else "Execution did not complete successfully.", evidence)

    # --------------------------------------------------------- numerical checks
    def _failed_numeric_placeholder(self, context: dict) -> dict:
        evidence = _evidence("Not run", {"dataset_version": context["dataset_version"]}, {"independent_recomputation": "available"}, {"independent_recomputation": "not run because execution failed"}, {"exact_match": True})
        return _check("numerical_verification", "Independent recomputation", "failed", "Primary and independent calculations must agree.", evidence["expected"], evidence["observed"], "Independent recomputation did not run because the analysis failed.", evidence)

    def _failed_invariants_placeholder(self, context: dict) -> dict:
        evidence = _evidence("Not run", {"dataset_version": context["dataset_version"]}, {"invariants": "checked"}, {"invariants": "not checked because execution failed"}, {"exact_match": True})
        return _check("mathematical_invariants", "Mathematical invariants", "failed", "Required mathematical properties must hold.", evidence["expected"], evidence["observed"], "Invariant checks did not run because the analysis failed.", evidence)

    def _comparison(self, comparisons: list[dict], method: str, independent_name: str, primary_name: str, context: dict, category: str = "numerical_verification", name: str = "Independent recomputation") -> dict:
        failed = [c for c in comparisons if not c.get("comparable") or not c.get("agrees")]
        status = "passed" if comparisons and not failed else "failed"
        mode = "exact" if any(c.get("exact") for c in comparisons) else "float"
        if failed:
            parts = []
            for c in failed[:4]:
                parts.append(f"{c['metric']}: primary={c.get('primary')}, independent={c.get('independent')}")
            reason = "Primary and independent results disagree: " + "; ".join(parts)
        else:
            reason = f"Primary and independent calculations agree for {len(comparisons)} compared value(s)."
        expected = {c["metric"]: c.get("primary") for c in comparisons}
        observed = {c["metric"]: c.get("independent") for c in comparisons}
        tolerance = {"atol": 1e-6 if mode == "float" else 0, "rtol": 1e-6 if mode == "float" else 0, "rule": "abs(primary - independent) <= atol + rtol * abs(independent)"}
        evidence = _evidence(
            method,
            {"dataset_version": context["dataset_version"], "source": context.get("source")},
            expected,
            observed,
            tolerance,
            {"comparisons": comparisons, "primary_method": primary_name, "independent_method": independent_name},
        )
        return _check(category, name, status, "Recompute important values through an independent code path and compare within tolerance.", expected, observed, reason, evidence)

    def _numerical_check(self, plan: dict[str, Any], result: dict[str, Any], csv_path: str | Path, context: dict) -> dict:
        intent = plan.get("intent")
        primary = result.get("primary_values", {})
        source = str(csv_path)
        try:
            if intent == "missing_values":
                columns = [c["name"] for c in []]
                # The worker's missing table lists every column in order.
                table = next((t for t in result.get("tables", []) if t["id"] == "missing_table"), None)
                columns = [r["column"] for r in table["rows"]] if table else [k.split("::", 1)[1] for k in primary if k.startswith("missing::")]
                ind = st.duck_missing(source, columns)
                comps = []
                for c in columns:
                    key = f"missing::{c}"
                    if key in primary:
                        comps.append({"metric": key, "primary": primary[key], "independent": ind.get(c), "exact": True, **{k: v for k, v in st.compare_values(primary[key], ind.get(c), atol=0, rtol=0).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                comps.append({"metric": "__total_missing__", "primary": primary.get("__total_missing__"), "independent": sum(ind.get(c, 0) for c in columns), "exact": True, **{k: v for k, v in st.compare_values(primary.get("__total_missing__"), sum(ind.get(c, 0) for c in columns), atol=0, rtol=0).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                comps.append({"metric": "__rows__", "primary": primary.get("__rows__"), "independent": ind["__rows__"], "exact": True, **{k: v for k, v in st.compare_values(primary.get("__rows__"), ind["__rows__"], atol=0, rtol=0).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                return self._comparison(comps, "Independent SQL NULL counts (DuckDB)", "DuckDB SUM(CASE WHEN col IS NULL)", "Pandas isnull counts", context)

            if intent == "descriptive":
                rows = next(t for t in result["tables"] if t["id"] == "descriptive_table")["rows"]
                comps = []
                for row in rows:
                    col = row["column"]
                    ind = st.duck_descriptive(source, col)
                    if len(rows) == 1:
                        agg = plan.get("aggregation") or "summary"
                        stat_names = ["count", "mean", "median", "sum", "std", "var", "min", "max"] if agg == "summary" else [agg, "count"]
                    else:
                        stat_names = ["count", "mean", "median", "sum", "std", "var", "min", "max"]
                    for s in dict.fromkeys(stat_names):
                        key = f"{col}::{s}" if len(rows) > 1 or (f"{col}::{s}" in primary and s not in primary) else s
                        if key not in primary or s not in ind:
                            continue
                        is_count = s == "count"
                        cmp = st.compare_values(primary[key], ind[s], atol=0 if is_count else 1e-6, rtol=0 if is_count else 1e-6)
                        comps.append({"metric": key, "primary": primary[key], "independent": ind[s], "exact": is_count, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                return self._comparison(comps, "Independent SQL aggregates (DuckDB)", "DuckDB AVG/MEDIAN/STDDEV_SAMP/MIN/MAX/SUM/COUNT", "Pandas column statistics", context)

            if intent in ("group_aggregate", "top_n"):
                group, target, agg = plan["group_by"], plan["target"], plan["aggregation"]
                values, counts = st.duck_groups(source, group, target, agg)
                comps = []
                for g, v in values.items():
                    key = f"group::{g}"
                    cmp = st.compare_values(primary.get(key), v, atol=1e-6, rtol=1e-6)
                    comps.append({"metric": key, "primary": primary.get(key), "independent": v, **{k: v2 for k, v2 in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                    nkey = f"n::{g}"
                    if nkey in primary and g in counts:
                        c2 = st.compare_values(primary[nkey], counts[g], atol=0, rtol=0)
                        comps.append({"metric": nkey, "primary": primary[nkey], "independent": counts[g], "exact": True, **{k: v2 for k, v2 in c2.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                comps.append({"metric": "__n_groups__", "primary": primary.get("__n_groups__"), "independent": len(values), "exact": True, **{k: v for k, v in st.compare_values(primary.get("__n_groups__"), len(values), atol=0, rtol=0).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                n_used = sum(counts.values())
                comps.append({"metric": "__n_used__", "primary": primary.get("__n_used__"), "independent": n_used, "exact": True, **{k: v for k, v in st.compare_values(primary.get("__n_used__"), n_used, atol=0, rtol=0).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                comps.append({"metric": "__sum_groups__", "primary": primary.get("__sum_groups__"), "independent": sum(values.values()), **{k: v for k, v in st.compare_values(primary.get("__sum_groups__"), sum(values.values()), atol=1e-5, rtol=1e-6).items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                return self._comparison(comps, "Independent SQL group aggregates (DuckDB)", f"DuckDB {agg.upper()} GROUP BY", f"Pandas groupby {agg}", context)

            if intent == "correlation":
                method = plan.get("method") or "pearson"
                r_keys = [k for k in primary if k.startswith("r::")]
                comps = []
                if method == "pearson":
                    for key in r_keys:
                        _, x, y = key.split("::", 2)
                        ind_r, ind_n = st.duck_correlation(source, x, y)
                        cmp = st.compare_values(primary[key], ind_r, atol=1e-6, rtol=1e-6)
                        comps.append({"metric": key, "primary": primary[key], "independent": ind_r, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                        nkey = f"n::{x}::{y}"
                        if nkey in primary:
                            nc = st.compare_values(primary[nkey], ind_n, atol=0, rtol=0)
                            comps.append({"metric": nkey, "primary": primary[nkey], "independent": ind_n, "exact": True, **{k: v for k, v in nc.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                    return self._comparison(comps, "Independent SQL correlation (DuckDB)", "DuckDB CORR()", "SciPy/Pandas correlation", context)
                cols = sorted({p for key in r_keys for p in key.split("::")[1:3]})
                raw = st.read_numeric_columns(source, cols)
                for key in r_keys:
                    _, x, y = key.split("::", 2)
                    pair = raw[[x, y]].dropna()
                    if method == "spearman":
                        out = stats.spearmanr(pair[x], pair[y])
                    else:
                        out = stats.kendalltau(pair[x], pair[y])
                    cmp = st.compare_values(primary[key], float(out.statistic), atol=1e-6, rtol=1e-6)
                    comps.append({"metric": key, "primary": primary[key], "independent": float(out.statistic), **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                return self._comparison(comps, "Independent rank-correlation recomputation (SciPy from raw CSV)", f"SciPy {method}", "Worker rank correlation", context)

            if intent == "hypothesis_test":
                return self._numerical_hypothesis(plan, result, csv_path, context)

            if intent == "outliers":
                method = plan.get("method") or "iqr"
                table = next(t for t in result["tables"] if t["id"] == "outlier_table")
                comps = []
                for row in table["rows"]:
                    col = row["column"]
                    if method == "iqr":
                        count, valid = st.duck_iqr_outliers(source, col)
                        ind_method = "DuckDB 1.5×IQR SQL"
                    elif method == "mad":
                        count, valid = st.duck_mad_outliers(source, col)
                        ind_method = "DuckDB modified z-score SQL"
                    elif method == "zscore":
                        count, valid = st.duck_zscore_outliers(source, col)
                        ind_method = "DuckDB z-score SQL"
                    else:
                        from sklearn.ensemble import IsolationForest
                        raw = st.read_numeric_columns(source, [col])[col].dropna().to_numpy(dtype=float).reshape(-1, 1)
                        labels = IsolationForest(random_state=42, contamination="auto", n_estimators=100).fit_predict(raw)
                        count, valid = int((labels == -1).sum()), int(len(raw))
                        ind_method = "Independent IsolationForest refit"
                    key = f"outliers::{col}"
                    cmp = st.compare_values(primary.get(key), count, atol=0, rtol=0)
                    comps.append({"metric": key, "primary": primary.get(key), "independent": count, "exact": True, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                    vkey = f"valid::{col}"
                    if vkey in primary:
                        vc = st.compare_values(primary[vkey], valid, atol=0, rtol=0)
                        comps.append({"metric": vkey, "primary": primary[vkey], "independent": valid, "exact": True, **{k: v for k, v in vc.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})
                    context["_outlier_independent_method"] = ind_method
                return self._comparison(comps, f"Independent outlier count ({method.upper()})", context.get("_outlier_independent_method", "Independent recomputation"), "Worker outlier rule", context)

            if intent == "regression":
                return self._numerical_regression(plan, result, csv_path, context)

            if intent == "forecast":
                return self._numerical_forecast(plan, result, csv_path, context)

            if intent == "clustering":
                return self._numerical_clustering(plan, result, csv_path, context)

            return self._comparison([], "Independent recomputation", "n/a", "n/a", context)
        except Exception as exc:  # noqa: BLE001
            evidence = _evidence("Independent recomputation attempt", {"dataset_version": context["dataset_version"], "source": source}, {"agreement": True}, {"error": f"{type(exc).__name__}: {exc}"}, {"atol": 1e-6, "rtol": 1e-6})
            return _check("numerical_verification", "Independent recomputation", "failed", "Recompute important values through an independent code path and compare within tolerance.", evidence["expected"], evidence["observed"], f"Independent verification could not complete: {type(exc).__name__}: {exc}", evidence)

    def _numerical_hypothesis(self, plan: dict, result: dict, csv_path: str | Path, context: dict) -> dict:
        target, group_col = plan["target"], plan["group_by"]
        details = result.get("details", {})
        test_label = details.get("test_label")
        groups = [str(g) for g in details.get("groups", [])]
        df = pd.read_csv(csv_path, low_memory=False)
        group_vals = df[group_col].astype("string")
        target_vals = st.read_numeric_columns(csv_path, [target])[target]
        used = pd.DataFrame({"group": group_vals, "value": target_vals}).dropna()
        used["group"] = used["group"].astype(str)
        used = used[used["group"].isin(groups)]
        samples = [used.loc[used["group"] == g, "value"].to_numpy(dtype=float) for g in groups]
        if any(len(s) < 2 for s in samples):
            raise ValueError("A comparison group has fewer than two valid observations in the raw file.")
        if test_label == "Welch two-sample t-test" or (test_label is None and len(groups) == 2):
            out = stats.ttest_ind(samples[0], samples[1], equal_var=False)
            statistic, p_value = float(out.statistic), float(out.pvalue)
            ind_method = "SciPy independent Welch t-test from raw CSV"
        elif test_label == "Mann–Whitney U test":
            out = stats.mannwhitneyu(samples[0], samples[1], alternative="two-sided")
            statistic, p_value = float(out.statistic), float(out.pvalue)
            ind_method = "SciPy independent Mann–Whitney U from raw CSV"
        elif test_label == "Kruskal–Wallis test":
            out = stats.kruskal(*samples)
            statistic, p_value = float(out.statistic), float(out.pvalue)
            ind_method = "SciPy independent Kruskal–Wallis from raw CSV"
        else:
            out = stats.f_oneway(*samples)
            statistic, p_value = float(out.statistic), float(out.pvalue)
            ind_method = "SciPy independent one-way ANOVA from raw CSV"
        primary = result.get("primary_values", {})
        comps = []

        def add(metric: str, pval: Any, ival: Any, atol: float = 1e-6, rtol: float = 1e-6, exact: bool = False):
            cmp = st.compare_values(pval, ival, atol=atol, rtol=rtol)
            comps.append({"metric": metric, "primary": pval, "independent": ival, "exact": exact, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})

        add("statistic", primary.get("statistic"), statistic)
        add("p_value", primary.get("p_value"), p_value)
        add("n_total", primary.get("n_total"), int(len(used)), atol=0, rtol=0, exact=True)
        for g, s in zip(groups, samples):
            add(f"mean::{g}", primary.get(f"mean::{g}"), float(np.mean(s)))
            add(f"n::{g}", primary.get(f"n::{g}"), int(len(s)), atol=0, rtol=0, exact=True)
        if "mean_difference" in primary:
            add("mean_difference", primary.get("mean_difference"), float(np.mean(samples[0]) - np.mean(samples[1])))
        return self._comparison(comps, ind_method, "Independent SciPy test from raw CSV", f"Worker {test_label or 'hypothesis test'}", context, name=f"Independent recomputation — {test_label or 'hypothesis test'}")

    def _numerical_regression(self, plan: dict, result: dict, csv_path: str | Path, context: dict) -> dict:
        target = plan["target"]
        features = list(plan.get("features") or [])
        method = plan.get("method") or "ols"
        raw = st.read_numeric_columns(csv_path, [target] + features).dropna()
        primary = result.get("primary_values", {})
        comps = []
        X = raw[features].to_numpy(dtype=float)
        y = raw[target].to_numpy(dtype=float)

        def add(metric: str, pval: Any, ival: Any, atol: float = 1e-6, rtol: float = 1e-5, exact: bool = False):
            cmp = st.compare_values(pval, ival, atol=atol, rtol=rtol)
            comps.append({"metric": metric, "primary": pval, "independent": ival, "exact": exact, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})

        if method == "ridge":
            ind = st.ridge_closed_form(X, y, alpha=1.0)
            ind_method = "NumPy closed-form ridge solve ((XᵀX + αI)⁻¹Xᵀy)"
        elif method == "lasso":
            from sklearn.linear_model import Lasso
            m = Lasso(alpha=0.1, fit_intercept=True, max_iter=20000).fit(X, y)
            resid = y - m.predict(X)
            sst = float(np.sum((y - np.mean(y)) ** 2))
            r2 = 1.0 - float(np.sum(resid ** 2)) / sst if sst > 0 else 0.0
            ind = {"intercept": float(m.intercept_), "coefficients": [float(v) for v in np.asarray(m.coef_).reshape(-1)], "r2": float(r2), "n": int(len(y))}
            ind_method = "Independent scikit-learn Lasso refit from raw CSV"
        else:
            ind = st.ols_numpy(X, y)
            ind_method = "NumPy least squares (np.linalg.lstsq), independent of statsmodels"
        add("n", primary.get("n"), ind["n"], atol=0, rtol=0, exact=True)
        add("intercept", primary.get("intercept"), ind["intercept"])
        add("r2", primary.get("r2"), ind["r2"])
        if "adj_r2" in primary and "adj_r2" in ind:
            add("adj_r2", primary.get("adj_r2"), ind["adj_r2"])
        for f, c in zip(features, ind["coefficients"]):
            add(f"coef::{f}", primary.get(f"coef::{f}"), c)
        if method == "ols" and "f_stat" in primary and "f_stat" in ind:
            add("f_stat", primary.get("f_stat"), ind["f_stat"], atol=1e-5, rtol=1e-5)
        return self._comparison(comps, ind_method, ind_method, f"Worker {method.upper()} regression", context, name=f"Independent recomputation — {method.upper()} regression")

    def _numerical_forecast(self, plan: dict, result: dict, csv_path: str | Path, context: dict) -> dict:
        target = plan["target"]
        details = result.get("details", {})
        primary = result.get("primary_values", {})
        df = pd.read_csv(csv_path, low_memory=False)
        target_vals = st.read_numeric_columns(csv_path, [target])[target]
        time_col = details.get("time_column")
        if time_col and time_col in df.columns:
            ts = pd.to_datetime(df[time_col], errors="coerce", format="mixed")
            work = pd.DataFrame({"y": target_vals, "ts": ts}).dropna().sort_values("ts", kind="mergesort")
            work = work.groupby("ts", as_index=False)["y"].mean().sort_values("ts", kind="mergesort").reset_index(drop=True)
        else:
            work = pd.DataFrame({"y": target_vals}).dropna().reset_index(drop=True)
        y = work["y"].to_numpy(dtype=float)
        n = len(y)
        n_test = int(details.get("n_test"))
        n_train = n - n_test
        x_train = np.arange(n_train, dtype=float)
        slope_t, intercept_t = np.polyfit(x_train, y[:n_train], 1)
        test_x = np.arange(n_train, n, dtype=float)
        test_pred = intercept_t + slope_t * test_x
        baseline = float(y[n_train - 1])
        actual_test = y[n_train:]
        mae = float(np.mean(np.abs(actual_test - test_pred)))
        rmse = float(np.sqrt(np.mean((actual_test - test_pred) ** 2)))
        b_mae = float(np.mean(np.abs(actual_test - baseline)))
        b_rmse = float(np.sqrt(np.mean((actual_test - baseline) ** 2)))
        x_all = np.arange(n, dtype=float)
        slope, intercept = np.polyfit(x_all, y, 1)
        horizon = int(plan.get("horizon") or details.get("horizon"))
        future = intercept + slope * np.arange(n, n + horizon, dtype=float)
        comps = []

        def add(metric: str, pval: Any, ival: Any, atol: float = 1e-5, rtol: float = 1e-5, exact: bool = False):
            cmp = st.compare_values(pval, ival, atol=atol, rtol=rtol)
            comps.append({"metric": metric, "primary": pval, "independent": ival, "exact": exact, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})

        add("n", primary.get("n"), n, atol=0, rtol=0, exact=True)
        add("train_slope", primary.get("train_slope"), float(slope_t))
        add("train_intercept", primary.get("train_intercept"), float(intercept_t))
        add("mae", primary.get("mae"), mae)
        add("rmse", primary.get("rmse"), rmse)
        add("baseline_mae", primary.get("baseline_mae"), b_mae)
        add("baseline_rmse", primary.get("baseline_rmse"), b_rmse)
        add("slope", primary.get("slope"), float(slope))
        add("intercept", primary.get("intercept"), float(intercept))
        for i in range(horizon):
            add(f"forecast::{i + 1}", primary.get(f"forecast::{i + 1}"), float(future[i]))
        return self._comparison(comps, "Independent NumPy trend refit and holdout recomputation", "NumPy polyfit from raw CSV", "Worker local trend forecast", context, name="Independent recomputation — forecast")

    def _numerical_clustering(self, plan: dict, result: dict, csv_path: str | Path, context: dict) -> dict:
        from sklearn.cluster import KMeans
        features = list(plan.get("features") or [])
        k = int(plan.get("n_clusters") or 3)
        raw = st.read_numeric_columns(csv_path, features)
        raw = raw.dropna(how="all")
        raw = raw.fillna(raw.median(numeric_only=True))
        X = raw.to_numpy(dtype=float)
        X = (X - X.mean(axis=0)) / np.where(X.std(axis=0) == 0, 1.0, X.std(axis=0))
        labels = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(X)
        sizes = np.bincount(labels, minlength=k)
        primary = result.get("primary_values", {})
        comps = []

        def add(metric: str, pval: Any, ival: Any, atol: float = 0, rtol: float = 0, exact: bool = True):
            cmp = st.compare_values(pval, ival, atol=atol, rtol=rtol)
            comps.append({"metric": metric, "primary": pval, "independent": ival, "exact": exact, **{k: v for k, v in cmp.items() if k in ("abs_diff", "rel_diff", "agrees", "comparable")}})

        add("n", primary.get("n"), int(len(X)))
        add("k", primary.get("k"), k)
        for c in range(k):
            add(f"cluster::{c + 1}::size", primary.get(f"cluster::{c + 1}::size"), int(sizes[c]))
        return self._comparison(comps, "Independent K-Means refit from raw CSV (fixed seed, standardized features)", "scikit-learn KMeans refit", "Worker scikit-learn KMeans", context, name="Independent recomputation — cluster membership")

    # -------------------------------------------------------------- invariants
    def _invariants_check(self, plan: dict[str, Any], result: dict[str, Any], csv_path: str | Path, profile: dict[str, Any], context: dict) -> dict:
        intent = plan.get("intent")
        p = result.get("primary_values", {})
        details = result.get("details", {})
        inv: list[dict[str, Any]] = []

        def add(name: str, ok: bool, observed: Any, expected: Any) -> None:
            inv.append({"name": name, "ok": bool(ok), "observed": observed, "expected": expected})

        if intent == "missing_values":
            vals = {k.split("::", 1)[1]: v for k, v in p.items() if k.startswith("missing::")}
            total_rows = p.get("__rows__")
            add("Missing count per column is between 0 and total rows", all(isinstance(v, (int, float)) and 0 <= v <= total_rows for v in vals.values()), {"min": min(vals.values()) if vals else None, "max": max(vals.values()) if vals else None, "rows": total_rows}, "0 ≤ missing ≤ rows")
            add("Total missing equals the sum of column missing counts", p.get("__total_missing__") == sum(vals.values()), {"reported_total": p.get("__total_missing__"), "sum_columns": sum(vals.values())}, "equal")
        elif intent == "descriptive":
            rows = next(t for t in result["tables"] if t["id"] == "descriptive_table")["rows"]
            for row in rows:
                add(f"Mean within [min, max] for {row['column']}", row["min"] <= row["mean"] <= row["max"], {"min": row["min"], "mean": row["mean"], "max": row["max"]}, "min ≤ mean ≤ max")
                add(f"Median within [min, max] for {row['column']}", row["min"] <= row["median"] <= row["max"], {"min": row["min"], "median": row["median"], "max": row["max"]}, "min ≤ median ≤ max")
                add(f"Non-negative count and standard deviation for {row['column']}", row["count"] >= 0 and row["std"] >= 0, {"count": row["count"], "std": row["std"]}, "count ≥ 0 and std ≥ 0")
        elif intent in ("group_aggregate", "top_n"):
            group_rows = [r for r in details.get("groups", [])]
            add("Sum of group counts equals rows used", sum(r["n"] for r in group_rows) == p.get("__n_used__"), {"sum_group_n": sum(r["n"] for r in group_rows), "n_used": p.get("__n_used__")}, "equal")
            add("Group count matches number of groups", len(group_rows) == p.get("__n_groups__"), {"groups_in_details": len(group_rows), "reported_groups": p.get("__n_groups__")}, "equal")
            add("All group aggregates are finite numbers", all(_num(r["value"]) is not None for r in group_rows), {"all_finite": all(_num(r["value"]) is not None for r in group_rows)}, True)
            add("Rows used do not exceed raw row count", p.get("__n_used__", 0) <= profile.get("rows", 0), {"n_used": p.get("__n_used__"), "raw_rows": profile.get("rows")}, "n_used ≤ raw rows")
            if plan.get("aggregation") in ("mean", "min", "max"):
                raw = st.read_numeric_columns(csv_path, [plan["target"]])[plan["target"]]
                add("Each aggregate lies within the observed target range", all(raw.min() - 1e-9 <= r["value"] <= raw.max() + 1e-9 for r in group_rows), {"min_aggregate": min(r["value"] for r in group_rows), "max_aggregate": max(r["value"] for r in group_rows), "target_min": _num(raw.min()), "target_max": _num(raw.max())}, "inside target range")
            if plan.get("aggregation") == "sum":
                raw = st.read_numeric_columns(csv_path, [plan["target"]])[plan["target"]]
                add("Sum of all group sums equals total of used values", math.isclose(sum(r["value"] for r in group_rows), float(raw.sum()), rel_tol=1e-6, abs_tol=1e-5), {"sum_groups": sum(r["value"] for r in group_rows), "raw_sum": _num(raw.sum())}, "equal within tolerance")
        elif intent == "correlation":
            r_keys = [k for k in p if k.startswith("r::")]
            add("All correlation coefficients lie in [-1, 1]", all(-1.0000001 <= p[k] <= 1.0000001 for k in r_keys), {"min_r": min(p[k] for k in r_keys) if r_keys else None, "max_r": max(p[k] for k in r_keys) if r_keys else None}, "[-1, 1]")
            add("All p-values lie in [0, 1]", all(0 <= p[k] <= 1 for k in p if k.startswith("p::")), {"pairs": len([k for k in p if k.startswith("p::")])}, "[0, 1]")
            add("Number of pairs matches reported count", len(r_keys) == p.get("__n_pairs__"), {"r_keys": len(r_keys), "reported": p.get("__n_pairs__")}, "equal")
            add("Each pair has at least three observations", all(p.get(k.replace("r::", "n::", 1), 0) >= 3 for k in r_keys), {"min_n": min([p.get(k.replace("r::", "n::", 1), 0) for k in r_keys], default=None)}, "n ≥ 3")
        elif intent == "hypothesis_test":
            add("P-value lies in [0, 1]", 0 <= p.get("p_value", -1) <= 1, p.get("p_value"), "[0, 1]")
            add("Test statistic is finite", _num(p.get("statistic")) is not None, p.get("statistic"), "finite")
            group_n = [v for k, v in p.items() if k.startswith("n::")]
            add("Group sample sizes sum to total observations", sum(group_n) == p.get("n_total"), {"sum_group_n": sum(group_n), "n_total": p.get("n_total")}, "equal")
            add("Effect size is finite", _num(details.get("effect_size")) is not None or plan.get("method") == "mann_whitney" and len(details.get("groups", [])) == 2, details.get("effect_size"), "finite")
            sig = bool(p.get("p_value", 1) < float(plan.get("alpha", 0.05)))
            add("Significance flag matches p-value and alpha", sig == (float(details.get("alpha", 0.05)) > p.get("p_value", 1)), {"significant_flag": sig, "p_value": p.get("p_value"), "alpha": details.get("alpha")}, "consistent")
        elif intent == "outliers":
            table = next(t for t in result["tables"] if t["id"] == "outlier_table")["rows"]
            add("Outlier count lies between 0 and valid values for every column", all(0 <= r["outliers"] <= r["valid_values"] for r in table), {"columns": len(table)}, "0 ≤ outliers ≤ valid")
            add("Total outliers equals sum of column counts", p.get("__total_outliers__") == sum(r["outliers"] for r in table), {"reported": p.get("__total_outliers__"), "sum": sum(r["outliers"] for r in table)}, "equal")
            add("Valid value counts do not exceed dataset rows", all(r["valid_values"] <= profile.get("rows", 0) for r in table), {"max_valid": max(r["valid_values"] for r in table), "rows": profile.get("rows")}, "valid ≤ rows")
        elif intent == "regression":
            add("R² lies in [0, 1] (within floating tolerance)", -1e-9 <= p.get("r2", -1) <= 1 + 1e-9, p.get("r2"), "[0, 1]")
            add("Observations exceed parameters", p.get("n", 0) > len(plan.get("features") or []) + 1, {"n": p.get("n"), "predictors": len(plan.get("features") or [])}, "n > predictors + 1")
            add("All coefficients and intercept are finite", all(_num(v) is not None for k, v in p.items() if k == "intercept" or k.startswith("coef::")), {"count": 1 + len(plan.get("features") or [])}, "finite")
            if p.get("f_p") is not None:
                add("Model F-test p-value lies in [0, 1]", 0 <= p.get("f_p") <= 1, p.get("f_p"), "[0, 1]")
        elif intent == "forecast":
            h = int(plan.get("horizon") or 0)
            fkeys = [k for k in p if k.startswith("forecast::")]
            rows = next(t for t in result["tables"] if t["id"] == "forecast_table")["rows"]
            add("Forecast contains exactly the requested horizon", len(rows) == h and len(fkeys) == h, {"rows": len(rows), "horizon": h}, h)
            add("All forecasts and intervals are finite", all(_num(r["forecast"]) is not None and _num(r["lower_95"]) is not None and _num(r["upper_95"]) is not None for r in rows), {"rows": len(rows)}, "finite")
            add("Prediction interval contains the point forecast", all(r["lower_95"] <= r["forecast"] <= r["upper_95"] for r in rows), {"interval_ok": all(r["lower_95"] <= r["forecast"] <= r["upper_95"] for r in rows)}, True)
            add("Chronological train/test counts sum to the series length", details.get("n_train", 0) + details.get("n_test", 0) == p.get("n"), {"n_train": details.get("n_train"), "n_test": details.get("n_test"), "n": p.get("n")}, "equal")
            add("Error metrics are non-negative and finite", all(_num(p.get(k)) is not None and p.get(k) >= 0 for k in ("mae", "rmse", "baseline_mae", "baseline_rmse")), {k: p.get(k) for k in ("mae", "rmse")}, "≥ 0, finite")
        elif intent == "clustering":
            sizes = [v for k, v in p.items() if k.startswith("cluster::") and k.endswith("::size")]
            add("Cluster membership sums to total clustered rows", sum(sizes) == p.get("n"), {"sum_sizes": sum(sizes), "n": p.get("n")}, "equal")
            add("Number of clusters matches k", len(sizes) == p.get("k"), {"sizes": len(sizes), "k": p.get("k")}, "equal")
            add("Every cluster has at least one member", all(s >= 1 for s in sizes), {"min_size": min(sizes) if sizes else None}, "≥ 1")
            add("Inertia is non-negative and finite", _num(p.get("inertia")) is not None and p.get("inertia") >= 0, p.get("inertia"), "≥ 0, finite")
        if not inv:
            add("No domain invariant is defined for this intent", True, "not applicable", "n/a")
        failed = [i for i in inv if not i["ok"]]
        status = "passed" if not failed else "failed"
        evidence = _evidence(
            "Invariant validation over primary result",
            {"dataset_version": context["dataset_version"]},
            {"invariants": "all must hold"},
            {"invariants": inv},
            {"exact_match": True, "floating_tolerance": 1e-6},
            {"invariants": inv},
        )
        reason = "All mathematical invariants hold." if not failed else "Invariant(s) failed: " + "; ".join(i["name"] for i in failed)
        return _check("mathematical_invariants", "Group-total, range and finiteness invariants", status, "Required mathematical properties must hold for the reported result.", evidence["expected"], evidence["observed"], reason, evidence)

    # ------------------------------------------------------------- assumptions
    def _assumptions_check(self, plan: dict[str, Any], result: dict[str, Any], csv_path: str | Path, context: dict) -> dict:
        intent = plan.get("intent")
        details = result.get("details", {})
        p = result.get("primary_values", {})
        rows: list[dict[str, Any]] = []
        if intent == "hypothesis_test":
            for a in details.get("assumptions", []):
                rows.append({"assumption": a["name"], "diagnostic": a["diagnostic"], "status": "concern" if a["status"] == "concern" else "passed", "value": a["value"]})
        elif intent == "regression":
            for a in details.get("assumptions", []):
                rows.append({"assumption": a["name"], "diagnostic": a["diagnostic"], "status": "concern" if a["status"] in ("concern", "review") else "passed", "value": a["value"]})
        elif intent == "correlation":
            ns = [v for k, v in p.items() if k.startswith("n::")]
            min_n = min(ns) if ns else 0
            rows.append({"assumption": "Adequate sample size", "diagnostic": "Pairwise complete observations", "status": "concern" if min_n < 30 else "passed", "value": f"minimum n={min_n}"})
            rs = [abs(v) for k, v in p.items() if k.startswith("r::")]
            rows.append({"assumption": "No near-perfect redundancy", "diagnostic": "|r| ≥ 0.999 check", "status": "concern" if rs and max(rs) >= 0.999 else "passed", "value": f"max |r|={max(rs):.4f}" if rs else "n/a"})
            rows.append({"assumption": "Association is not causation", "diagnostic": "Study design limitation", "status": "passed", "value": "Exploratory observational association only."})
        elif intent == "forecast":
            rows.append({"assumption": "Chronological split without leakage", "diagnostic": "Train periods precede holdout periods", "status": "passed", "value": details.get("leakage_check", "checked")})
            rows.append({"assumption": "Enough observations for backtest", "diagnostic": "n_train ≥ 5 and n_test ≥ 2", "status": "concern" if details.get("n_train", 0) < 5 or details.get("n_test", 0) < 2 else "passed", "value": f"n_train={details.get('n_train')}, n_test={details.get('n_test')}"})
            has_time = bool(details.get("time_column"))
            rows.append({"assumption": "Time axis is a real date/time", "diagnostic": "Datetime column detection", "status": "passed" if has_time else "concern", "value": f"Using '{details.get('time_column')}'" if has_time else "No datetime column; row order is the time axis."})
            rows.append({"assumption": "Trend continues over the horizon", "diagnostic": "Local linear trend model", "status": "concern", "value": "A trend model can miss turning points and seasonality."})
        elif intent == "clustering":
            sil = p.get("silhouette")
            rows.append({"assumption": "Cluster structure is meaningful", "diagnostic": "Silhouette score on standardized features", "status": "passed" if (sil is not None and sil >= 0.25) else "concern", "value": "not available" if sil is None else f"silhouette={sil:.3f}" + ("" if sil >= 0.25 else " (weak separation)")})
            rows.append({"assumption": "Features are standardized and imputed", "diagnostic": "Median imputation + z-score scaling", "status": "passed", "value": "Applied before K-Means."})
        elif intent == "outliers":
            rows.append({"assumption": "Outlier rule is a descriptive screen", "diagnostic": "Method note", "status": "passed", "value": "Flagged values are review prompts, not confirmed data errors."})
        else:
            n_used = p.get("__n_used__") or p.get("count") or p.get("n")
            if n_used is None:
                for k, v in p.items():
                    if k == "count" or k.endswith("::count"):
                        n_used = v
                        break
            rows.append({"assumption": "Adequate sample size", "diagnostic": "Usable observation count", "status": "concern" if (n_used is not None and n_used < 30) else "passed", "value": f"n={int(n_used):,}" if isinstance(n_used, (int, float)) else "not reported"})
            rows.append({"assumption": "Valid values are used without silent imputation", "diagnostic": "Missing-value policy", "status": "passed", "value": "Rows with missing/invalid required values are excluded and reported."})
        rows.extend(_value_concerns(plan, csv_path))
        concerns = [r for r in rows if r["status"] == "concern"]
        status = "warning" if concerns else "passed"
        reason = "Assumption diagnostics passed." if not concerns else "Concern(s): " + "; ".join(f"{r['assumption']} — {r['value']}" for r in concerns)
        evidence = _evidence(
            "Assumption diagnostics from primary execution and raw data checks",
            {"dataset_version": context["dataset_version"], "intent": intent},
            {"concerns": 0},
            {"assumptions": rows, "concerns": len(concerns)},
            {"policy": "Any concern downgrades Verified to Warning; it does not invalidate a correct calculation."},
            {"assumptions": rows},
        )
        return _check("statistical_assumptions", "Statistical assumptions and method suitability", status, "Check assumptions required by the selected statistical method and surface concerns.", evidence["expected"], evidence["observed"], reason, evidence)

    # -------------------------------------------------------------- sensitivity
    def _sensitivity_check(self, plan: dict[str, Any], result: dict[str, Any], csv_path: str | Path, context: dict) -> dict:
        intent = plan.get("intent")
        source = str(csv_path)
        try:
            if intent in ("group_aggregate", "top_n"):
                group, target, agg = plan["group_by"], plan["target"], plan["aggregation"]
                alt_map = {"mean": "median", "sum": "mean", "median": "mean"}
                alt = alt_map.get(agg)
                if alt is None:
                    evidence = _evidence("Sensitivity analysis", {"dataset_version": context["dataset_version"]}, {"alternative": "not available"}, {"alternative": "not available"}, {"policy": "not applicable"})
                    return _check("sensitivity_analysis", "Sensitivity to alternative aggregation", "not_applicable", "Check whether the leading group changes under a reasonable alternative aggregation.", "alternative method", "not applicable for this aggregation", "No reasonable alternative aggregation is defined for this measure.", evidence)
                values_a, counts_a = st.duck_groups(source, group, target, agg)
                values_b, _ = st.duck_groups(source, group, target, alt)
                asc = plan.get("sort") == "asc"
                ordered_a = sorted(values_a.items(), key=lambda kv: kv[1], reverse=not asc)
                ordered_b = sorted(values_b.items(), key=lambda kv: kv[1], reverse=not asc)
                limit = plan.get("limit") or plan.get("top_n")
                if limit:
                    sel_a = [k for k, _ in ordered_a[: int(limit)]]
                    sel_b = [k for k, _ in ordered_b[: int(limit)]]
                    material = sel_a != sel_b
                    observed = {"primary_selection": sel_a, "alternative_selection": sel_b}
                else:
                    sel_a = [k for k, _ in ordered_a[:3]]
                    sel_b = [k for k, _ in ordered_b[:3]]
                    material = set(sel_a) != set(sel_b)
                    observed = {"primary_top3": sel_a, "alternative_top3": sel_b}
                status = "warning" if material else "passed"
                reason = (f"Material sensitivity: {agg} selects {sel_a}, while {alt} selects {sel_b}." if material else f"The selected leader/ranking is stable when switching from {agg} to {alt}.")
                evidence = _evidence(f"Alternative aggregation ({alt}) computed independently in DuckDB", {"dataset_version": context["dataset_version"], "columns": [group, target]}, {"primary_aggregation": agg, "alternative_aggregation": alt, "material": False}, {**observed, "material": material}, {"materiality_rule": "Leader or top-N set changes"}, {"counts": counts_a})
                return _check("sensitivity_analysis", "Sensitivity to alternative aggregation", status, "Check whether the leading group changes under a reasonable alternative aggregation.", evidence["expected"], evidence["observed"], reason, evidence)

            if intent == "correlation":
                primary_r = result.get("primary_values", {})
                r_keys = [k for k in primary_r if k.startswith("r::")]
                if not r_keys:
                    return self._sensitivity_na(context, "No correlation pair available.")
                key = max(r_keys, key=lambda k: abs(primary_r[k]))
                _, x, y = key.split("::", 2)
                raw = st.read_numeric_columns(source, [x, y]).dropna()
                n = len(raw)
                if n < 10:
                    return self._sensitivity_na(context, "Too few observations for a method-sensitivity comparison.")
                pr = float(stats.pearsonr(raw[x], raw[y]).statistic)
                sr = float(stats.spearmanr(raw[x], raw[y]).statistic)

                def category(r: float) -> str:
                    a = abs(r)
                    return "strong" if a >= 0.7 else ("moderate" if a >= 0.4 else ("weak" if a >= 0.2 else "very_weak"))

                sign_flip = (pr > 0) != (sr > 0) and abs(pr) > 0.05 and abs(sr) > 0.05
                category_change = category(pr) != category(sr)
                material = bool(sign_flip or category_change)
                status = "warning" if material else "passed"
                reason = (f"Material sensitivity: Pearson r={pr:.3f} ({category(pr)}), Spearman ρ={sr:.3f} ({category(sr)})." if material else f"Pearson ({pr:.3f}) and Spearman ({sr:.3f}) agree on direction and strength category.")
                evidence = _evidence("Pearson vs Spearman sensitivity on raw data (SciPy)", {"dataset_version": context["dataset_version"], "columns": [x, y]}, {"material": False}, {"pearson": pr, "spearman": sr, "material": material, "n": n}, {"materiality_rule": "Sign flip or strength-category change"}, {"pair": [x, y]})
                return _check("sensitivity_analysis", "Sensitivity to alternative correlation method", status, "Compare Pearson and Spearman correlations for material changes.", evidence["expected"], evidence["observed"], reason, evidence)

            if intent == "regression":
                target = plan["target"]
                features = list(plan.get("features") or [])
                raw = st.read_numeric_columns(source, [target] + features).dropna()
                X = raw[features].to_numpy(dtype=float)
                y = raw[target].to_numpy(dtype=float)
                base_fit = st.ols_numpy(X, y)
                lo, hi = np.quantile(y, [0.025, 0.975])
                yw = np.clip(y, lo, hi)
                alt_fit = st.ols_numpy(X, yw)
                base_signs = {f: (1 if c > 0 else -1) for f, c in zip(features, base_fit["coefficients"])}
                alt_signs = {f: (1 if c > 0 else -1) for f, c in zip(features, alt_fit["coefficients"])}
                flips = [f for f in features if base_signs[f] != alt_signs[f]]
                primary = result.get("primary_values", {})
                primary_signs = {f: (1 if float(primary.get(f"coef::{f}", 0)) > 0 else -1) for f in features}
                flips_vs_primary = [f for f in features if primary_signs[f] != alt_signs[f]]
                material = bool(flips_vs_primary)
                status = "warning" if material else "passed"
                reason = (f"Material sensitivity: coefficient sign changes for {', '.join(flips_vs_primary)} after 2.5% target winsorization." if material else "Coefficient signs are stable after mild target winsorization (2.5% each tail).")
                evidence = _evidence("Target winsorization sensitivity check (independent NumPy OLS)", {"dataset_version": context["dataset_version"], "columns": [target] + features}, {"material": False}, {"primary_signs": primary_signs, "winsorized_signs": alt_signs, "material": material}, {"materiality_rule": "Any coefficient sign flips"}, {"winsor_limits": [float(lo), float(hi)]})
                return _check("sensitivity_analysis", "Sensitivity to extreme outcome values", status, "Refit OLS after mild winsorization of the outcome and compare coefficient signs.", evidence["expected"], evidence["observed"], reason, evidence)
        except Exception as exc:  # noqa: BLE001
            evidence = _evidence("Sensitivity analysis attempt", {"dataset_version": context["dataset_version"]}, {"material": False}, {"error": f"{type(exc).__name__}: {exc}"}, {"policy": "any check that cannot run is reported as a warning"})
            return _check("sensitivity_analysis", "Sensitivity analysis", "warning", "Check whether reasonable analytical alternatives materially change the conclusion.", evidence["expected"], evidence["observed"], f"Sensitivity analysis could not complete: {type(exc).__name__}: {exc}", evidence)
        return self._sensitivity_na(context, "No sensitivity check is defined for this intent.")

    def _sensitivity_na(self, context: dict, reason: str) -> dict:
        evidence = _evidence("Sensitivity analysis", {"dataset_version": context["dataset_version"]}, {"alternative": "not applicable"}, {"alternative": "not applicable"}, {"policy": "not applicable"})
        return _check("sensitivity_analysis", "Sensitivity analysis", "not_applicable", "Check whether reasonable analytical alternatives materially change the conclusion.", "alternative method", "not applicable", reason, evidence)

    # ----------------------------------------------------------------- claims
    def _claim_check(self, plan: dict[str, Any], result: dict[str, Any] | None, context: dict) -> dict:
        claims = (result or {}).get("claims", [])
        primary = (result or {}).get("primary_values", {})
        if not result or not claims:
            evidence = _evidence("Claim-to-result comparison", {"dataset_version": context["dataset_version"]}, {"claims": "none"}, {"claims": 0}, {"atol": 1e-6, "rtol": 1e-6})
            return _check("claim_validation", "Explanation claims match verified results", "passed" if result else "failed", "Every numerical claim in the explanation must match an executed result value.", evidence["expected"], evidence["observed"], "No unverified numerical claims were made." if result else "No result exists to validate claims against.", evidence)
        checked = []
        mismatches = []
        for claim in claims:
            key = claim.get("key")
            cval = claim.get("value")
            actual = primary.get(key)
            if isinstance(cval, (int, float)) and isinstance(actual, (int, float)):
                cmp = st.compare_values(actual, cval, atol=1e-6, rtol=1e-6)
                ok = cmp["agrees"]
            else:
                ok = cval == actual
            checked.append({"claim": claim.get("text"), "key": key, "claimed_value": cval, "result_value": actual, "matches": bool(ok)})
            if not ok:
                mismatches.append(claim.get("text"))
        status = "passed" if not mismatches else "failed"
        reason = "All numerical explanation claims match the executed result." if not mismatches else "Claim(s) do not match result values: " + "; ".join(str(m) for m in mismatches[:3])
        evidence = _evidence("Deterministic claim-to-result comparison", {"dataset_version": context["dataset_version"]}, {"mismatches": 0}, {"claims": checked, "mismatches": len(mismatches)}, {"atol": 1e-6, "rtol": 1e-6}, {"checked_claims": checked})
        return _check("claim_validation", "Explanation claims match verified results", status, "Every numerical claim in the explanation must match an executed result value.", evidence["expected"], evidence["observed"], reason, evidence)

    # ---------------------------------------------------------------- finalise
    def _finalize(self, checks: list[dict[str, Any]], result: dict[str, Any] | None, plan: dict[str, Any], execution_status: str, profile: dict[str, Any]) -> dict[str, Any]:
        summary = {
            "total_checks": len(checks),
            "passed": sum(1 for c in checks if c["status"] == "passed"),
            "failed": sum(1 for c in checks if c["status"] == "failed"),
            "warnings": sum(1 for c in checks if c["status"] == "warning"),
            "not_applicable": sum(1 for c in checks if c["status"] == "not_applicable"),
        }
        failed = [c for c in checks if c["status"] == "failed"]
        warnings = [c for c in checks if c["status"] == "warning"]
        critical_fail = [c for c in failed if c["category"] in CRITICAL_CATEGORIES]
        assumption = next((c for c in checks if c["category"] == "statistical_assumptions"), None)
        method_suitable = not (assumption and assumption["status"] == "failed")
        assumptions_have_concerns = bool(assumption and assumption["status"] == "warning")
        sensitivity = next((c for c in checks if c["category"] == "sensitivity_analysis"), None)
        material_sensitivity = bool(sensitivity and sensitivity["status"] == "warning")
        evidence_complete = all(c.get("evidence", {}).get("method") for c in checks if c["status"] != "not_applicable")
        non_na = [c for c in checks if c["status"] != "not_applicable"]
        all_required_passed = all(c["status"] == "passed" for c in non_na)

        if execution_status != "completed" or result is None:
            trust = "cannot_answer"
        elif critical_fail:
            trust = "cannot_answer"
        elif not method_suitable:
            trust = "cannot_answer"
        elif not evidence_complete:
            trust = "warning"
        elif assumptions_have_concerns or material_sensitivity or warnings:
            trust = "warning"
        elif all_required_passed:
            trust = "verified"
        else:
            trust = "warning"

        limitations: list[str] = []
        if result:
            limitations.extend(result.get("warnings", []))
        limitations.extend(plan.get("limitations", []) or [])
        for c in warnings:
            limitations.append(c["reason"])
        if trust == "cannot_answer":
            if execution_status != "completed":
                explanation = "AURELIA cannot answer because the analytical execution did not complete successfully."
            elif critical_fail:
                explanation = "AURELIA cannot establish this result because a critical check failed: " + "; ".join(f"{c['name']} — {c['reason']}" for c in critical_fail)
            else:
                explanation = "AURELIA cannot establish this result because the selected statistical method is not suitable for the available data."
        elif trust == "warning":
            reasons = [c["reason"] for c in warnings]
            explanation = "The calculation and independent recomputation passed required checks, but the result needs qualification: " + " ".join(reasons[:3])
        else:
            explanation = "Primary and independent calculations agreed within tolerance. Required schema, input, execution, invariant and claim checks passed, and no unresolved critical limitation was found."
        # Keep limitations readable and deduplicated.
        limitations = list(dict.fromkeys([str(x) for x in limitations if x]))
        return {
            "verification_id": new_id("ver"),
            "trust_label": trust,
            "summary": summary,
            "checks": checks,
            "limitations": limitations,
            "explanation": explanation,
            "policy_version": self.policy_version,
            "engine": "AURELIA deterministic verification engine",
        }


_engine: VerificationEngine | None = None


def get_verification_engine() -> VerificationEngine:
    global _engine
    if _engine is None:
        _engine = VerificationEngine()
    return _engine
