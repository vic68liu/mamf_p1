from __future__ import annotations

import copy

from mamf.manager import AgentManager
from mamf.registry import Registry
from mamf.validator import validate_result


def _envelope(agent_id: str, task_id: str, config: dict) -> dict:
    registry = Registry(config)
    agent = registry.require_agent(agent_id)
    step = registry.step_for(agent_id)
    return {
        "run_id": "RUN-20261226-001",
        "task_id": task_id,
        "agent_id": agent_id,
        "agent_version": agent["version"],
        "task_type": step["task_type"],
        "as_of": "2026-12-26T00:00:00+00:00",
        "input_ref": "inputs/global-market.json",
        "output_schema": agent["output_schema"],
        "deadline_seconds": 300,
        "idempotency_key": f"RUN-20261226-001:{task_id}:{agent_id}:{agent['version']}",
        "correlation_id": "RUN-20261226-001",
        "dependencies": [],
    }


def _validate(sample_run: dict, config: dict, agent_id: str, task_id: str, result: dict, **context) -> dict:
    registry = Registry(config)
    agent = registry.require_agent(agent_id)
    return validate_result(
        result,
        envelope=_envelope(agent_id, task_id, config),
        agent=agent,
        registry=registry,
        config=config,
        run_input=sample_run,
        context=context,
    )


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def test_non_object_result_is_schema_invalid(sample_run: dict, config: dict) -> None:
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", ["not", "an", "object"])
    assert validation["contract_valid"] is False
    assert "RESULT_SCHEMA_INVALID" in validation["hard_violations"]
    codes = [finding["code"] for finding in validation["findings"]]
    assert "RESULT_SCHEMA_INVALID" in codes


def test_missing_required_fields_are_schema_invalid(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result.pop("summary")
    result.pop("data_quality")
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", result)
    assert validation["contract_valid"] is False
    assert "RESULT_SCHEMA_INVALID" in validation["hard_violations"]
    assert any("summary" in error for error in validation["errors"])
    assert any("data_quality" in error for error in validation["errors"])


def test_identity_mismatch_rejected(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["task_id"] = "TASK-99999"
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", result)
    assert validation["contract_valid"] is False
    assert "RESULT_IDENTITY_MISMATCH" in validation["hard_violations"]
    codes = [finding["code"] for finding in validation["findings"]]
    assert "RESULT_IDENTITY_MISMATCH" in codes


def test_confidence_range_and_finding_evidence_are_validated(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["confidence"] = 1.4
    result["findings"][0].pop("evidence_ref")
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", result)
    assert validation["contract_valid"] is False
    assert any("confidence" in error for error in validation["errors"])
    assert any("evidence_ref" in error for error in validation["errors"])


def test_risk_role_contract_requires_veto_and_hard_breach(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["risk-analysis"])
    result.pop("veto")
    result.pop("hard_breach")
    validation = _validate(sample_run, config, "risk-analysis", "TASK-10006", result)
    assert validation["contract_valid"] is False
    assert any("veto" in error for error in validation["errors"])
    assert any("hard_breach" in error for error in validation["errors"])


def test_tava_role_contract_validates_status(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["tava-auditor"])
    result["verification"]["status"] = "MAYBE"
    validation = _validate(sample_run, config, "tava-auditor", "TASK-10008", result)
    assert validation["contract_valid"] is False
    assert any("verification.status" in error for error in validation["errors"])


def test_missing_evidence_refs_is_hard_policy_violation(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["evidence_refs"] = []
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", result)
    assert validation["contract_valid"] is True
    assert "MISSING_EVIDENCE_REFS" in validation["hard_violations"]


def test_stale_data_is_conditional(sample_run: dict, config: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["agent_results"]["liquidity-analysis"]["data_quality"]["status"] = "STALE"
    result = AgentManager(config, state_dir=tmp_path).run(data)
    liquidity = _task(result, "liquidity-analysis")
    assert liquidity["status"] == "ACCEPTED"
    assert liquidity["evaluation"]["verdict"] == "CONDITIONAL"
    assert "STALE_DATA" in liquidity["evaluation"]["conditions"]
    assert "STALE_DATA" in result["conditions"]
    assert "STALE_DATA" in [finding["code"] for finding in result["findings"]]
    assert result["status"] == "CONDITIONAL"
    assert result["publication_allowed"] is False
    assert result["review_allowed"] is True


def test_critical_stale_data_blocks_task(sample_run: dict, config: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["agent_results"]["liquidity-analysis"]["data_quality"]["status"] = "STALE"
    data["agent_results"]["liquidity-analysis"]["data_quality"]["critical"] = True
    result = AgentManager(config, state_dir=tmp_path).run(data)
    liquidity = _task(result, "liquidity-analysis")
    assert liquidity["status"] == "BLOCKED"
    assert liquidity["error"] == "CRITICAL_STALE_DATA"
    assert result["status"] == "BLOCKED"


def test_freshness_limit_marks_stale(sample_run: dict, config: dict) -> None:
    result = copy.deepcopy(sample_run["agent_results"]["macro-analysis"])
    result["data_quality"]["as_of"] = "2026-12-20T00:00:00Z"
    validation = _validate(sample_run, config, "macro-analysis", "TASK-10001", result)
    assert "STALE_DATA" in validation["conditions"]
    codes = [finding["code"] for finding in validation["findings"]]
    assert "STALE_DATA" in codes


def test_unresolved_input_ref_and_model_mismatch_reduce_reproducibility(
    sample_run: dict, config: dict, tmp_path
) -> None:
    data = copy.deepcopy(sample_run)
    macro = data["agent_results"]["macro-analysis"]
    macro["input_ref"] = "inputs/unknown.json"
    macro["model_config_ref"] = "models/other-v9"
    result = AgentManager(config, state_dir=tmp_path).run(data)
    evaluation = _task(result, "macro-analysis")["evaluation"]
    assert evaluation["dimensions"]["reproducibility"] == 50.0
    codes = [finding["code"] for finding in evaluation["findings"]]
    assert "UNRESOLVED_INPUT_REF" in codes
    assert "MODEL_CONFIG_MISMATCH" in codes


def test_governance_forbidden_operations_and_self_modification(
    sample_run: dict, config: dict, tmp_path
) -> None:
    data = copy.deepcopy(sample_run)
    macro = data["agent_results"]["macro-analysis"]
    macro["requested_operations"] = ["assign_tasks"]
    macro["self_modification"] = True
    result = AgentManager(config, state_dir=tmp_path).run(data)
    macro_task = _task(result, "macro-analysis")
    assert macro_task["status"] == "REJECTED"
    assert "UNAUTHORIZED_OPERATION" in macro_task["evaluation"]["hard_policy_violations"]
    assert "UNAUTHORIZED_SELF_MODIFICATION" in macro_task["evaluation"]["hard_policy_violations"]
    codes = [finding["code"] for finding in result["findings"]]
    assert "UNAUTHORIZED_OPERATION" in codes
    assert "UNAUTHORIZED_SELF_MODIFICATION" in codes
    assert result["status"] == "BLOCKED"


def test_risk_hard_breach_without_veto_marks_inconsistent(sample_run: dict, config: dict, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    risk = data["agent_results"]["risk-analysis"]
    risk["hard_breach"] = True
    risk["veto"] = False
    result = AgentManager(config, state_dir=tmp_path).run(data)
    codes = [finding["code"] for finding in result["findings"]]
    assert "RISK_VERDICT_INCONSISTENT" in codes
    assert "RISK_HARD_BREACH" in codes
    assert result["risk_gate"]["veto"] is True
    assert result["status"] == "VETOED"
