from __future__ import annotations

import re
from typing import Any

PRIORITY_MAP = {
    "p1": "P1",
    "high": "P1",
    "critical": "P1",
    "p2": "P2",
    "medium": "P2",
    "p3": "P3",
    "low": "P3",
}


def _normalize(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _priority(value: Any, severity: Any = None) -> str:
    raw = str(value or "").strip().lower()
    if raw in PRIORITY_MAP:
        return PRIORITY_MAP[raw]
    severity_text = str(severity or "").strip().upper()
    if severity_text == "CRITICAL":
        return "P1"
    if severity_text in {"MAJOR", "HIGH"}:
        return "P2"
    return "P3"


def _evidence_list(value: Any, fallback: list[str] | None = None) -> list[str]:
    if isinstance(value, list):
        items = [str(item).strip() for item in value if str(item).strip()]
        if items:
            return items
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return list(fallback or [])


def _issue_from_item(
    item: Any,
    *,
    task: dict[str, Any],
    timestamp: str | None,
) -> dict[str, Any] | None:
    agent_result = task.get("agent_result") if isinstance(task.get("agent_result"), dict) else {}
    fallback_evidence = _evidence_list(agent_result.get("evidence_refs"))
    if isinstance(item, dict):
        description = (
            item.get("description")
            or item.get("issue")
            or item.get("statement")
            or item.get("problem")
        )
        if not str(description or "").strip():
            return None
        code = str(item.get("code") or "AGENT_ISSUE").strip()
        severity = str(item.get("severity") or "MAJOR").strip().upper()
        evidence = _evidence_list(
            item.get("evidence") or item.get("evidence_refs") or item.get("evidence_ref"),
            fallback_evidence,
        )
        priority = _priority(item.get("priority"), severity)
        source = str(item.get("source") or "agent_report")
    elif str(item or "").strip():
        description = str(item).strip()
        code = "AGENT_ISSUE"
        severity = "MAJOR"
        evidence = fallback_evidence
        priority = "P3"
        source = "agent_report"
    else:
        return None
    return {
        "issue_id": None,
        "round_id": task.get("_round_id"),
        "agent_id": task.get("agent_id"),
        "agent_version": task.get("agent_version"),
        "code": code,
        "description": str(description).strip(),
        "severity": severity,
        "priority": priority,
        "evidence": evidence,
        "status": "OPEN",
        "source": source,
        "detected_at": timestamp,
    }


def _collect_issues(
    tasks: list[dict[str, Any]],
    round_id: str,
    timestamp: str | None,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_issue(issue: dict[str, Any] | None) -> None:
        if not issue:
            return
        key = (str(issue.get("agent_id")), _normalize(issue.get("description")))
        if key in seen:
            return
        seen.add(key)
        issue["round_id"] = round_id
        issue["issue_id"] = f"ISS-{round_id}-{len(issues) + 1:02d}"
        issues.append(issue)

    for task in tasks:
        task_with_round = dict(task)
        task_with_round["_round_id"] = round_id
        standard_report = task.get("standard_report")
        sources: list[Any] = []
        if isinstance(standard_report, dict):
            sources.append(standard_report.get("issues"))
        agent_result = task.get("agent_result")
        if isinstance(agent_result, dict):
            sources.append(agent_result.get("issues"))
        if isinstance(agent_result, dict) and task.get("role") == "evaluator":
            evaluations = agent_result.get("agent_evaluations")
            if isinstance(evaluations, list):
                for evaluation in evaluations:
                    if not isinstance(evaluation, dict):
                        continue
                    evaluator_agent = evaluation.get("agent_id")
                    if not evaluator_agent:
                        continue
                    for key in ("issues", "weaknesses"):
                        raw_items = evaluation.get(key)
                        if not isinstance(raw_items, list):
                            continue
                        for raw_item in raw_items:
                            issue = _issue_from_item(
                                raw_item,
                                task={**task_with_round, "agent_id": evaluator_agent, "_round_id": round_id},
                                timestamp=timestamp,
                            )
                            if issue:
                                issue["source"] = "self-reinforcement-evaluator"
                                issue["code"] = issue["code"] if issue["code"] != "AGENT_ISSUE" else "EVALUATOR_WEAKNESS"
                                add_issue(issue)
        for raw_list in sources:
            if not isinstance(raw_list, list):
                continue
            for raw_item in raw_list:
                add_issue(_issue_from_item(raw_item, task=task_with_round, timestamp=timestamp))
    return issues


def _extract_management_improvement_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    extracted: list[dict[str, Any]] = []
    for task in tasks:
        agent_result = task.get("agent_result")
        if not isinstance(agent_result, dict):
            continue
        candidates = []
        if isinstance(agent_result.get("improvement_tasks"), list):
            candidates.append(agent_result["improvement_tasks"])
        report = agent_result.get("report")
        if isinstance(report, dict) and isinstance(report.get("improvement_tasks"), list):
            candidates.append(report["improvement_tasks"])
        for candidate in candidates:
            for item in candidate:
                if isinstance(item, dict):
                    extracted.append(item)
            if extracted:
                return extracted
    return extracted


def _task_agent_id(raw_task: dict[str, Any]) -> str | None:
    value = raw_task.get("agent_id") or raw_task.get("affected_agent") or raw_task.get("owner")
    return str(value).strip() if value else None


def _build_task_from_management_item(
    raw_task: dict[str, Any],
    *,
    issue: dict[str, Any] | None,
    task_lookup: dict[str, dict[str, Any]],
    round_id: str,
    index: int,
    timestamp: str | None,
) -> dict[str, Any]:
    agent_id = _task_agent_id(raw_task) or (issue or {}).get("agent_id")
    affected_task = task_lookup.get(str(agent_id)) if agent_id else None
    agent_version = (
        raw_task.get("agent_version")
        or raw_task.get("from_version")
        or (affected_task or {}).get("agent_version")
        or (issue or {}).get("agent_version")
    )
    problem = (
        raw_task.get("problem")
        or raw_task.get("issue")
        or raw_task.get("description")
        or (issue or {}).get("description")
        or raw_task.get("summary")
        or ""
    )
    proposed_change = (
        raw_task.get("proposed_change")
        or raw_task.get("proposed_solution")
        or raw_task.get("improvement_task")
        or raw_task.get("action")
        or raw_task.get("summary")
        or f"Investigate and improve: {problem}"
    )
    priority = _priority(raw_task.get("priority"), (issue or {}).get("severity"))
    category = (
        raw_task.get("category")
        or raw_task.get("type")
        or "Improvement"
    )
    accepted_criteria = raw_task.get("acceptance_criteria")
    if not isinstance(accepted_criteria, list):
        accepted_criteria = [
            "Issue is resolved and validated by the next governed analysis round.",
            "No regression in evaluation score or TAVA verdict.",
        ]
    regression_tests = raw_task.get("regression_tests")
    if not isinstance(regression_tests, list):
        regression_tests = ["Replay historical case covering the reported issue."]
    return {
        "task_id": str(raw_task.get("task_id") or f"IMPTASK-{round_id}-{index:02d}"),
        "issue_id": (issue or {}).get("issue_id"),
        "linked_issue_ids": [(issue or {}).get("issue_id")] if issue else [],
        "round_id": round_id,
        "source_round_id": round_id,
        "agent_id": agent_id,
        "agent_version": agent_version,
        "owner": agent_id,
        "priority": priority,
        "category": category,
        "problem": str(problem).strip(),
        "evidence": _evidence_list(
            raw_task.get("evidence"),
            _evidence_list((issue or {}).get("evidence")),
        ),
        "root_cause": str(
            raw_task.get("root_cause")
            or "Root-cause hypothesis requires validation in the improvement workflow."
        ).strip(),
        "proposed_change": str(proposed_change).strip(),
        "acceptance_criteria": [str(item).strip() for item in accepted_criteria if str(item).strip()],
        "regression_tests": [str(item).strip() for item in regression_tests if str(item).strip()],
        "expected_improvement": str(
            raw_task.get("expected_improvement")
            or "Improve quality, completeness, reliability or evidence coverage on the affected issue."
        ).strip(),
        "approval_status": str(raw_task.get("approval_status") or "AWAITING_HUMAN_APPROVAL"),
        "status": str(raw_task.get("status") or "PROPOSED"),
        "human_approval_required": True,
        "created_at": timestamp,
    }


def build_round_improvement_records(
    tasks: list[dict[str, Any]],
    *,
    round_id: str,
    timestamp: str | None,
) -> dict[str, Any]:
    issues = _collect_issues(tasks, round_id, timestamp)
    task_lookup = {str(task.get("agent_id")): task for task in tasks}
    management_items = _extract_management_improvement_tasks(tasks)

    improvement_tasks: list[dict[str, Any]] = []
    if management_items:
        unmatched_issues = list(issues)
        for index, raw_task in enumerate(management_items, start=1):
            agent_id = _task_agent_id(raw_task)
            linked_issue_id = raw_task.get("issue_id")
            issue = None
            if linked_issue_id:
                issue = next(
                    (item for item in issues if item.get("issue_id") == linked_issue_id),
                    None,
                )
            if issue is None and agent_id:
                issue = next(
                    (
                        item
                        for item in unmatched_issues
                        if item.get("agent_id") == agent_id
                    ),
                    None,
                )
            if issue is None:
                issue_text = (
                    raw_task.get("problem")
                    or raw_task.get("issue")
                    or raw_task.get("description")
                    or raw_task.get("summary")
                )
                if issue_text:
                    issue = {
                        "issue_id": f"ISS-{round_id}-{len(issues) + 1:02d}",
                        "round_id": round_id,
                        "agent_id": agent_id,
                        "agent_version": (task_lookup.get(str(agent_id)) or {}).get("agent_version"),
                        "code": str(raw_task.get("category") or raw_task.get("type") or "IMPROVEMENT_ISSUE").upper().replace(" ", "_"),
                        "description": str(issue_text).strip(),
                        "severity": str(raw_task.get("severity") or "MAJOR").upper(),
                        "priority": _priority(raw_task.get("priority")),
                        "evidence": _evidence_list(raw_task.get("evidence")),
                        "status": "OPEN",
                        "source": "management_agent",
                        "detected_at": timestamp,
                    }
                    issues.append(issue)
            if issue in unmatched_issues:
                unmatched_issues.remove(issue)
            improvement_tasks.append(
                _build_task_from_management_item(
                    raw_task,
                    issue=issue,
                    task_lookup=task_lookup,
                    round_id=round_id,
                    index=index,
                    timestamp=timestamp,
                )
            )
    else:
        for index, issue in enumerate(issues, start=1):
            raw_task = {
                "agent_id": issue.get("agent_id"),
                "agent_version": issue.get("agent_version"),
                "priority": issue.get("priority"),
                "category": "Improvement",
                "problem": issue.get("description"),
                "evidence": issue.get("evidence"),
                "proposed_change": f"Address the reported issue: {issue.get('description')}",
                "acceptance_criteria": [
                    "Issue is resolved and verified in the next governed round.",
                    "TAVA verification does not return FAIL.",
                ],
                "regression_tests": [
                    "Replay the case that generated the issue and confirm no regression."
                ],
                "expected_improvement": "Reduce recurring issues for the affected Agent.",
                "approval_status": "AWAITING_HUMAN_APPROVAL",
                "status": "PROPOSED",
            }
            improvement_tasks.append(
                _build_task_from_management_item(
                    raw_task,
                    issue=issue,
                    task_lookup=task_lookup,
                    round_id=round_id,
                    index=index,
                    timestamp=timestamp,
                )
            )

    return {
        "issues": issues,
        "improvement_tasks": improvement_tasks,
    }
