from __future__ import annotations

import copy

from mamf.improvement import evaluate_proposal

from conftest import load_example


def test_approved_proposal_is_deployed(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "DEPLOYED"
    assert outcome["deployed"] is True
    assert outcome["deployment_authorized"] is True
    assert outcome["production_change_applied"] is False
    assert outcome["governance_violation"] is False
    assert outcome["benchmark_passed"] is True
    assert outcome["shadow_passed"] is True
    assert outcome["human_approved"] is True
    assert outcome["approved_by"] == ["Jane Doe"]
    assert outcome["monitor_required"] is True
    assert outcome["rollback_to"] == "1.0.0"
    assert outcome["next_version"] == "1.0.1"
    assert outcome["lifecycle"] == [
        "PROPOSED",
        "BENCHMARKED",
        "SHADOWED",
        "APPROVED",
        "DEPLOYED",
    ]


def test_regression_proposal_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_regression.json")
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "REJECTED"
    assert outcome["deployed"] is False
    assert outcome["reasons"] == ["REGRESSION_DETECTED"]
    assert outcome["lifecycle"][-1] == "REJECTED"
    assert outcome["benchmark_passed"] is False


def test_unapproved_proposal_waits_for_human(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_unapproved.json")
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "PENDING_APPROVAL"
    assert outcome["deployed"] is False
    assert outcome["deployment_authorized"] is False
    assert outcome["human_approved"] is False
    assert outcome["reasons"] == ["HUMAN_APPROVAL_REQUIRED"]
    assert "AWAITING_HUMAN_APPROVAL" in outcome["lifecycle"]


def test_unauthorized_proposal_blocked(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_unauthorized.json")
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "BLOCKED"
    assert outcome["deployed"] is False
    assert outcome["governance_violation"] is True
    violations = outcome["violations"]
    assert "UNAUTHORIZED_PRODUCTION_MODIFICATION" in violations
    assert "SELF_MODIFICATION_NOT_ALLOWED" in violations
    assert "UNAUTHORIZED_AUTHOR" in violations
    assert "UNAUTHORIZED_AUTHOR_ROLE" in violations
    assert outcome["lifecycle"][-1] == "BLOCKED"


def test_agent_approval_does_not_count_as_human(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal["approvals"] = [
        {"approver": "manager-agent", "role": "agent", "approved": True}
    ]
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "PENDING_APPROVAL"
    assert outcome["deployed"] is False
    assert outcome["human_approved"] is False


def test_immutable_rule_requires_governed_policy_change(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal["modifies_immutable_rule"] = True
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "BLOCKED"
    assert outcome["governance_violation"] is True
    assert "IMMUTABLE_RULE_PROTECTED" in outcome["violations"]

    proposal["governance_policy_change_approved"] = True
    governed = evaluate_proposal(proposal, config)
    assert governed["status"] == "DEPLOYED"
    assert governed["deployed"] is True
    assert governed["approved_by"] == ["Jane Doe"]


def test_shadow_regression_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal["shadow"] = {"passed": True, "baseline_score": 90.0, "candidate_score": 88.0}
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "REJECTED"
    assert outcome["deployed"] is False
    assert "SHADOW_REGRESSION" in outcome["reasons"]


def test_missing_shadow_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal.pop("shadow")
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "REJECTED"
    assert outcome["reasons"] == ["SHADOW_TEST_REQUIRED"]


def test_benchmark_score_regression_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal["benchmark"]["candidate_score"] = 80.0
    proposal["benchmark"]["baseline_score"] = 86.0
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "REJECTED"
    assert outcome["reasons"] == ["REGRESSION_DETECTED"]


def test_invalid_target_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal["target"] = "production_database"
    outcome = evaluate_proposal(proposal, config)
    assert outcome["status"] == "REJECTED"
    assert "INVALID_TARGET" in outcome["violations"]


def test_missing_required_fields_rejected(config: dict, examples_dir) -> None:
    proposal = load_example(examples_dir, "improvement_approved.json")
    proposal.pop("summary")
    proposal["proposal_id"] = "IMP-BROKEN"
    outcome = evaluate_proposal(proposal, config, timestamp="2026-12-26T09:00:00Z")
    assert outcome["status"] == "REJECTED"
    assert "INVALID_PROPOSAL" in outcome["violations"]
    assert outcome["evaluated_at"] == "2026-12-26T09:00:00+00:00"
