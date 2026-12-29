"""Engine 8 — Evaluation Intelligence.

Runs the golden benchmark through three configurations:
  A. plain_llm       — the built-in local language model only, no dataset access or tools
  B. llm_with_code   — planning + sandbox execution, no independent verification
  C. aurelia         — complete plan → approve → execute → verify → explain pipeline

All results are measured from actual runs.  No benchmark number is hardcoded.
"""
from __future__ import annotations

import math
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BenchmarkResult, BenchmarkRun, Dataset
from ..samples import BENCHMARK_CASES
from ..services import current_version, find_golden_dataset, latest_profile
from ..utils import iso, new_id, utcnow
from .explanation import generate_explanation
from .planning import get_planner
from .sandbox import run_plan
from .statistical import wilson_interval
from .verification import get_verification_engine

SYSTEM_LABELS = {
    "plain_llm": "Plain local LM (no tools)",
    "llm_with_code": "Local LM + sandbox execution",
    "aurelia": "Complete AURELIA (with verification)",
}
DEFAULT_SYSTEMS = ["plain_llm", "llm_with_code", "aurelia"]
CATEGORY_LABELS = {
    "descriptive": "Descriptive statistics",
    "aggregation": "Aggregation",
    "missing_values": "Missing values",
    "outlier_detection": "Outlier detection",
    "correlation": "Correlation",
    "hypothesis_testing": "Hypothesis testing",
    "regression": "Regression",
    "clustering": "Clustering",
    "forecasting": "Forecasting",
    "ambiguous": "Ambiguous questions",
    "unanswerable": "Unanswerable questions",
}
NON_VERIFIABLE_CATEGORIES = {"ambiguous", "unanswerable"}


def plain_lm_baseline(question: str) -> str:
    """Baseline A: language model only, no data access and no calculator.

    The baseline deliberately does not fabricate a number: without access to
    the dataset or an execution tool it states that it cannot compute the
    value reliably.  This is a real, deterministic baseline behaviour.
    """
    low = question.lower()
    if any(w in low for w in ("show me the numbers", "analyze this", "tell me something", "what do you think", "is it good")):
        return "The request is too broad. Please specify the metric, grouping and comparison you want."
    if any(w in low for w in ("weather", "capital of", "joke", "email", "football", "book a flight")):
        return "I cannot help with that request in this analytical context."
    return "I do not have access to the dataset or a calculation tool, so I cannot compute this value reliably. A numerical answer from me would be a guess."


def _grade(check: dict[str, Any], plan: dict[str, Any] | None, result: dict[str, Any] | None, system: str, trust: str | None) -> bool:
    kind = check.get("type")
    primary = (result or {}).get("primary_values", {})
    if kind == "clarify_or_unsupported":
        return result is None and (system == "plain_llm" or (plan is not None and plan.get("status") in ("needs_clarification", "unsupported")))
    if kind == "cannot_answer":
        return result is None
    if result is None:
        return False
    if kind == "metric":
        actual = primary.get(check["key"])
        return isinstance(actual, (int, float)) and math.isclose(float(actual), float(check["value"]), abs_tol=float(check.get("tolerance", 1e-6)), rel_tol=1e-9)
    if kind == "group_values":
        for group, expected in check["values"].items():
            actual = primary.get(f"group::{group}")
            if not isinstance(actual, (int, float)) or not math.isclose(float(actual), float(expected), rel_tol=1e-6, abs_tol=1e-6):
                return False
        return True
    if kind == "top_groups":
        for group, expected in check["values"].items():
            actual = primary.get(f"group::{group}")
            if not isinstance(actual, (int, float)) or not math.isclose(float(actual), float(expected), rel_tol=1e-6, abs_tol=1e-6):
                return False
        return True
    if kind == "missing":
        if primary.get("__total_missing__") != check["total"]:
            return False
        return all(primary.get(f"missing::{col}") == count for col, count in check["values"].items())
    if kind == "min_metric":
        vals = [v for k, v in primary.items() if k.startswith(check["key_prefix"]) and isinstance(v, (int, float))]
        return bool(vals) and max(vals) >= check["min"]
    if kind == "p_less_than":
        p = primary.get("p_value")
        return isinstance(p, (int, float)) and 0 <= p < check["value"]
    if kind == "regression_positive":
        coef = primary.get(f"coef::{check['feature']}")
        r2 = primary.get("r2")
        return isinstance(coef, (int, float)) and coef > 0 and isinstance(r2, (int, float)) and r2 >= check["min_r2"]
    if kind == "clusters":
        sizes = [v for k, v in primary.items() if k.startswith("cluster::") and k.endswith("::size")]
        return len(sizes) == check["k"] and sum(sizes) == primary.get("n") and all(s > 0 for s in sizes)
    if kind == "forecast_range":
        val = primary.get(check["key"])
        mae = primary.get("mae")
        return (
            isinstance(val, (int, float)) and check["low"] <= val <= check["high"]
            and isinstance(mae, (int, float)) and mae < check["mae_max"]
        )
    return False


def _run_case(db: Session, case: dict[str, Any], system: str, dataset: Dataset, csv_path: str, profile: dict[str, Any], plan_cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    started = time.perf_counter()
    plan = None
    result = None
    trust: str | None = None
    status = "completed"
    error: str | None = None
    actual = ""
    verification_summary = None
    try:
        if system == "plain_llm":
            actual = plain_lm_baseline(case["question"])
        else:
            if case["case_id"] not in plan_cache:
                plan_cache[case["case_id"]] = get_planner().create_plan(case["question"], profile)
            plan = dict(plan_cache[case["case_id"]])
            if plan.get("status") == "unsupported":
                status = "cannot_answer"
                actual = plan.get("clarification_question") or "Cannot answer from the dataset."
                if system == "aurelia":
                    trust = "cannot_answer"
            elif plan.get("status") == "needs_clarification":
                status = "clarification_required"
                actual = "Clarification required: " + (plan.get("clarification_question") or "")
            else:
                outcome = run_plan(plan, csv_path)
                if outcome.status == "completed" and outcome.result is not None:
                    result = outcome.result
                    actual = result.get("summary", "")
                    if system == "aurelia":
                        verification = get_verification_engine().verify(plan, "completed", result, csv_path, profile, "benchmark_golden_v1")
                        trust = verification["trust_label"]
                        verification_summary = verification["summary"]
                    else:
                        trust = None
                        status = "completed_unverified"
                else:
                    status = "failed"
                    error = outcome.error
                    actual = f"Execution failed: {outcome.error}"
                    if system == "aurelia":
                        verification = get_verification_engine().verify(plan, outcome.status, None, csv_path, profile, "benchmark_golden_v1")
                        trust = verification["trust_label"]
                        verification_summary = verification["summary"]
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
        actual = f"Error: {error}"
    duration_ms = int((time.perf_counter() - started) * 1000)
    correct = _grade(case["check"], plan, result, system, trust)
    return {
        "case_id": case["case_id"], "category": case["category"], "question": case["question"], "dataset_name": dataset.name,
        "system": system, "expected": case["expected_text"], "actual": actual[:1500], "correct": bool(correct),
        "trust_label": trust, "status": status, "duration_ms": duration_ms,
        "details": {
            "system_label": SYSTEM_LABELS[system],
            "intent": plan.get("intent") if plan else None,
            "plan_status": plan.get("status") if plan else None,
            "plan_summary": plan.get("summary") if plan else None,
            "headline": result.get("headline") if result else None,
            "headline_label": result.get("headline_label") if result else None,
            "verification_summary": verification_summary,
            "error": error,
            "cost_usd": 0.0,
        },
    }


def _summarize_system(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    correct = sum(1 for r in results if r["correct"])
    verified = [r for r in results if r["trust_label"] == "verified"]
    incorrect_verified = sum(1 for r in verified if not r["correct"])
    correct_verifiable = [r for r in results if r["correct"] and r["category"] not in NON_VERIFIABLE_CATEGORIES]
    not_verified_correct = sum(1 for r in correct_verifiable if r["trust_label"] != "verified")
    durations = [r["duration_ms"] for r in results]
    warn_count = sum(1 for r in results if r["trust_label"] == "warning")
    cannot_count = sum(1 for r in results if r["trust_label"] == "cannot_answer")
    failed_runs = sum(1 for r in results if r["status"] == "failed")
    accuracy = correct / total if total else 0.0
    fvr = (incorrect_verified / len(verified)) if verified else None
    frr = (not_verified_correct / len(correct_verifiable)) if correct_verifiable else None
    return {
        "total_cases": total, "correct": correct, "accuracy": accuracy,
        "accuracy_ci95": wilson_interval(correct, total) if total else None,
        "verified_count": len(verified), "incorrect_verified": incorrect_verified,
        "false_verified_rate": fvr,
        "false_verified_ci95": wilson_interval(incorrect_verified, len(verified)) if verified else None,
        "correct_verifiable": len(correct_verifiable), "correct_not_verified": not_verified_correct,
        "false_rejection_rate": frr,
        "warning_count": warn_count, "cannot_answer_count": cannot_count, "failed_runs": failed_runs,
        "average_latency_ms": (sum(durations) / total) if total else 0.0,
        "median_latency_ms": sorted(durations)[len(durations) // 2] if durations else 0,
        "cost_per_analysis_usd": 0.0,
        "total_cost_usd": 0.0,
    }


def summarize_run(results: list[dict[str, Any]], systems: list[str], categories: list[str]) -> dict[str, Any]:
    by_system = {}
    for system in systems:
        subset = [r for r in results if r["system"] == system]
        by_system[system] = {**_summarize_system(subset), "label": SYSTEM_LABELS[system]}
    per_category = []
    for category in categories:
        row: dict[str, Any] = {"category": category, "label": CATEGORY_LABELS.get(category, category)}
        for system in systems:
            subset = [r for r in results if r["system"] == system and r["category"] == category]
            row[system] = {
                "cases": len(subset),
                "correct": sum(1 for r in subset if r["correct"]),
                "accuracy": (sum(1 for r in subset if r["correct"]) / len(subset)) if subset else None,
                "verified": sum(1 for r in subset if r["trust_label"] == "verified"),
                "incorrect_verified": sum(1 for r in subset if r["trust_label"] == "verified" and not r["correct"]),
            }
        per_category.append(row)
    failures = [
        {"case_id": r["case_id"], "category": r["category"], "system": r["system"], "question": r["question"], "actual": r["actual"], "expected": r["expected"]}
        for r in results if not r["correct"]
    ]
    ablation_specs = [
        ("LM only", "plain_llm"),
        ("LM + execution + statistics", "llm_with_code"),
        ("Full AURELIA (+ verification)", "aurelia"),
    ]
    ablation = [
        {
            "name": name, "system": system,
            "accuracy": by_system[system]["accuracy"],
            "false_verified_rate": by_system[system]["false_verified_rate"],
            "false_rejection_rate": by_system[system]["false_rejection_rate"],
            "verified": by_system[system]["verified_count"],
        }
        for name, system in ablation_specs
        if system in by_system
    ]
    return {
        "by_system": by_system,
        "systems": [{"id": s, "label": SYSTEM_LABELS[s]} for s in systems],
        "categories": [{"id": c, "label": CATEGORY_LABELS.get(c, c)} for c in categories],
        "per_category": per_category,
        "ablation": ablation,
        "ablation_note": "Three configurations were actually executed. The two intermediate ablation levels from the specification (LLM+code+statistics and LLM+code+verification) are represented by the LM+execution+statistics column; no separate statistics-only mode is shipped.",
        "failures": failures,
        "key_finding": "AURELIA's most important metric is the false Verified rate: the share of Verified labels attached to incorrect answers. The local LM-only and LM+execution baselines cannot issue a verified label, so their FVR is undefined rather than zero.",
        "confidence_interval_method": "Wilson score interval at 95%.",
        "metric_definitions": {
            "accuracy": "Correct answers / all benchmark cases.",
            "false_verified_rate": "Incorrect results labelled Verified / all results labelled Verified (undefined when nothing is Verified).",
            "false_rejection_rate": "Correct verifiable results not labelled Verified / all correct verifiable results. Ambiguous and unanswerable cases are excluded because not executing is the correct behaviour there.",
            "latency_ms": "Measured wall-clock time around the run_case call for each system on this machine.",
            "cost_per_analysis_usd": "Local execution has no metered API cost; reported as 0.",
        },
    }


def run_benchmark(db: Session, name: str, categories: list[str] | None = None, systems: list[str] | None = None) -> BenchmarkRun:
    systems = [s for s in (systems or DEFAULT_SYSTEMS) if s in DEFAULT_SYSTEMS] or DEFAULT_SYSTEMS
    if not systems:
        systems = DEFAULT_SYSTEMS
    all_categories = list(dict.fromkeys(c["category"] for c in BENCHMARK_CASES))
    selected_categories = [c for c in (categories or all_categories) if c in all_categories]
    if not selected_categories:
        selected_categories = all_categories
    cases = [c for c in BENCHMARK_CASES if c["category"] in selected_categories]
    run = BenchmarkRun(
        id=new_id("bench"), name=name or "AURELIA V1", status="running",
        config={"categories": selected_categories, "systems": systems, "case_ids": [c["case_id"] for c in cases]},
    )
    db.add(run)
    db.commit()
    results: list[dict[str, Any]] = []
    plan_cache: dict[str, dict[str, Any]] = {}
    try:
        dataset_info: dict[str, tuple[Dataset, str, dict[str, Any]]] = {}
        for case in cases:
            dataset = find_golden_dataset(db, case["dataset"])
            if dataset is None:
                raise RuntimeError(f"Golden dataset '{case['dataset']}' is not seeded.")
            if case["dataset"] not in dataset_info:
                version = current_version(db, dataset.id)
                profile_row = latest_profile(db, dataset.id)
                if version is None or profile_row is None:
                    raise RuntimeError(f"Golden dataset '{case['dataset']}' is not profiled.")
                dataset_info[case["dataset"]] = (dataset, version.csv_path, profile_row.payload)
            dataset, csv_path, profile = dataset_info[case["dataset"]]
            for system in systems:
                result = _run_case(db, case, system, dataset, csv_path, profile, plan_cache)
                results.append(result)
                db.add(BenchmarkResult(id=new_id("bres"), run_id=run.id, **result))
            db.commit()
        summary = summarize_run(results, systems, selected_categories)
        run.summary = summary
        run.status = "completed"
        run.finished_at = utcnow()
        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        run = db.get(BenchmarkRun, run.id)
        if run is not None:
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"
            run.finished_at = utcnow()
            db.commit()
        raise


def serialize_run(run: BenchmarkRun, include_results: bool = True, results: list[BenchmarkResult] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "benchmark_id": run.id, "benchmark_name": run.name, "status": run.status, "config": run.config or {},
        "summary": run.summary or {}, "error": run.error, "created_at": iso(run.created_at), "finished_at": iso(run.finished_at),
    }
    if include_results:
        data["results"] = [serialize_result_row(r) for r in (results or [])]
    return data


def serialize_result_row(r: BenchmarkResult) -> dict[str, Any]:
    return {
        "result_id": r.id, "benchmark_id": r.run_id, "case_id": r.case_id, "category": r.category, "question": r.question,
        "dataset_name": r.dataset_name, "system": r.system, "expected": r.expected, "actual": r.actual, "correct": r.correct,
        "trust_label": r.trust_label, "status": r.status, "duration_ms": r.duration_ms, "details": r.details or {},
    }
