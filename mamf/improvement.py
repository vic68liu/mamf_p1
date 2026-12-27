from __future__ import annotations

from typing import Any

from .errors import InputError
from .timeutil import format_timestamp, parse_datetime

REQUIRED_PROPOSAL_FIELDS = (
    "proposal_id",
    "agent_id",
    "from_version",
    "to_version",
    "author",
    "author_role",
    "target",
    "summary",
)


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _normalize_timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return format_timestamp(parse_datetime(value))
    except (TypeError, ValueError):
        return value.strip()


def evaluate_proposal(
    proposal: Any,
    config: dict[str, Any],
    *,
    timestamp: str | None = None,
) -> dict[str, Any]:
    if not isinstance(proposal, dict):
        raise InputError("Improvement proposal must be a JSON object")

    policies = config["policies"]
    improvement = policies.get("improvement") or {}
    allowed_authors = {
        str(item).strip() for item in (improvement.get("allowed_authors") or [])
    }
    allowed_author_roles = {
        str(item).strip().lower() for item in (improvement.get("allowed_author_roles") or [])
    }
    allowed_targets = {
        str(item).strip() for item in (improvement.get("allowed_targets") or [])
    }
    human_roles = {
        str(item).strip().lower() for item in (improvement.get("human_approval_roles") or [])
    }

    proposal_id = proposal.get("proposal_id")
    if not _non_empty_string(proposal_id):
        proposal_id = "UNKNOWN"
    proposal_id = str(proposal_id).strip()

    evaluated_at = _normalize_timestamp(
        timestamp
        or proposal.get("proposal_timestamp")
        or proposal.get("timestamp")
        or proposal.get("proposed_at")
    )

    outcome: dict[str, Any] = {
        "proposal_id": proposal_id,
        "agent_id": proposal.get("agent_id"),
        "from_version": proposal.get("from_version"),
        "to_version": proposal.get("to_version"),
        "author": proposal.get("author"),
        "author_role": proposal.get("author_role"),
        "target": proposal.get("target"),
        "summary": proposal.get("summary"),
        "evaluated_at": evaluated_at,
        "status": "PROPOSED",
        "deployed": False,
        "deployment_authorized": False,
        "production_change_applied": False,
        "deployment_mode": "recorded_authorization",
        "governance_violation": False,
        "benchmark_passed": False,
        "shadow_passed": False,
        "human_approved": False,
        "approved_by": [],
        "reasons": [],
        "violations": [],
        "lifecycle": ["PROPOSED"],
        "rollback_to": proposal.get("from_version"),
        "next_version": proposal.get("to_version"),
        "monitor_required": False,
        "human_approval_required": bool(improvement.get("require_human_approval", True)),
        "priority": str(proposal.get("priority") or "medium").strip().lower() or "medium",
        "category": str(proposal.get("category") or proposal.get("target") or "").strip(),
        "problem": str(proposal.get("problem") or proposal.get("summary") or "").strip(),
        "evidence": [
            str(item).strip()
            for item in (proposal.get("evidence") or [])
            if isinstance(item, str) and item.strip()
        ]
        if isinstance(proposal.get("evidence"), list)
        else [],
        "root_cause": str(proposal.get("root_cause") or "").strip(),
        "proposed_solution": str(
            proposal.get("proposed_solution") or proposal.get("summary") or ""
        ).strip(),
        "expected_improvement": str(proposal.get("expected_improvement") or "").strip(),
        "benchmark_results": None,
        "shadow_results": None,
        "human_approval_record": None,
        "deployment_history": [],
    }

    def finish() -> dict[str, Any]:
        return outcome

    def reject(status: str, reasons: list[str], lifecycle_step: str | None = "REJECTED") -> dict[str, Any]:
        outcome["status"] = status
        outcome["reasons"].extend(reasons)
        if lifecycle_step and lifecycle_step not in outcome["lifecycle"]:
            outcome["lifecycle"].append(lifecycle_step)
        return finish()

    missing = [
        field
        for field in REQUIRED_PROPOSAL_FIELDS
        if field not in proposal or not _non_empty_string(proposal.get(field))
    ]
    if missing:
        outcome["violations"].append("INVALID_PROPOSAL")
        return reject(
            "REJECTED",
            [f"PROPOSAL_MISSING_FIELDS: {', '.join(missing)}"],
        )

    target = str(proposal["target"]).strip()
    if allowed_targets and target not in allowed_targets:
        outcome["violations"].append("INVALID_TARGET")
        return reject("REJECTED", ["INVALID_TARGET"])

    # Governance: only the Improvement Agent may propose, and never edit production
    # directly or modify its own production definition.
    unauthorized_reasons: list[str] = []
    violations: list[str] = []
    if proposal.get("direct_production_edit") is True:
        unauthorized_reasons.append("DIRECT_PRODUCTION_EDIT_FORBIDDEN")
        violations.append("UNAUTHORIZED_PRODUCTION_MODIFICATION")
    author = str(proposal["author"]).strip()
    author_role = str(proposal["author_role"]).strip().lower()
    agent_id = str(proposal["agent_id"]).strip()
    if author == agent_id:
        unauthorized_reasons.append("SELF_MODIFICATION_NOT_ALLOWED")
        violations.append("SELF_MODIFICATION_NOT_ALLOWED")
    if allowed_authors and author not in allowed_authors:
        unauthorized_reasons.append("AUTHOR_NOT_ALLOWED")
        violations.append("UNAUTHORIZED_AUTHOR")
    if allowed_author_roles and author_role not in allowed_author_roles:
        unauthorized_reasons.append("AUTHOR_ROLE_NOT_ALLOWED")
        violations.append("UNAUTHORIZED_AUTHOR_ROLE")

    if unauthorized_reasons:
        outcome["status"] = "BLOCKED"
        outcome["governance_violation"] = True
        outcome["reasons"].extend(unauthorized_reasons)
        for violation in violations:
            if violation not in outcome["violations"]:
                outcome["violations"].append(violation)
        outcome["lifecycle"].append("BLOCKED")
        return finish()

    if proposal.get("modifies_immutable_rule") is True:
        if proposal.get("governance_policy_change_approved") is not True:
            outcome["status"] = "BLOCKED"
            outcome["governance_violation"] = True
            outcome["reasons"].append("IMMUTABLE_RULE_PROTECTED")
            outcome["violations"].append("IMMUTABLE_RULE_PROTECTED")
            outcome["lifecycle"].append("BLOCKED")
            return finish()

    # Benchmark and regression tests.
    benchmark = proposal.get("benchmark")
    if not isinstance(benchmark, dict):
        return reject("REJECTED", ["BENCHMARK_MISSING"])
    outcome["benchmark_results"] = {
        "baseline_score": benchmark.get("baseline_score"),
        "candidate_score": benchmark.get("candidate_score"),
        "passed": benchmark.get("passed"),
        "regression_tests": benchmark.get("regression_tests"),
    }
    regression = benchmark.get("regression_tests")
    regression_failed = False
    if isinstance(regression, dict):
        failed_count = regression.get("failed")
        if regression.get("passed") is False:
            regression_failed = True
        if isinstance(failed_count, int) and not isinstance(failed_count, bool) and failed_count > 0:
            regression_failed = True
        if not isinstance(regression.get("passed"), bool):
            regression_failed = True
    if regression_failed:
        return reject("REJECTED", ["REGRESSION_DETECTED"])
    if benchmark.get("passed") is not True:
        return reject("REJECTED", ["BENCHMARK_FAILED"])
    if not isinstance(regression, dict) or regression.get("passed") is not True:
        return reject("REJECTED", ["REGRESSION_TESTS_MISSING"])
    baseline_score = benchmark.get("baseline_score")
    candidate_score = benchmark.get("candidate_score")
    if not _is_number(baseline_score) or not _is_number(candidate_score):
        return reject("REJECTED", ["BENCHMARK_SCORES_MISSING"])
    if float(candidate_score) < float(baseline_score):
        return reject("REJECTED", ["REGRESSION_DETECTED"])
    outcome["benchmark_passed"] = True
    outcome["lifecycle"].append("BENCHMARKED")

    # Shadow comparison.
    shadow = proposal.get("shadow")
    if not isinstance(shadow, dict):
        return reject("REJECTED", ["SHADOW_TEST_REQUIRED"])
    outcome["shadow_results"] = {
        "baseline_score": shadow.get("baseline_score"),
        "candidate_score": shadow.get("candidate_score"),
        "passed": shadow.get("passed"),
    }
    if shadow.get("passed") is not True:
        return reject("REJECTED", ["SHADOW_FAILED"])
    shadow_baseline = shadow.get("baseline_score")
    shadow_candidate = shadow.get("candidate_score")
    if not _is_number(shadow_baseline) or not _is_number(shadow_candidate):
        return reject("REJECTED", ["SHADOW_SCORES_MISSING"])
    if float(shadow_candidate) < float(shadow_baseline):
        return reject("REJECTED", ["SHADOW_REGRESSION"])
    outcome["shadow_passed"] = True
    outcome["lifecycle"].append("SHADOWED")

    # Named human approval is mandatory before deployment.
    approvals = proposal.get("approvals")
    approved_by: list[str] = []
    if isinstance(approvals, list):
        for item in approvals:
            if not isinstance(item, dict):
                continue
            if item.get("approved") is not True:
                continue
            approver = item.get("approver")
            if not _non_empty_string(approver):
                continue
            role = str(item.get("role", "")).strip().lower()
            if role and role not in human_roles and "human" not in role:
                continue
            approved_by.append(str(approver).strip())
    outcome["approved_by"] = approved_by
    outcome["human_approved"] = bool(approved_by)
    outcome["human_approval_record"] = {
        "approved": bool(approved_by),
        "approved_by": approved_by,
        "approvals": approvals if isinstance(approvals, list) else [],
    }
    require_human = bool(improvement.get("require_human_approval", True))
    if require_human and not approved_by:
        outcome["status"] = "PENDING_APPROVAL"
        outcome["reasons"].append("HUMAN_APPROVAL_REQUIRED")
        outcome["lifecycle"].append("AWAITING_HUMAN_APPROVAL")
        return finish()

    outcome["lifecycle"].append("APPROVED")
    outcome["status"] = "DEPLOYED"
    outcome["deployed"] = True
    outcome["deployment_authorized"] = True
    outcome["monitor_required"] = True
    outcome["lifecycle"].append("DEPLOYED")
    outcome["deployment_history"].append(
        {
            "status": "DEPLOYED",
            "version": outcome.get("to_version"),
            "deployed_by": "manager-agent",
            "timestamp": evaluated_at,
            "rollback_to": outcome.get("from_version"),
            "production_change_applied": False,
        }
    )
    return finish()
