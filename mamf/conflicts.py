from __future__ import annotations

from typing import Any

ACTIONABLE_ACTIONS = {
    "BUY",
    "SELL",
    "INCREASE",
    "DECREASE",
    "PROPOSE_INCREASE",
    "PROPOSE_DECREASE",
    "EXECUTE_TRADE",
    "PLACE_ORDER",
}


def _task_result(task: dict[str, Any]) -> dict[str, Any]:
    result = task.get("agent_result")
    if isinstance(result, dict):
        return result
    standard = task.get("standard_report")
    if isinstance(standard, dict) and isinstance(standard.get("result"), dict):
        return standard["result"]
    return {}


def collect_upstream_blockers(tasks: list[dict[str, Any]] | dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    entries = list(tasks.values()) if isinstance(tasks, dict) else list(tasks)
    blockers: list[dict[str, Any]] = []
    for task in entries:
        if not isinstance(task, dict) or task.get("status") != "ACCEPTED":
            continue
        if task.get("role") in {"decision", "independent_verifier", "evaluator", "report"}:
            continue
        result = _task_result(task)
        if not isinstance(result, dict):
            continue
        reasons: list[str] = []
        eligibility = str(
            result.get("investment_eligibility")
            or result.get("eligibility")
            or ""
        ).strip().upper()
        if eligibility in {"BLOCKED", "NOT_ELIGIBLE", "INELIGIBLE"}:
            reasons.append(f"investment_eligibility={eligibility}")
        data_gate = result.get("data_gate")
        if isinstance(data_gate, str) and data_gate.strip().upper() != "PASS":
            reasons.append(f"data_gate={data_gate}")
        audit_gate = result.get("audit_gate")
        if isinstance(audit_gate, str) and (
            audit_gate.strip().upper().startswith("CONDITIONAL")
            or audit_gate.strip().upper() in {"FAIL", "BLOCKED"}
        ):
            reasons.append(f"audit_gate={audit_gate}")
        data_freshness = result.get("data_freshness")
        if isinstance(data_freshness, dict) and str(
            data_freshness.get("status") or ""
        ).upper() == "FAIL":
            reasons.append("data_freshness=FAIL")
        if not reasons:
            continue
        blockers.append(
            {
                "agent_id": task.get("agent_id"),
                "task_id": task.get("task_id"),
                "reasons": list(dict.fromkeys(reasons)),
                "evidence_refs": list(result.get("evidence_refs") or [])[:2],
                "decision": result.get("decision"),
                "eligibility": eligibility or None,
            }
        )
    return blockers


def format_blockers(blockers: list[dict[str, Any]]) -> str:
    parts = []
    for blocker in blockers:
        reasons = ", ".join(blocker.get("reasons") or [])
        parts.append(f"{blocker.get('agent_id')}: {reasons}")
    return "; ".join(parts)


def detect_conflicts(
    tasks: list[dict[str, Any]] | dict[str, dict[str, Any]],
    *,
    verification: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    entries = list(tasks.values()) if isinstance(tasks, dict) else list(tasks)
    by_agent = {
        str(task.get("agent_id")): task
        for task in entries
        if isinstance(task, dict) and task.get("agent_id")
    }
    conflicts: list[dict[str, Any]] = []
    blockers = collect_upstream_blockers(entries)

    decision_task = next(
        (task for task in entries if task.get("role") == "decision"),
        by_agent.get("investment-decision") or by_agent.get("idr-p1"),
    )
    decision_result = _task_result(decision_task) if decision_task else {}
    recommendation = (
        decision_result.get("recommendation")
        if isinstance(decision_result, dict)
        else {}
    )
    action = (
        str(recommendation.get("action") or "").strip().upper()
        if isinstance(recommendation, dict)
        else ""
    )
    if blockers and action in ACTIONABLE_ACTIONS:
        agent_ids = sorted({str(item.get("agent_id")) for item in blockers if item.get("agent_id")})
        conflicts.append(
            {
                "conflict_id": "SYS-001",
                "type": "UPSTREAM_BLOCKER_IGNORED",
                "severity": "CRITICAL",
                "agents": agent_ids + [str(decision_task.get("agent_id")) if decision_task else "investment-decision"],
                "description": (
                    f"Upstream eligibility/data/audit blockers exist ({format_blockers(blockers)}) "
                    f"but the decision Agent recommends {action}."
                ),
                "evidence_refs": [
                    ref
                    for item in blockers
                    for ref in (item.get("evidence_refs") or [])
                ][:4],
            }
        )

    tava_task = by_agent.get("tava-p1") or by_agent.get("tava-auditor") or next(
        (task for task in entries if task.get("role") == "independent_verifier"),
        None,
    )
    tava_result = _task_result(tava_task) if tava_task else {}
    tava_verification = (
        verification
        if isinstance(verification, dict) and verification
        else (tava_result.get("verification") if isinstance(tava_result, dict) else {})
    ) or {}
    tava_status = str(tava_verification.get("status") or "").strip().upper()
    overall_release = str(
        tava_verification.get("overall_release_verdict") or ""
    ).strip().upper()
    tava_evaluation = (
        tava_task.get("evaluation")
        if tava_task and isinstance(tava_task.get("evaluation"), dict)
        else {}
    )
    tava_conditions = {
        str(item).upper() for item in (tava_evaluation.get("conditions") or [])
    }
    tava_verdict = str(tava_evaluation.get("verdict") or "").upper()
    stale_tava = "STALE_DATA" in tava_conditions or "DATA_QUALITY_DEGRADED" in tava_conditions
    if tava_status == "PASS" and (
        overall_release in {"FAIL", "BLOCKED"}
        or stale_tava
        or tava_verdict == "CONDITIONAL"
    ):
        conflicts.append(
            {
                "conflict_id": "SYS-002",
                "type": "TAVA_PASS_WITH_STALE_OR_CONDITIONAL_EVALUATION",
                "severity": "CRITICAL",
                "agents": [str(tava_task.get("agent_id")) if tava_task else "tava-p1"],
                "description": (
                    "TAVA reported overall PASS while its own data freshness/evaluation is conditional "
                    "or its overall release verdict is not PASS."
                ),
                "evidence_refs": list(tava_result.get("evidence_refs") or [])[:2]
                if isinstance(tava_result, dict)
                else [],
            }
        )
    if tava_status == "FAIL" and action in ACTIONABLE_ACTIONS:
        conflicts.append(
            {
                "conflict_id": "SYS-001B",
                "type": "TAVA_FAIL_WITH_ACTIONABLE_DECISION",
                "severity": "CRITICAL",
                "agents": [
                    str(decision_task.get("agent_id")) if decision_task else "investment-decision",
                    str(tava_task.get("agent_id")) if tava_task else "tava-p1",
                ],
                "description": (
                    f"TAVA overall release verdict is FAIL while the decision Agent recommends {action}."
                ),
                "evidence_refs": list(tava_result.get("evidence_refs") or [])[:2]
                if isinstance(tava_result, dict)
                else [],
            }
        )

    macro_task = by_agent.get("global-macro-analysis") or by_agent.get("macro-analysis")
    macro_result = _task_result(macro_task) if macro_task else {}
    coverage = (
        macro_result.get("country_coverage")
        if isinstance(macro_result, dict) and isinstance(macro_result.get("country_coverage"), dict)
        else {}
    )
    if coverage and coverage.get("missing"):
        data_quality = macro_result.get("data_quality") if isinstance(macro_result, dict) else {}
        status = str((data_quality or {}).get("status") or "").upper()
        if status in {"OK", "GOOD", "VERIFIED", "PASS"}:
            conflicts.append(
                {
                    "conflict_id": "SYS-004",
                    "type": "MACRO_COVERAGE_QUALITY_CONFLICT",
                    "severity": "MAJOR",
                    "agents": [str(macro_task.get("agent_id")) if macro_task else "global-macro-analysis"],
                    "description": "Macro reports incomplete country coverage while declaring data_quality OK.",
                    "evidence_refs": [
                        "inputs/market-snapshot.json#macro_coverage"
                    ],
                }
            )
    return conflicts
