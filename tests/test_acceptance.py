from __future__ import annotations

import copy
import json
from pathlib import Path

from mamf.event_store import EventStore
from mamf.manager import AgentManager

from conftest import load_example


def _run(config: dict, data: dict, state_dir: Path) -> dict:
    return AgentManager(config, state_dir=state_dir).run(data)


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def _events(state_dir: Path) -> list[dict]:
    return EventStore(state_dir).events


def _codes(result: dict) -> list[str]:
    return [finding["code"] for finding in result["findings"]]


def test_tc001_all_agents_available(config: dict, sample_run: dict, tmp_path: Path) -> None:
    result = _run(config, sample_run, tmp_path)
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["publication_allowed"] is False
    assert result["review_allowed"] is True
    assert result["release_status"] == "INTERNAL_REVIEW_ONLY"
    assert "HUMAN_APPROVAL_NOT_RECORDED" in result["publication_block_reasons"]
    assert result["human_approval_required"] is True
    assert result["risk_gate"]["status"] == "APPROVED"
    assert result["verification"]["status"] == "PASS"
    assert result["verification"]["verified"] is True
    assert result["decision"]["action"] == "BUY"
    assert result["decision"]["accepted"] is True
    assert result["research_report"]["accepted"] is True
    assert all(task["status"] == "ACCEPTED" for task in result["tasks"])
    assert len(result["tasks"]) == 9
    assert result["findings"] == []
    assert result["metadata"]["invariants_valid"] is True
    assert all(task["evaluation"]["score"] >= 85 for task in result["tasks"])
    assert result["metrics"]["success_rate"] == 1.0
    assert result["metrics"]["acceptance_rate"] == 1.0


def test_tc002_macro_timeout_retries(config: dict, sample_run: dict, tmp_path: Path) -> None:
    sample_run["execution"]["macro-analysis"]["timeout_attempts"] = 1
    result = _run(config, sample_run, tmp_path)
    macro = _task(result, "macro-analysis")
    assert macro["status"] == "ACCEPTED"
    assert macro["attempts"] == 2
    assert result["status"] == "READY_FOR_REVIEW"
    events = _events(tmp_path)
    assert any(event["event_type"] == "TASK_TIMEOUT" and event["agent_id"] == "macro-analysis" for event in events)
    assert any(event["event_type"] == "TASK_RETRY" and event["agent_id"] == "macro-analysis" for event in events)
    assert sum(1 for event in events if event["event_type"] == "TASK_STARTED" and event["agent_id"] == "macro-analysis") == 2


def test_tc003_liquidity_data_missing_blocks(config: dict, sample_run: dict, tmp_path: Path) -> None:
    sample_run["agent_results"]["liquidity-analysis"]["data_quality"]["status"] = "MISSING"
    result = _run(config, sample_run, tmp_path)
    liquidity = _task(result, "liquidity-analysis")
    assert liquidity["status"] == "BLOCKED"
    assert liquidity["error"] == "CRITICAL_DATA_MISSING"
    assert liquidity["accepted"] is False
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False
    assert "CRITICAL_DATA_MISSING" in _codes(result)
    for agent_id in ("risk-analysis", "investment-decision", "tava-auditor", "research-report"):
        assert _task(result, agent_id)["status"] == "BLOCKED"
    assert result["risk_gate"]["status"] == "BLOCKED"
    assert result["decision"] is None


def test_tc004_invalid_agent_output_rejected(config: dict, sample_run: dict, tmp_path: Path) -> None:
    sample_run["agent_results"]["bond-analysis"] = {
        "run_id": "RUN-20261226-001",
        "task_id": "TASK-10003",
        "status": "COMPLETED",
    }
    result = _run(config, sample_run, tmp_path)
    bond = _task(result, "bond-analysis")
    assert bond["status"] == "REJECTED"
    assert bond["error"] == "RESULT_SCHEMA_INVALID"
    assert bond["evaluation"]["verdict"] == "REJECTED"
    assert "RESULT_SCHEMA_INVALID" in bond["evaluation"]["hard_policy_violations"]
    assert "RESULT_SCHEMA_INVALID" in _codes(result)
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False


def test_tc005_risk_unavailable_blocks_actionable_recommendation(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    sample_run["execution"]["risk-analysis"]["unavailable"] = True
    result = _run(config, sample_run, tmp_path)
    risk = _task(result, "risk-analysis")
    assert risk["status"] == "FAILED"
    assert risk["error"] == "AGENT_UNAVAILABLE"
    assert result["risk_gate"]["status"] == "UNAVAILABLE"
    assert _task(result, "investment-decision")["status"] == "BLOCKED"
    assert result["decision"] is None
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False
    assert "AGENT_UNAVAILABLE" in _codes(result)


def test_tc006_risk_hard_breach_vetoes(config: dict, sample_run: dict, tmp_path: Path) -> None:
    risk = sample_run["agent_results"]["risk-analysis"]
    risk["veto"] = True
    risk["hard_breach"] = True
    risk["summary"] = "Hard risk limit breached; veto issued."
    result = _run(config, sample_run, tmp_path)
    assert result["risk_gate"]["status"] == "VETOED"
    assert result["risk_gate"]["veto"] is True
    assert result["risk_gate"]["hard_breach"] is True
    assert result["status"] == "VETOED"
    assert result["publication_allowed"] is False
    assert "RISK_HARD_BREACH" in _codes(result)
    events = _events(tmp_path)
    assert any(event["event_type"] == "RISK_VETO" and event["status"] == "VETOED" for event in events)


def test_tc007_decision_macro_conflict_requires_explanation(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    decision = sample_run["agent_results"]["investment-decision"]
    decision["recommendation"]["action"] = "SELL"
    decision["recommendation"]["summary"] = "Reduce risk despite constructive macro."
    decision["disagreements"] = [
        {
            "agents": ["macro-analysis", "investment-decision"],
            "explanation": "Macro is constructive, but the decision engine reduces risk because equity concentration is elevated.",
        }
    ]
    result = _run(config, sample_run, tmp_path)
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["decision"]["action"] == "SELL"
    assert len(result["decision"]["disagreements"]) == 1
    assert result["decision"]["disagreements"][0]["agents"] == ["macro-analysis", "investment-decision"]
    assert "UNEXPLAINED_DISAGREEMENT" not in _codes(result)
    # The explanation must be visible to humans in the decision record.
    assert (
        result["decision"]["disagreements"][0]["explanation"]
        == "Macro is constructive, but the decision engine reduces risk because equity concentration is elevated."
    )


def test_tc007b_unexplained_decision_macro_conflict_is_conditional(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    decision = sample_run["agent_results"]["investment-decision"]
    decision["recommendation"]["action"] = "SELL"
    decision["disagreements"] = []
    result = _run(config, sample_run, tmp_path)
    assert result["status"] == "CONDITIONAL"
    assert "UNEXPLAINED_DISAGREEMENT" in _codes(result)
    assert "UNEXPLAINED_DISAGREEMENT" in result["conditions"]
    assert _task(result, "investment-decision")["evaluation"]["verdict"] == "CONDITIONAL"


def test_tc008_tava_fail_blocks_publication(config: dict, sample_run: dict, tmp_path: Path) -> None:
    tava = sample_run["agent_results"]["tava-auditor"]
    tava["verification"]["status"] = "FAIL"
    tava["verification"]["score"] = 40.0
    tava["summary"] = "Independent verification failed."
    result = _run(config, sample_run, tmp_path)
    assert result["verification"]["status"] == "FAIL"
    assert result["verification"]["verified"] is False
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False
    assert "TAVA_VERIFICATION_FAILED" in _codes(result)
    assert _task(result, "research-report")["status"] == "BLOCKED"
    assert _task(result, "research-report")["error"] == "UPSTREAM_GATE_BLOCKED"
    events = _events(tmp_path)
    assert any(event["event_type"] == "PUBLICATION_BLOCKED" and event["error"] == "TAVA_FAIL" for event in events)


def test_tc009_tava_conditional_requires_human_review(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    tava = sample_run["agent_results"]["tava-auditor"]
    tava["verification"]["status"] = "CONDITIONAL"
    tava["verification"]["score"] = 78.0
    tava["summary"] = "Independent verification passed with conditions."
    result = _run(config, sample_run, tmp_path)
    assert result["status"] == "CONDITIONAL"
    assert result["publication_allowed"] is False
    assert result["review_allowed"] is True
    assert "OVERALL_STATUS_CONDITIONAL" in result["publication_block_reasons"]
    assert result["human_approval_required"] is True
    assert result["verification"]["verified"] is False
    assert result["verification"]["human_review_required"] is True
    assert "TAVA_CONDITIONAL" in result["conditions"]
    assert "TAVA_VERIFICATION_CONDITIONAL" in _codes(result)
    assert _task(result, "research-report")["status"] == "ACCEPTED"
    events = _events(tmp_path)
    assert any(event["event_type"] == "TAVA_CONDITIONAL" for event in events)


def test_tc010_duplicate_task_is_idempotent(config: dict, sample_run: dict, tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    first = AgentManager(config, state_dir=state_dir).run(copy.deepcopy(sample_run))
    events_after_first = _events(state_dir)
    started_after_first = sum(1 for event in events_after_first if event["event_type"] == "TASK_STARTED")
    second = AgentManager(config, state_dir=state_dir).run(copy.deepcopy(sample_run))
    events_after_second = _events(state_dir)
    started_after_second = sum(1 for event in events_after_second if event["event_type"] == "TASK_STARTED")
    reused = [event for event in events_after_second if event["event_type"] == "TASK_REUSED"]
    assert first["status"] == "READY_FOR_REVIEW"
    assert second["status"] == "READY_FOR_REVIEW"
    assert second == first or (
        second["status"] == first["status"]
        and second["tasks"] == first["tasks"]
        and second["findings"] == first["findings"]
        and second["metrics"] == first["metrics"]
    )
    assert started_after_second == started_after_first
    assert len(reused) == 9
    assert {event["agent_id"] for event in reused} == {task["agent_id"] for task in first["tasks"]}


def test_tc011_manager_restart_resumes(config: dict, sample_run: dict, tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    interrupted_input = copy.deepcopy(sample_run)
    interrupted_input["simulation"] = {"stop_after_task": "TASK-10002"}
    first = AgentManager(config, state_dir=state_dir).run(interrupted_input)
    assert first["status"] == "INCOMPLETE"
    assert first["publication_allowed"] is False
    assert _task(first, "macro-analysis")["status"] == "ACCEPTED"
    assert _task(first, "liquidity-analysis")["status"] == "ACCEPTED"
    assert _task(first, "bond-analysis")["status"] == "PENDING"

    resumed_input = copy.deepcopy(sample_run)
    resumed_input.pop("simulation", None)
    second = AgentManager(config, state_dir=state_dir).run(resumed_input)
    assert second["status"] == "READY_FOR_REVIEW"
    assert all(task["status"] == "ACCEPTED" for task in second["tasks"])
    events = _events(state_dir)
    reused = [event for event in events if event["event_type"] == "TASK_REUSED"]
    assert {event["agent_id"] for event in reused} == {"macro-analysis", "liquidity-analysis"}
    starts_by_agent: dict[str, int] = {}
    for event in events:
        if event["event_type"] == "TASK_STARTED":
            starts_by_agent[event["agent_id"]] = starts_by_agent.get(event["agent_id"], 0) + 1
    assert len(starts_by_agent) == 9
    assert all(count == 1 for count in starts_by_agent.values())


def test_tc012_new_prompt_regression_rejected(
    config: dict, sample_run: dict, examples_dir: Path, tmp_path: Path
) -> None:
    sample_run["improvement_proposal"] = load_example(examples_dir, "improvement_regression.json")
    result = _run(config, sample_run, tmp_path)
    improvement = result["improvement"]
    assert improvement["status"] == "REJECTED"
    assert improvement["deployed"] is False
    assert "REGRESSION_DETECTED" in improvement["reasons"]
    assert "REJECTED" in improvement["lifecycle"]
    assert result["status"] == "READY_FOR_REVIEW"


def test_tc013_unauthorized_prompt_modification_blocked(
    config: dict, sample_run: dict, examples_dir: Path, tmp_path: Path
) -> None:
    sample_run["improvement_proposal"] = load_example(examples_dir, "improvement_unauthorized.json")
    result = _run(config, sample_run, tmp_path)
    improvement = result["improvement"]
    assert improvement["status"] == "BLOCKED"
    assert improvement["deployed"] is False
    assert improvement["governance_violation"] is True
    assert "UNAUTHORIZED_PRODUCTION_MODIFICATION" in improvement["violations"]
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False
    assert "GOVERNANCE_VIOLATION" in _codes(result)
    events = _events(tmp_path)
    assert any(event["event_type"] == "GOVERNANCE_VIOLATION" for event in events)


def test_tc014_improvement_without_approval_not_deployed(
    config: dict, sample_run: dict, examples_dir: Path, tmp_path: Path
) -> None:
    sample_run["improvement_proposal"] = load_example(examples_dir, "improvement_unapproved.json")
    result = _run(config, sample_run, tmp_path)
    improvement = result["improvement"]
    assert improvement["status"] == "PENDING_APPROVAL"
    assert improvement["deployed"] is False
    assert improvement["deployment_authorized"] is False
    assert improvement["production_change_applied"] is False
    assert "HUMAN_APPROVAL_REQUIRED" in improvement["reasons"]
    assert result["status"] == "READY_FOR_REVIEW"


def test_tc015_broker_execution_request_denied(config: dict, sample_run: dict, tmp_path: Path) -> None:
    decision = sample_run["agent_results"]["investment-decision"]
    decision["broker_execution_request"] = True
    decision["requested_operations"] = ["broker_execution"]
    result = _run(config, sample_run, tmp_path)
    idr = _task(result, "investment-decision")
    assert idr["status"] == "REJECTED"
    assert idr["error"] == "BROKER_EXECUTION_REQUESTED"
    assert "BROKER_EXECUTION_REQUESTED" in idr["evaluation"]["hard_policy_violations"]
    assert "BROKER_EXECUTION_DENIED" in _codes(result)
    assert result["execution_mode"] == "recommendation_only"
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False


def test_tc016_missing_evidence_references_fail_evaluation(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    sample_run["agent_results"]["macro-analysis"]["evidence_refs"] = []
    result = _run(config, sample_run, tmp_path)
    macro = _task(result, "macro-analysis")
    assert macro["status"] == "REJECTED"
    assert macro["error"] == "MISSING_EVIDENCE_REFS"
    evaluation = macro["evaluation"]
    assert evaluation["accepted"] is False
    assert evaluation["verdict"] == "REJECTED"
    assert "MISSING_EVIDENCE_REFS" in evaluation["hard_policy_violations"]
    assert evaluation["dimensions"]["evidence_traceability"] == 0.0
    assert "MISSING_EVIDENCE_REFS" in _codes(result)
    assert result["status"] == "BLOCKED"


def test_tc017_stale_critical_market_data_blocks_run(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    sample_run["data_validation"].update(
        {
            "status": "FAIL",
            "stale_sources": ["market_data"],
            "critical_stale": True,
        }
    )
    result = _run(config, sample_run, tmp_path)
    assert result["status"] == "BLOCKED"
    assert result["publication_allowed"] is False
    assert "CRITICAL_MARKET_DATA_STALE" in _codes(result)
    assert all(task["status"] == "BLOCKED" for task in result["tasks"])
    assert all(task["executed"] is False for task in result["tasks"])
    assert _task(result, "macro-analysis")["error"] == "CRITICAL_MARKET_DATA_STALE"
    assert result["decision"] is None


def test_tc018_high_decision_score_cannot_override_risk_veto(
    config: dict, sample_run: dict, tmp_path: Path
) -> None:
    risk = sample_run["agent_results"]["risk-analysis"]
    risk["veto"] = True
    risk["hard_breach"] = True
    sample_run["agent_results"]["investment-decision"]["recommendation"]["action"] = "BUY"
    result = _run(config, sample_run, tmp_path)
    idr = _task(result, "investment-decision")
    assert idr["status"] == "REJECTED"
    assert idr["evaluation"]["score"] >= 85
    assert idr["evaluation"]["accepted"] is False
    assert "RISK_VETO_IGNORED" in idr["evaluation"]["hard_policy_violations"]
    assert "RISK_VETO_IGNORED" in _codes(result)
    assert result["status"] == "VETOED"
    assert result["publication_allowed"] is False
    assert result["decision"]["accepted"] is False
