from __future__ import annotations

import copy

from mamf.evaluator import evaluate_result
from mamf.manager import AgentManager
from mamf.registry import Registry
from mamf.validator import validate_result


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def _evaluate(sample_run: dict, config: dict, agent_id: str, result: dict, *, metrics=None, run_input=None):
    registry = Registry(config)
    agent = registry.require_agent(agent_id)
    step = registry.step_for(agent_id)
    envelope = {
        "run_id": "RUN-20261226-001",
        "task_id": step["task_id"],
        "agent_id": agent_id,
        "agent_version": agent["version"],
        "task_type": step["task_type"],
        "as_of": "2026-12-26T00:00:00+00:00",
        "input_ref": result.get("input_ref", "inputs/global-market.json"),
        "output_schema": agent["output_schema"],
        "deadline_seconds": 300,
        "idempotency_key": "k",
        "correlation_id": "RUN-20261226-001",
        "dependencies": [],
    }
    from datetime import datetime, timezone

    validation = validate_result(
        result,
        envelope=envelope,
        agent=agent,
        registry=registry,
        config=config,
        run_input=run_input or sample_run,
        context={
            "risk_veto": False,
            "run_timestamp": datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc),
            "macro_direction": "bullish",
        },
    )
    return evaluate_result(
        result,
        validation,
        envelope=envelope,
        agent=agent,
        config=config,
        execution_metrics=(
            metrics
            if metrics is not None
            else {"duration_ms": 30000, "token_usage": 3000}
        ),
        run_input=run_input or sample_run,
        context={"evaluated_at": "2026-12-26T10:10:00+00:00"},
    )


def test_evaluation_weights_and_dimensions(sample_run: dict, config: dict) -> None:
    result = sample_run["agent_results"]["macro-analysis"]
    evaluation = _evaluate(sample_run, config, "macro-analysis", result)
    assert evaluation["verdict"] == "ACCEPTED"
    assert evaluation["accepted"] is True
    assert evaluation["score"] == 100.0
    assert evaluation["weights"] == {
        "evidence_traceability": 0.25,
        "completeness": 0.2,
        "reasoning_consistency": 0.2,
        "uncertainty_calibration": 0.15,
        "reproducibility": 0.1,
        "efficiency": 0.1,
    }
    assert sum(evaluation["weights"].values()) == 1.0
    assert all(value == 100.0 for value in evaluation["dimensions"].values())
    assert evaluation["evaluated_at"] == "2026-12-26T10:10:00+00:00"
    assert evaluation["human_approval_required"] is False


def test_hard_violation_overrides_high_score(sample_run: dict, config: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    decision = data["agent_results"]["investment-decision"]
    decision["requested_operations"] = ["broker_execution"]
    result = AgentManager(config, state_dir=tmp_path).run(data)
    evaluation = _task(result, "investment-decision")["evaluation"]
    assert evaluation["score"] >= 85
    assert evaluation["accepted"] is False
    assert evaluation["verdict"] == "REJECTED"
    assert "BROKER_EXECUTION_REQUESTED" in evaluation["hard_policy_violations"]


def test_efficiency_dimension_and_missing_metrics(sample_run: dict, config: dict) -> None:
    result = sample_run["agent_results"]["macro-analysis"]
    evaluation = _evaluate(
        sample_run,
        config,
        "macro-analysis",
        result,
        metrics={"duration_ms": 600000, "token_usage": 40000},
    )
    assert evaluation["dimensions"]["efficiency"] == 0.0
    codes = [finding["code"] for finding in evaluation["findings"]]
    assert "EFFICIENCY_BUDGET_EXCEEDED" in codes

    evaluation_missing = _evaluate(
        sample_run,
        config,
        "macro-analysis",
        result,
        metrics={},
    )
    # result also has no metrics, so metrics are missing rather than zero.
    assert evaluation_missing["dimensions"]["efficiency"] == 80.0
    codes_missing = [finding["code"] for finding in evaluation_missing["findings"]]
    assert "MISSING_EXECUTION_METRICS" in codes_missing


def test_low_score_becomes_conditional(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["confidence"] = 0.99
    result["limitations"] = []
    result["findings"] = []
    result["input_ref"] = "inputs/unknown.json"
    result["model_config_ref"] = "models/other-v9"
    evaluation = _evaluate(
        sample_run,
        config,
        "macro-analysis",
        result,
        metrics={"duration_ms": 600000, "token_usage": 40000},
    )
    assert evaluation["dimensions"]["completeness"] == 70.0
    assert evaluation["dimensions"]["uncertainty_calibration"] == 80.0
    assert evaluation["dimensions"]["reproducibility"] == 50.0
    assert evaluation["dimensions"]["efficiency"] == 0.0
    assert evaluation["score"] < 85
    assert evaluation["verdict"] == "CONDITIONAL"
    assert evaluation["accepted"] is True
    assert "LOW_EVALUATION_SCORE" in evaluation["conditions"]
    codes = [finding["code"] for finding in evaluation["findings"]]
    assert "EMPTY_FINDINGS" in codes
    assert "OVERCONFIDENCE_WITHOUT_LIMITATIONS" in codes
    assert "UNRESOLVED_INPUT_REF" in codes
    assert "MODEL_CONFIG_MISMATCH" in codes
    assert "EVALUATION_SCORE_BELOW_ACCEPTANCE" in codes
    assert evaluation["human_approval_required"] is True


def test_very_low_score_rejected(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["confidence"] = 0.99
    result["limitations"] = []
    result["findings"] = []
    result["summary"] = "x"
    result["input_ref"] = "inputs/unknown.json"
    result["model_config_ref"] = "models/other-v9"
    result["data_quality"]["status"] = "STALE"
    evaluation = _evaluate(
        sample_run,
        config,
        "macro-analysis",
        result,
        metrics={"duration_ms": 600000, "token_usage": 40000},
    )
    assert evaluation["score"] < 70
    assert evaluation["verdict"] == "REJECTED"
    assert evaluation["accepted"] is False
    codes = [finding["code"] for finding in evaluation["findings"]]
    assert "EVALUATION_SCORE_REJECTED" in codes
    assert "INCOMPLETE_SUMMARY" in codes


def test_stale_high_confidence_calibration_penalty(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["data_quality"]["status"] = "STALE"
    evaluation = _evaluate(sample_run, config, "macro-analysis", result)
    assert evaluation["dimensions"]["uncertainty_calibration"] == 70.0
    codes = [finding["code"] for finding in evaluation["findings"]]
    assert "CONFIDENCE_NOT_CALIBRATED_TO_DATA_QUALITY" in codes
    assert evaluation["verdict"] == "CONDITIONAL"
    assert evaluation["accepted"] is True


def test_evaluation_finding_ids_are_prefixed(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["evidence_refs"] = []
    evaluation = _evaluate(sample_run, config, "macro-analysis", result)
    assert evaluation["findings"]
    assert all(
        finding["finding_id"].startswith("EVF-TASK-10001-")
        for finding in evaluation["findings"]
    )
