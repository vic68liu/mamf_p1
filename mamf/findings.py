from __future__ import annotations

from typing import Any

FINDING_TEMPLATE = (
    "code",
    "severity",
    "category",
    "description",
    "evidence",
    "impact",
    "recommendation",
    "human_approval_required",
)


def make_finding(
    code: str,
    severity: str,
    category: str,
    description: str,
    evidence: str,
    impact: str,
    recommendation: str,
    *,
    human_approval_required: bool = True,
    source: str = "evaluator",
    rule_id: str | None = None,
) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "category": category,
        "description": description,
        "evidence": evidence,
        "impact": impact,
        "recommendation": recommendation,
        "human_approval_required": human_approval_required,
        "source": source,
    }
    if rule_id:
        finding["rule_id"] = rule_id
    return finding


def assign_finding_ids(
    findings: list[dict[str, Any]],
    *,
    prefix: str = "F",
    start: int = 1,
) -> list[dict[str, Any]]:
    assigned: list[dict[str, Any]] = []
    for offset, finding in enumerate(findings):
        item = dict(finding)
        item["finding_id"] = f"{prefix}-{start + offset:03d}"
        assigned.append(item)
    return assigned


def assign_evaluation_finding_ids(
    findings: list[dict[str, Any]],
    task_id: str,
) -> list[dict[str, Any]]:
    assigned: list[dict[str, Any]] = []
    for index, finding in enumerate(findings, start=1):
        item = dict(finding)
        item["finding_id"] = f"EVF-{task_id}-{index:02d}"
        assigned.append(item)
    return assigned
