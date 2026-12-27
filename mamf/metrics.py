from __future__ import annotations

import math
from typing import Any


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _p95(values: list[int | float]) -> int | float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 4)


def _schema_failure(task: dict[str, Any]) -> bool:
    evaluation = task.get("evaluation") or {}
    violations = evaluation.get("hard_policy_violations") or []
    return "RESULT_SCHEMA_INVALID" in violations or "RESULT_IDENTITY_MISMATCH" in violations


def _evidence_coverage(tasks: list[dict[str, Any]]) -> float:
    scores: list[float] = []
    for task in tasks:
        evaluation = task.get("evaluation")
        if not isinstance(evaluation, dict):
            continue
        dimensions = evaluation.get("dimensions") or {}
        value = dimensions.get("evidence_traceability")
        if _is_number(value):
            scores.append(float(value) / 100.0)
    if not scores:
        return 0.0
    return round(sum(scores) / len(scores), 4)


def _regression_flag(improvement: dict[str, Any] | None, agent_id: str | None = None) -> float:
    if not isinstance(improvement, dict):
        return 0.0
    if agent_id is not None and improvement.get("agent_id") != agent_id:
        return 0.0
    reasons = {str(item) for item in (improvement.get("reasons") or [])}
    if "REGRESSION_DETECTED" in reasons or "SHADOW_REGRESSION" in reasons:
        return 1.0
    return 0.0


def _summarize(
    tasks: list[dict[str, Any]],
    improvement: dict[str, Any] | None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    executed = [task for task in tasks if task.get("executed")]
    completed = [task for task in executed if task.get("completed")]
    accepted = [task for task in tasks if task.get("accepted")]
    timed_out = [task for task in executed if task.get("status") == "TIMED_OUT"]
    schema_failures = [task for task in executed if _schema_failure(task)]
    durations = [
        task.get("duration_ms")
        for task in executed
        if _is_number(task.get("duration_ms"))
    ]
    token_values = [
        task.get("token_usage")
        for task in executed
        if _is_number(task.get("token_usage"))
    ]
    token_total: int | float | None = sum(token_values) if token_values else None
    return {
        "tasks": len(tasks),
        "executed": len(executed),
        "completed": len(completed),
        "accepted": len(accepted),
        "success_rate": _ratio(len(completed), len(executed)),
        "acceptance_rate": _ratio(len(accepted), len(completed)),
        "p95_execution_time_ms": _p95(durations),
        "timeout_rate": _ratio(len(timed_out), len(executed)),
        "schema_failure_rate": _ratio(len(schema_failures), len(executed)),
        "evidence_coverage": _evidence_coverage(completed),
        "token_usage": token_total,
        "regression_rate": _regression_flag(improvement, agent_id),
    }


def compute_metrics(
    tasks: list[dict[str, Any]],
    improvement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    system = _summarize(tasks, improvement)
    agent_metrics: dict[str, dict[str, Any]] = {}
    seen_agents: list[str] = []
    for task in tasks:
        agent_id = task.get("agent_id")
        if agent_id and agent_id not in seen_agents:
            seen_agents.append(agent_id)
    for agent_id in seen_agents:
        subset = [task for task in tasks if task.get("agent_id") == agent_id]
        agent_metrics[agent_id] = _summarize(subset, improvement, agent_id=agent_id)
    system["agents"] = agent_metrics
    return system
