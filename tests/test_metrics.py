from __future__ import annotations

import copy

from mamf.manager import AgentManager

from conftest import load_example


def test_sample_metrics(config: dict, sample_run: dict, tmp_path) -> None:
    result = AgentManager(config, state_dir=tmp_path).run(sample_run)
    metrics = result["metrics"]
    assert metrics["tasks"] == 9
    assert metrics["executed"] == 9
    assert metrics["completed"] == 9
    assert metrics["accepted"] == 9
    assert metrics["success_rate"] == 1.0
    assert metrics["acceptance_rate"] == 1.0
    assert metrics["p95_execution_time_ms"] == 65000
    assert metrics["timeout_rate"] == 0.0
    assert metrics["schema_failure_rate"] == 0.0
    assert metrics["evidence_coverage"] == 1.0
    assert metrics["token_usage"] == 38600
    assert metrics["regression_rate"] == 0.0
    assert set(metrics["agents"].keys()) == {task["agent_id"] for task in result["tasks"]}
    assert metrics["agents"]["macro-analysis"]["token_usage"] == 4200
    assert metrics["agents"]["investment-decision"]["p95_execution_time_ms"] == 65000


def test_timeout_metrics_and_missing_values_not_zero(config: dict, sample_run: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["execution"]["macro-analysis"]["timeout_attempts"] = 5
    result = AgentManager(config, state_dir=tmp_path).run(data)
    macro = next(task for task in result["tasks"] if task["agent_id"] == "macro-analysis")
    assert macro["status"] == "TIMED_OUT"
    assert macro["duration_ms"] is None
    assert macro["token_usage"] is None
    metrics = result["metrics"]
    assert metrics["executed"] == 5
    assert metrics["completed"] == 4
    assert metrics["accepted"] == 4
    assert metrics["success_rate"] == 0.8
    assert metrics["timeout_rate"] == 0.2
    assert metrics["p95_execution_time_ms"] == 46000
    assert metrics["token_usage"] == 13500
    assert result["status"] == "BLOCKED"


def test_schema_failure_rate(config: dict, sample_run: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["agent_results"]["bond-analysis"] = {}
    result = AgentManager(config, state_dir=tmp_path).run(data)
    metrics = result["metrics"]
    assert metrics["executed"] == 5
    assert metrics["completed"] == 5
    assert metrics["accepted"] == 4
    assert metrics["schema_failure_rate"] == 0.2
    assert metrics["acceptance_rate"] == 0.8


def test_regression_rate_from_improvement(config: dict, sample_run: dict, examples_dir, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["improvement_proposal"] = load_example(examples_dir, "improvement_regression.json")
    result = AgentManager(config, state_dir=tmp_path).run(data)
    metrics = result["metrics"]
    assert metrics["regression_rate"] == 1.0
    assert metrics["agents"]["equity-analysis"]["regression_rate"] == 1.0
    assert metrics["agents"]["macro-analysis"]["regression_rate"] == 0.0
