"""Engine 6 — Explanation Intelligence.

Builds the final explanation from validated result and verification records.
It never invents a numerical value: every figure in the answer comes from the
execution result, and every numerical claim is checked by the verification
engine.
"""
from __future__ import annotations

from typing import Any

METHOD_TEXT = {
    "missing_values": "Column-wise NULL counting with Pandas, independently recounted with DuckDB SQL.",
    "descriptive": "Deterministic descriptive statistics with Pandas/NumPy, recomputed with DuckDB aggregate SQL.",
    "group_aggregate": "GROUP BY aggregation with Pandas, recomputed independently with DuckDB SQL.",
    "top_n": "GROUP BY aggregation followed by deterministic sorting and limiting, recomputed independently with DuckDB SQL.",
    "correlation": "Pairwise correlation with SciPy/Pandas, cross-checked with DuckDB CORR() for Pearson or a rank-correlation recomputation for Spearman/Kendall.",
    "hypothesis_test": "Frequentist hypothesis test with SciPy, recomputed from the raw dataset through an independent code path.",
    "outliers": "Rule-based outlier flags (IQR, MAD, z-score) or Isolation Forest, independently recounted with SQL or a separate model refit.",
    "regression": "Regression fitted in the analytical worker, recomputed independently with NumPy least squares, a closed-form ridge solve, or a separate Lasso refit.",
    "forecast": "Local linear trend fitted on a chronological training split, backtested against a naive baseline, then recomputed independently with NumPy polyfit.",
    "clustering": "K-Means on median-imputed, standardized features with a fixed random seed, independently refitted from the raw CSV.",
}


def generate_explanation(plan: dict[str, Any], result: dict[str, Any], verification: dict[str, Any]) -> dict[str, Any]:
    intent = plan.get("intent", "analysis")
    trust = verification.get("trust_label", "warning")
    limitations = list(dict.fromkeys([str(x) for x in (verification.get("limitations", []) or []) if x]))
    method = METHOD_TEXT.get(intent, "Deterministic analytical engine.")
    assumptions = plan.get("assumptions", []) or []
    notes: list[str] = []
    if intent in ("correlation", "regression"):
        notes.append("This result describes an association in the observed data. It does not prove that one variable causes another.")
    if intent == "hypothesis_test":
        notes.append("Statistical significance is not practical importance; consider the effect size and study design.")
    if intent == "outliers":
        notes.append("Outlier flags are review prompts. Investigate flagged rows before removing or changing data.")
    if intent == "forecast":
        notes.append("A forecast is an estimate with uncertainty. The prediction interval describes model uncertainty under the stated assumptions.")
    if intent == "clustering":
        notes.append("Clusters are exploratory descriptions, not discovered natural laws. Results depend on feature choice, scaling and k.")
    for note in notes:
        if note not in limitations:
            limitations.append(note)
    trust_sentence = {
        "verified": "Trust label Verified: primary and independent calculations agreed and every required check passed.",
        "warning": "Trust label Warning: the computation is available, but one or more qualifications limit interpretation.",
        "cannot_answer": "Trust label Cannot answer: AURELIA could not establish the result at the required confidence.",
    }.get(trust, "")
    return {
        "summary": result.get("summary", ""),
        "headline": result.get("headline", ""),
        "headline_label": result.get("headline_label", ""),
        "method": method,
        "assumptions": assumptions,
        "limitations": limitations,
        "trust_explanation": verification.get("explanation", trust_sentence),
        "how_to_read": notes,
        "claims": result.get("claims", []),
    }
