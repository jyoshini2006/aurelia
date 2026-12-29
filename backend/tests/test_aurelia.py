"""Focused end-to-end backend tests for AURELIA.

These tests drive the real HTTP API (in-process), real local planning model and
real isolated worker subprocesses. Nothing is mocked: numbers asserted below are
recomputed independently from the dataset preview with pandas.
"""
from __future__ import annotations

import time

import pandas as pd
import pytest

API = "/api/v1"
TERMINAL = {"completed", "completed_with_warning", "failed", "cancelled"}
TRUST_LABELS = {"verified", "warning", "cannot_answer", None}


def _data(response):
    payload = response.json()
    assert payload.get("success") is True, payload
    return payload["data"]


def _dataset_by_prefix(client, prefix: str) -> dict:
    items = _data(client.get(f"{API}/datasets", params={"page_size": 100}))["items"]
    matches = [d for d in items if d["name"].startswith(prefix)]
    assert matches, f"No dataset starting with {prefix!r}"
    return matches[0]


def _preview_frame(client, dataset_id: str) -> pd.DataFrame:
    preview = _data(client.get(f"{API}/datasets/{dataset_id}/preview", params={"page_size": 200}))
    return pd.DataFrame(preview["rows"])


def _group_table(result: dict) -> dict:
    return next(t for t in result["result"]["tables"] if "group" in t["columns"] and "value" in t["columns"])


def _run_question(client, dataset_id: str, question: str) -> tuple[dict, dict | None]:
    """Create an analysis, approve its plan, let it execute and return (analysis, result)."""
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": dataset_id, "question": question}))
    analysis_id = created["analysis_id"]
    analysis = created
    deadline = time.time() + 90
    while time.time() < deadline and analysis["status"] not in TERMINAL:
        if analysis["status"] == "awaiting_approval":
            plan_id = analysis["plan"]["plan_id"]
            assert client.post(f"{API}/analyses/{analysis_id}/approve", json={"plan_id": plan_id, "approved": True}).status_code == 200
            assert client.post(f"{API}/analyses/{analysis_id}/execute", json={"plan_id": plan_id}).status_code == 200
        time.sleep(0.25)
        analysis = _data(client.get(f"{API}/analyses/{analysis_id}"))
    assert analysis["status"] in TERMINAL, f"analysis did not finish: {analysis['status']}"
    result_response = client.get(f"{API}/analyses/{analysis_id}/result")
    result = _data(result_response) if result_response.status_code == 200 else None
    return analysis, result


@pytest.fixture(scope="session")
def sales(client):
    return _dataset_by_prefix(client, "Sales orders")


# --------------------------------------------------------------------------- system


def test_system_status_is_local_and_honest_about_sandbox(client):
    status = _data(client.get(f"{API}/system/status"))
    assert status["status"] == "ok"
    assert status["external_llm_api_used"] is False
    assert status["model"]["external_api"] is False
    assert status["model"]["training_examples"] == 132
    assert status["model"]["training_accuracy"] == 1.0
    sandbox = status["sandbox"]
    assert "subprocess" in sandbox["mode"].lower()
    assert sandbox["network_disabled_in_worker"] is True
    assert sandbox["secrets_passed"] is False
    assert sandbox["containerized"] == sandbox["docker_available"]
    assert status["trust_policy_version"]


def test_knowledge_base_is_seeded(client):
    docs = _data(client.get(f"{API}/knowledge/documents"))["items"]
    assert len(docs) >= 4


# --------------------------------------------------------------------------- analytics


def test_group_aggregate_verified_and_independently_recomputed(client, sales):
    analysis, result = _run_question(client, sales["dataset_id"], "Show total sales by region.")
    assert analysis["status"] == "completed"
    assert analysis["trust_label"] == "verified"
    assert result is not None
    assert result["trust_label"] == "verified"
    assert result["headline"] == "42,975.840"
    assert "North" in result["summary"]

    verification = result["verification"]
    summary = verification["summary"]
    assert summary["failed"] == 0
    assert summary["warnings"] == 0
    assert summary["total_checks"] >= 8
    assert all(c["status"] in {"passed", "not_applicable"} for c in verification["checks"])
    assert verification["trust_label"] == "verified"

    # Independent recomputation with pandas from the raw preview rows.
    frame = _preview_frame(client, sales["dataset_id"])
    expected = frame.groupby("region")["sales"].sum().to_dict()
    table = _group_table(result)
    observed = {row["group"]: row["value"] for row in table["rows"]}
    assert set(observed) == set(expected)
    for group, value in expected.items():
        assert observed[group] == pytest.approx(float(value), rel=1e-9, abs=1e-6)
    assert observed["North"] == pytest.approx(42975.84, abs=1e-6)

    # Evidence and reproducible artifacts exist and are non-empty.
    evidence = _data(client.get(f"{API}/analyses/{analysis['analysis_id']}/evidence"))
    assert evidence["total"] >= 8
    kinds = {a["kind"] for a in result["artifacts"]}
    assert kinds == {"python", "sql"}
    assert all(a["content"].strip() for a in result["artifacts"])

    # Verification report endpoint returns the same deterministic label.
    report = _data(client.get(f"{API}/analyses/{analysis['analysis_id']}/verification"))
    assert report["trust_label"] == "verified"

    # SSE stream replays events and closes after the terminal event.
    events = client.get(f"{API}/analyses/{analysis['analysis_id']}/events", params={"after": 0}, timeout=20)
    assert events.status_code == 200
    assert "event: planning.completed" in events.text
    assert "event: analysis.completed" in events.text

    # Session history contains the question and the final answer.
    session_id = analysis["session_id"]
    assert session_id
    messages = _data(client.get(f"{API}/sessions/{session_id}/messages"))["messages"]
    assert any(m["role"] == "user" for m in messages)
    assert any(m["role"] == "assistant" and "North" in (m.get("content") or "") for m in messages)


def test_hypothesis_welch_test_is_verified(client, sales):
    analysis, result = _run_question(client, sales["dataset_id"], "Is there a significant difference in sales between North and South?")
    assert analysis["status"] == "completed"
    assert analysis["trust_label"] == "verified"
    assert result["result"]["intent"] == "hypothesis_test"
    assert "p = 0.02841" in result["headline"]
    assert "significant" in result["summary"].lower()
    assert result["trust_label"] == "verified"
    report = result["verification"]
    assert report["summary"]["failed"] == 0
    assert report["summary"]["warnings"] == 0


def test_regression_assumption_failure_downgrades_to_warning(client, sales):
    analysis, result = _run_question(client, sales["dataset_id"], "Run a regression of sales on units and marketing_spend")
    assert analysis["status"] == "completed_with_warning"
    assert analysis["trust_label"] == "warning"
    assert result["trust_label"] == "warning"
    failed = [c for c in result["verification"]["checks"] if c["status"] == "warning"]
    assert failed, "Expected at least one warning check for the regression assumptions"
    assert any("assumption" in c["category"] or "assumption" in c["name"].lower() for c in failed)
    # The warning must be explained to the user, not hidden.
    warning_text = " ".join(str(c.get("reason", "") or "") for c in failed).lower()
    assert "residual" in warning_text or "homoscedasticity" in warning_text
    explanation = str(_data(client.get(f"{API}/analyses/{analysis['analysis_id']}/verification"))["explanation"]).lower()
    assert "qualification" in explanation and "concern" in explanation
    assert any(w in explanation for w in ("assumption", "residual", "homoscedasticity"))


def test_forecast_produces_horizon_values(client):
    monthly = _data(client.post(f"{API}/sample-datasets/monthly_sales/load"))
    analysis, result = _run_question(client, monthly["dataset_id"], "Forecast revenue for the next 3 months.")
    assert analysis["status"] in {"completed", "completed_with_warning"}
    assert analysis["trust_label"] in {"verified", "warning"}
    assert result["result"]["intent"] == "forecast"
    primary = result["result"]["primary_values"]
    horizon_keys = [k for k in primary if k.startswith("forecast::") or k.startswith("prediction::")]
    assert len(horizon_keys) >= 3, f"Expected 3 forecast points, got keys: {list(primary)[:12]}"
    assert result["result"]["charts"], "Forecast must include a chart"


def test_unanswerable_question_fails_closed_without_numbers(client, sales):
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": sales["dataset_id"], "question": "What is the weather in Paris today?"}))
    assert created["status"] == "failed"
    assert created["trust_label"] == "cannot_answer"
    assert created["error"]
    response = client.get(f"{API}/analyses/{created['analysis_id']}/result")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "result_not_ready"
    assert "dataset" in created["error"].lower()


def test_clarification_round_trip(client):
    students = _data(client.post(f"{API}/sample-datasets/students/load"))
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": students["dataset_id"], "question": "What is the average profit?"}))
    assert created["status"] == "awaiting_clarification"
    assert created["requires_user_action"] is True
    assert "Available numeric columns" in created["clarification_question"]

    clarified = _data(client.post(f"{API}/analyses/{created['analysis_id']}/clarify", json={"answer": "marks"}))
    assert clarified["status"] == "awaiting_approval"
    assert clarified["plan"]["status"] == "awaiting_approval"
    assert "marks" in clarified["plan"]["summary"]

    plan_id = clarified["plan"]["plan_id"]
    assert client.post(f"{API}/analyses/{created['analysis_id']}/approve", json={"plan_id": plan_id, "approved": True}).status_code == 200
    assert client.post(f"{API}/analyses/{created['analysis_id']}/execute", json={"plan_id": plan_id}).status_code == 200
    deadline = time.time() + 60
    analysis = clarified
    while time.time() < deadline and analysis["status"] not in TERMINAL:
        time.sleep(0.25)
        analysis = _data(client.get(f"{API}/analyses/{created['analysis_id']}"))
    assert analysis["status"] in {"completed", "completed_with_warning"}
    result = _data(client.get(f"{API}/analyses/{created['analysis_id']}/result"))
    expected_mean = _preview_frame(client, students["dataset_id"])["marks"].mean()
    assert result["headline"] == f"{expected_mean:,.3f}"
    assert result["trust_label"] == "verified"


def test_multi_step_clarification_accumulates_answers(client):
    cleanup = _data(client.post(f"{API}/sample-datasets/customer_cleanup/load"))
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": cleanup["dataset_id"], "question": "Show average sales by product"}))
    assert created["status"] == "awaiting_clarification"
    assert "numeric column" in created["clarification_question"]

    step1 = _data(client.post(f"{API}/analyses/{created['analysis_id']}/clarify", json={"answer": "annual_spend"}))
    assert step1["status"] == "awaiting_clarification"
    assert "categorical column" in step1["clarification_question"]
    assert step1["plan"]["version"] == 2

    step2 = _data(client.post(f"{API}/analyses/{created['analysis_id']}/clarify", json={"answer": "segment"}))
    assert step2["status"] == "awaiting_approval", step2["clarification_question"]
    assert step2["plan"]["status"] == "awaiting_approval"
    assert step2["plan"]["version"] == 3
    assert step2["plan"]["target"] == "annual_spend"
    assert step2["plan"]["group_by"] == "segment"
    assert "annual_spend" in step2["plan"]["summary"] and "segment" in step2["plan"]["summary"]
    # The full clarification trail stays in the analysis record.
    assert step2["question"].count("Clarification:") == 2


def test_plan_edit_creates_new_version_and_stales_old_plan(client, sales):
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": sales["dataset_id"], "question": "Show total sales by region."}))
    analysis_id = created["analysis_id"]
    old_plan_id = created["plan"]["plan_id"]
    assert created["plan"]["version"] == 1
    assert created["plan"]["aggregation"] == "sum"

    edited = _data(client.put(f"{API}/analyses/{analysis_id}/plan", json={"overrides": {"aggregation": "median"}}))
    assert edited["plan"]["version"] == 2
    assert edited["plan"]["aggregation"] == "median"
    new_plan_id = edited["plan"]["plan_id"]
    assert new_plan_id != old_plan_id

    stale = client.post(f"{API}/analyses/{analysis_id}/approve", json={"plan_id": old_plan_id, "approved": True})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale_plan"

    assert client.post(f"{API}/analyses/{analysis_id}/approve", json={"plan_id": new_plan_id, "approved": True}).status_code == 200
    assert client.post(f"{API}/analyses/{analysis_id}/execute", json={"plan_id": new_plan_id}).status_code == 200
    deadline = time.time() + 60
    analysis = edited
    while time.time() < deadline and analysis["status"] not in TERMINAL:
        time.sleep(0.25)
        analysis = _data(client.get(f"{API}/analyses/{analysis_id}"))
    assert analysis["status"] in {"completed", "completed_with_warning"}
    result = _data(client.get(f"{API}/analyses/{analysis_id}/result"))
    frame = _preview_frame(client, sales["dataset_id"])
    expected_north = frame.loc[frame["region"] == "North", "sales"].median()
    table = _group_table(result)
    observed_north = next(row["value"] for row in table["rows"] if row["group"] == "North")
    assert observed_north == pytest.approx(float(expected_north), rel=1e-9, abs=1e-6)


def test_rejection_cancels_without_computing(client, sales):
    created = _data(client.post(f"{API}/analyses", json={"dataset_id": sales["dataset_id"], "question": "Show total sales by region."}))
    analysis_id = created["analysis_id"]
    rejected = _data(client.post(f"{API}/analyses/{analysis_id}/approve", json={"plan_id": created["plan"]["plan_id"], "approved": False}))
    assert rejected["status"] == "cancelled"
    assert rejected["trust_label"] is None
    assert client.get(f"{API}/analyses/{analysis_id}/result").status_code == 409


# --------------------------------------------------------------------------- data cleaning


def test_cleaning_preview_apply_creates_immutable_version(client):
    loaded = _data(client.post(f"{API}/sample-datasets/customer_cleanup/load"))
    dataset_id = loaded["dataset_id"]
    profile = _data(client.get(f"{API}/datasets/{dataset_id}/profile"))
    operations = [issue["operation"] for issue in profile["issues"] if issue.get("operation")]
    assert len(operations) >= 4

    preview = _data(client.post(f"{API}/datasets/{dataset_id}/clean/preview", json={"operations": operations}))
    assert preview["before"]["rows"] == 84
    assert preview["after"]["rows"] == 80
    assert preview["after"]["missing_cells"] == 0
    assert preview["after"]["duplicate_rows"] == 0
    assert preview["requires_approval"] is True
    assert preview["original_dataset_preserved"] is True
    assert preview["expected_new_version"] == 2

    applied = _data(client.post(f"{API}/datasets/{dataset_id}/clean/apply", json={"preview_id": preview["preview_id"], "approved": True}))
    assert applied["original_dataset_preserved"] is True
    assert applied["dataset"]["current_version"] == 2
    assert applied["dataset"]["rows"] == 80

    versions = _data(client.get(f"{API}/datasets/{dataset_id}/versions"))["items"]
    assert [v["version_number"] for v in versions] == [2, 1]
    original = next(v for v in versions if v["version_number"] == 1)
    assert original["rows"] == 84
    assert "original" in original["label"].lower()
    assert "approved cleaning" in next(v for v in versions if v["version_number"] == 2)["label"]
    current = _data(client.get(f"{API}/datasets/{dataset_id}/profile"))
    assert current["rows"] == 80
    assert current["quality"]["overall"] == 100

    # A cleaning preview is single-use.
    replay = client.post(f"{API}/datasets/{dataset_id}/clean/apply", json={"preview_id": preview["preview_id"], "approved": True})
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "preview_not_pending"


def test_upload_validation_and_uploaded_dataset_analysis(client):
    bad = client.post(f"{API}/datasets/upload", files={"file": ("payload.exe", b"MZ-not-a-table", "application/octet-stream")})
    assert bad.status_code in {400, 415, 422}
    assert bad.json()["success"] is False

    csv_bytes = b"region,sales\nEast,10\nWest,20\nEast,30\n"
    uploaded = _data(client.post(f"{API}/datasets/upload", files={"file": ("tiny_sales.csv", csv_bytes, "text/csv")}, data={"dataset_name": "Tiny upload"}))
    assert uploaded["name"] == "Tiny upload"
    assert uploaded["rows"] == 3
    assert uploaded["columns"] == 2
    assert uploaded["is_sample"] is False

    analysis, result = _run_question(client, uploaded["dataset_id"], "Show total sales by region.")
    assert analysis["status"] in {"completed", "completed_with_warning"}
    assert result["result"]["intent"] == "group_aggregate"
    table = _group_table(result)
    observed = {row["group"]: row["value"] for row in table["rows"]}
    assert observed == {"East": pytest.approx(40.0), "West": pytest.approx(20.0)}


# --------------------------------------------------------------------------- traffic


def test_traffic_is_labeled_simulated_and_forecast_is_evaluated(client):
    summary = _data(client.get(f"{API}/traffic/summary"))
    assert summary["is_sample"] is True
    assert summary["total_sensors"] == 8
    assert summary["active_sensors"] == 8
    assert summary["observation_count"] == 10670

    sensors = _data(client.get(f"{API}/traffic/sensors"))["items"]
    assert len(sensors) == 8
    sensor = sensors[0]
    history = _data(client.get(f"{API}/traffic/sensors/{sensor['sensor_id']}/history", params={"hours": 24}))
    assert history["is_sample"] is True
    assert len(history["items"]) > 0

    forecast = _data(client.post(f"{API}/traffic/forecasts", json={"sensor_id": sensor["sensor_id"], "horizon_minutes": 30, "model_preference": "automatic"}))
    assert forecast["is_sample"] is True
    assert forecast["horizon_minutes"] == 30
    assert forecast["leakage_checks"], "Forecast must report leakage checks"
    metrics = forecast.get("metrics") or {}
    assert metrics.get("mae") is not None and metrics["mae"] >= 0
    assert metrics.get("baseline_mae") is not None and metrics["baseline_mae"] >= 0
    assert len(forecast["future"]) == 2, "30 minutes at 15-minute steps is 2 forecast points"
    assert len(forecast["chart"]["forecast"]) == 2


# --------------------------------------------------------------------------- evaluation


def test_benchmark_subset_runs_actual_systems_and_reports_calibration(client):
    run = _data(client.post(
        f"{API}/benchmarks/run",
        json={"benchmark_name": "pytest subset", "categories": ["descriptive"], "systems": ["plain_llm", "aurelia"]},
    ))
    assert run["status"] == "completed"
    assert len(run["results"]) == 2
    by_system = run["summary"]["by_system"]
    assert set(by_system) == {"plain_llm", "aurelia"}
    assert "llm_with_code" not in by_system

    plain = by_system["plain_llm"]
    assert plain["total_cases"] == 1
    assert plain["correct"] == 0, "The local LM-only baseline refuses to guess numbers"
    assert plain["verified_count"] == 0

    aurelia = by_system["aurelia"]
    assert aurelia["total_cases"] == 1
    assert aurelia["correct"] == 1
    assert aurelia["incorrect_verified"] == 0
    # FVR is undefined (None) when nothing is labelled Verified; it is never silently zero.
    assert (aurelia["false_verified_rate"] is None) == (aurelia["verified_count"] == 0)
    if aurelia["verified_count"] > 0:
        assert aurelia["false_verified_rate"] == 0.0

    # Descriptive case is on a tiny golden dataset, so an honest warning is expected.
    case = next(r for r in run["results"] if r["system"] == "aurelia")
    assert case["correct"] is True
    assert case["trust_label"] in {"verified", "warning"}
    assert case["expected"] is not None and case["actual"] is not None
