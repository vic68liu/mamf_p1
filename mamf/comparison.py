from __future__ import annotations

import copy
from typing import Any

from .util import sha256_data


def _is_snapshot(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("round"), dict)
        and isinstance(value.get("result"), dict)
        and "agent_executions" in value
    )


def _unwrap(value: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if _is_snapshot(value):
        return value["result"], value
    if isinstance(value, dict) and isinstance(value.get("result"), dict) and isinstance(value.get("round"), dict):
        return value["result"], value
    return value, None


def _normalize_key(text: Any) -> str:
    return " ".join(str(text or "").strip().lower().split())


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _agent_performance(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    performance: dict[str, dict[str, Any]] = {}
    agent_finding_counts: dict[str, int] = {}
    for finding in result.get("findings") or []:
        if isinstance(finding, dict) and finding.get("agent_id"):
            agent_id = str(finding["agent_id"])
            agent_finding_counts[agent_id] = agent_finding_counts.get(agent_id, 0) + 1
    for task in result.get("tasks") or []:
        if not isinstance(task, dict) or not task.get("agent_id"):
            continue
        agent_id = str(task["agent_id"])
        evaluation = task.get("evaluation") if isinstance(task.get("evaluation"), dict) else {}
        dimensions = evaluation.get("dimensions") or {}
        evidence = _safe_float(dimensions.get("evidence_traceability"))
        performance[agent_id] = {
            "agent_id": agent_id,
            "agent_version": task.get("agent_version"),
            "prompt_version": task.get("prompt_version"),
            "model": task.get("model_config_ref"),
            "status": task.get("status"),
            "accepted": bool(task.get("accepted")),
            "execution_verdict": task.get("evaluation_verdict"),
            "quality_score": _safe_float(evaluation.get("score", task.get("score"))),
            "execution_acceptance_score": _safe_float(
                task.get("execution_acceptance_score", evaluation.get("score", task.get("score")))
            ),
            "domain_quality_score": _safe_float(task.get("domain_quality_score")),
            "domain_quality_assessment": task.get("domain_quality_assessment"),
            "governance_verdict": task.get("governance_verdict"),
            "acceptance_rate": 1.0 if task.get("accepted") else 0.0,
            "reliability": 1.0 if task.get("completed") else 0.0,
            "duration_ms": _safe_float(task.get("duration_ms")),
            "token_usage": _safe_float(task.get("token_usage")),
            "evidence_coverage": round(evidence / 100.0, 4) if evidence is not None else None,
            "findings_count": agent_finding_counts.get(agent_id, 0),
            "error": task.get("error"),
            "skills_executed": [
                str(item.get("skill_id"))
                for item in (task.get("skill_executions") or [])
                if isinstance(item, dict)
                and str(item.get("invocation_status", "")).upper() == "EXECUTED"
            ],
        }
    return performance


def _summary_counts(result: dict[str, Any]) -> dict[str, Any]:
    tasks = [task for task in (result.get("tasks") or []) if isinstance(task, dict)]
    return {
        "status": result.get("status"),
        "publication_allowed": result.get("publication_allowed"),
        "agent_executions": len(tasks),
        "accepted_agents": sum(1 for task in tasks if task.get("accepted")),
        "completed_agents": sum(1 for task in tasks if task.get("completed")),
        "total_duration_ms": sum(
            float(task.get("duration_ms"))
            for task in tasks
            if isinstance(task.get("duration_ms"), (int, float))
            and not isinstance(task.get("duration_ms"), bool)
        ),
        "total_tokens": sum(
            float(task.get("token_usage"))
            for task in tasks
            if isinstance(task.get("token_usage"), (int, float))
            and not isinstance(task.get("token_usage"), bool)
        ),
        "findings": len(result.get("findings") or []),
        "conditions": list(result.get("conditions") or []),
        "issues": len(result.get("issues") or []),
        "improvement_tasks": len(result.get("improvement_tasks") or []),
        "tava_status": (result.get("verification") or {}).get("status"),
        "tava_score": (result.get("verification") or {}).get("score"),
        "risk_gate_status": (result.get("risk_gate") or {}).get("status"),
        "risk_veto": (result.get("risk_gate") or {}).get("veto"),
        "data_validation_status": (result.get("data_validation") or {}).get("status"),
        "data_stale_sources": list((result.get("data_validation") or {}).get("stale_sources") or []),
        "overall_assessment": result.get("status"),
        "next_round_proposed": isinstance(result.get("next_round_proposal"), dict),
    }


def _config_of(result: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if snapshot is not None and isinstance(snapshot.get("configuration"), dict):
        return snapshot["configuration"]
    metadata = result.get("metadata") or {}
    config = metadata.get("configuration_snapshot")
    if isinstance(config, dict):
        return config
    return {
        "registry_hash": metadata.get("registry_hash"),
        "config_versions": metadata.get("config_versions"),
        "workflow_id": result.get("workflow_id"),
        "workflow_version": (metadata.get("config_versions") or {}).get("workflow"),
        "execution_mode": result.get("execution_mode"),
        "evaluator_version": metadata.get("evaluator_version"),
    }


def _inputs_hash(result: dict[str, Any], snapshot: dict[str, Any] | None) -> str | None:
    if snapshot is not None:
        market_data = snapshot.get("market_data") or {}
        value = market_data.get("inputs_hash")
        if isinstance(value, str):
            return value
    metadata = result.get("metadata") or {}
    value = metadata.get("inputs_hash")
    if isinstance(value, str):
        return value
    market_data = metadata.get("market_data")
    if isinstance(market_data, dict) and isinstance(market_data.get("inputs_hash"), str):
        return market_data["inputs_hash"]
    return None


def _round_number(result: dict[str, Any], snapshot: dict[str, Any] | None) -> int:
    if snapshot is not None:
        value = (snapshot.get("round") or {}).get("round_number")
        if isinstance(value, int):
            return value
    info = result.get("round_info") or {}
    value = info.get("round_number")
    return int(value) if isinstance(value, int) else 0


def _round_id(result: dict[str, Any], snapshot: dict[str, Any] | None) -> str:
    if snapshot is not None:
        value = (snapshot.get("round") or {}).get("round_id")
        if value:
            return str(value)
    return str(result.get("run_id") or "")


def _issue_key(issue: Any) -> tuple[str, str]:
    if isinstance(issue, dict):
        return (
            str(issue.get("agent_id") or ""),
            _normalize_key(issue.get("description") or issue.get("issue") or issue.get("problem")),
        )
    return ("", _normalize_key(issue))


def _issues(result: dict[str, Any], snapshot: dict[str, Any] | None) -> list[Any]:
    if isinstance(result.get("issues"), list):
        return result["issues"]
    if snapshot is not None and isinstance(snapshot.get("agent_issues"), list):
        return snapshot["agent_issues"]
    return []


def _improvement_tasks(result: dict[str, Any], snapshot: dict[str, Any] | None) -> list[Any]:
    if isinstance(result.get("improvement_tasks"), list):
        return result["improvement_tasks"]
    if snapshot is not None and isinstance(snapshot.get("improvement_tasks"), list):
        return snapshot["improvement_tasks"]
    return []


def _improvement_key(task: Any) -> tuple[str, str]:
    if isinstance(task, dict):
        return (
            str(task.get("agent_id") or ""),
            _normalize_key(task.get("problem") or task.get("description")),
        )
    return ("", _normalize_key(task))


def _issue_tracking(
    base_result: dict[str, Any],
    base_snapshot: dict[str, Any] | None,
    target_result: dict[str, Any],
    target_snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    base_issues = _issues(base_result, base_snapshot)
    target_issues = _issues(target_result, target_snapshot)
    base_map = {_issue_key(item): item for item in base_issues}
    target_map = {_issue_key(item): item for item in target_issues}
    return {
        "new": [target_map[key] for key in target_map if key not in base_map],
        "resolved": [base_map[key] for key in base_map if key not in target_map],
        "persisting": [target_map[key] for key in target_map if key in base_map],
        "base_issue_count": len(base_issues),
        "target_issue_count": len(target_issues),
    }


def _improvement_tracking(
    base_result: dict[str, Any],
    base_snapshot: dict[str, Any] | None,
    target_result: dict[str, Any],
    target_snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    base_tasks = _improvement_tasks(base_result, base_snapshot)
    target_tasks = _improvement_tasks(target_result, target_snapshot)
    base_map = {_improvement_key(item): item for item in base_tasks}
    target_map = {_improvement_key(item): item for item in target_tasks}
    new_tasks = [target_map[key] for key in target_map if key not in base_map]
    persisting = [target_map[key] for key in target_map if key in base_map]
    resolved = [base_map[key] for key in base_map if key not in target_map]
    status_counts: dict[str, int] = {}
    for item in target_tasks:
        if isinstance(item, dict):
            status = str(item.get("status") or "UNKNOWN")
            status_counts[status] = status_counts.get(status, 0) + 1
    return {
        "base_task_count": len(base_tasks),
        "target_task_count": len(target_tasks),
        "new_tasks": new_tasks,
        "persisting_tasks": persisting,
        "resolved_tasks": resolved,
        "status_counts": status_counts,
        "linked_issues": sorted(
            {
                str(issue_id)
                for item in target_tasks
                if isinstance(item, dict)
                for issue_id in (
                    item.get("linked_issue_ids")
                    or ([item.get("issue_id")] if item.get("issue_id") else [])
                )
                if issue_id
            }
        ),
    }


def compare_rounds(base: Any, target: Any) -> dict[str, Any]:
    base_result, base_snapshot = _unwrap(base)
    target_result, target_snapshot = _unwrap(target)
    base_perf = _agent_performance(base_result)
    target_perf = _agent_performance(target_result)

    agent_ids = sorted(set(base_perf) | set(target_perf))
    agent_comparison: list[dict[str, Any]] = []
    quality_deltas: dict[str, dict[str, Any]] = {}
    for agent_id in agent_ids:
        base_agent = base_perf.get(agent_id) or {}
        target_agent = target_perf.get(agent_id) or {}
        base_quality = base_agent.get("quality_score")
        target_quality = target_agent.get("quality_score")
        quality_delta = (
            round(float(target_quality) - float(base_quality), 2)
            if isinstance(base_quality, (int, float))
            and isinstance(target_quality, (int, float))
            else None
        )
        duration_delta = (
            round(float(target_agent["duration_ms"]) - float(base_agent["duration_ms"]), 2)
            if isinstance(base_agent.get("duration_ms"), (int, float))
            and isinstance(target_agent.get("duration_ms"), (int, float))
            else None
        )
        tokens_delta = (
            round(float(target_agent["token_usage"]) - float(base_agent["token_usage"]), 2)
            if isinstance(base_agent.get("token_usage"), (int, float))
            and isinstance(target_agent.get("token_usage"), (int, float))
            else None
        )
        row = {
            "agent_id": agent_id,
            "base": base_agent,
            "target": target_agent,
            "delta": {
                "quality_score": quality_delta,
                "duration_ms": duration_delta,
                "token_usage": tokens_delta,
            },
            "version_change": {
                "base_version": base_agent.get("agent_version"),
                "target_version": target_agent.get("agent_version"),
                "prompt_changed": base_agent.get("prompt_version")
                != target_agent.get("prompt_version"),
                "model_changed": base_agent.get("model") != target_agent.get("model"),
            },
        }
        agent_comparison.append(row)
        quality_deltas[agent_id] = {
            "base_version": base_agent.get("agent_version"),
            "target_version": target_agent.get("agent_version"),
            "base_quality": base_quality,
            "target_quality": target_quality,
            "quality_delta": quality_delta,
            "improved": quality_delta is not None and quality_delta > 0,
            "regressed": quality_delta is not None and quality_delta < 0,
        }

    base_config = _config_of(base_result, base_snapshot)
    target_config = _config_of(target_result, target_snapshot)
    base_inputs_hash = _inputs_hash(base_result, base_snapshot)
    target_inputs_hash = _inputs_hash(target_result, target_snapshot)
    checks = {
        "same_market_data": bool(
            base_inputs_hash and target_inputs_hash and base_inputs_hash == target_inputs_hash
        ),
        "same_workflow_version": bool(
            base_config.get("workflow_id") == target_config.get("workflow_id")
            and base_config.get("workflow_version") == target_config.get("workflow_version")
        ),
        "same_evaluator_version": bool(
            str(base_config.get("evaluator_version") or base_config.get("config_versions"))
            == str(target_config.get("evaluator_version") or target_config.get("config_versions"))
        ),
        "same_scoring_rules": bool(
            (base_config.get("evaluation_policy") or {})
            == (target_config.get("evaluation_policy") or {})
        ),
    }
    reasons: list[str] = []
    if not checks["same_market_data"]:
        reasons.append("Market data snapshot or input references differ between rounds.")
    if not checks["same_workflow_version"]:
        reasons.append("Workflow version differs between rounds.")
    if not checks["same_evaluator_version"]:
        reasons.append("Evaluator version differs between rounds.")
    if not checks["same_scoring_rules"]:
        reasons.append("Evaluation scoring rules differ between rounds.")
    eligible = all(checks.values())

    base_counts = _summary_counts(base_result)
    target_counts = _summary_counts(target_result)
    operational = {
        "base": base_counts,
        "target": target_counts,
        "delta": {
            "accepted_agents": target_counts["accepted_agents"] - base_counts["accepted_agents"],
            "total_duration_ms": round(
                target_counts["total_duration_ms"] - base_counts["total_duration_ms"], 2
            ),
            "total_tokens": round(
                target_counts["total_tokens"] - base_counts["total_tokens"], 2
            ),
            "findings": target_counts["findings"] - base_counts["findings"],
            "issues": target_counts["issues"] - base_counts["issues"],
            "improvement_tasks": target_counts["improvement_tasks"]
            - base_counts["improvement_tasks"],
        },
        "agents": {
            row["agent_id"]: {
                "base": row["base"],
                "target": row["target"],
                "delta": row["delta"],
            }
            for row in agent_comparison
        },
    }
    return {
        "base_round_id": _round_id(base_result, base_snapshot),
        "target_round_id": _round_id(target_result, target_snapshot),
        "base_round_number": _round_number(base_result, base_snapshot) or None,
        "target_round_number": _round_number(target_result, target_snapshot) or None,
        "operational_comparison": operational,
        "controlled_quality_comparison": {
            "eligible": eligible,
            "checks": checks,
            "reasons": reasons,
            "interpretation": (
                "controlled_quality_comparison"
                if eligible
                else "operational_only_caveat: rounds used different inputs, workflow, evaluator or scoring rules"
            ),
            "agent_quality_deltas": quality_deltas,
        },
        "agent_comparison": agent_comparison,
        "issue_tracking": _issue_tracking(
            base_result, base_snapshot, target_result, target_snapshot
        ),
        "improvement_tracking": _improvement_tracking(
            base_result, base_snapshot, target_result, target_snapshot
        ),
    }


def compute_trends(items: list[Any]) -> dict[str, Any]:
    normalized: list[tuple[int, str, dict[str, Any], dict[str, Any] | None]] = []
    for item in items:
        result, snapshot = _unwrap(item)
        normalized.append(
            (_round_number(result, snapshot), _round_id(result, snapshot), result, snapshot)
        )
    normalized.sort(key=lambda entry: (entry[0], entry[1]))
    rounds: list[dict[str, Any]] = []
    agents: dict[str, dict[str, Any]] = {}
    for round_number, round_id, result, snapshot in normalized:
        perf = _agent_performance(result)
        summary = _summary_counts(result)
        rounds.append(
            {
                "round_id": round_id,
                "round_number": round_number or None,
                "status": result.get("status"),
                "quality_average": (
                    round(
                        sum(
                            float(agent["quality_score"])
                            for agent in perf.values()
                            if isinstance(agent.get("quality_score"), (int, float))
                        )
                        / max(
                            1,
                            sum(
                                1
                                for agent in perf.values()
                                if isinstance(agent.get("quality_score"), (int, float))
                            ),
                        ),
                        2,
                    )
                    if perf
                    else None
                ),
                "accepted_agents": summary["accepted_agents"],
                "tava_status": summary["tava_status"],
                "issue_count": summary["issues"],
                "improvement_task_count": summary["improvement_tasks"],
            }
        )
        for agent_id, agent in sorted(perf.items()):
            entry = agents.setdefault(agent_id, {"agent_id": agent_id, "trend": []})
            entry["trend"].append(
                {
                    "round_id": round_id,
                    "round_number": round_number or None,
                    "agent_version": agent.get("agent_version"),
                    "prompt_version": agent.get("prompt_version"),
                    "quality_score": agent.get("quality_score"),
                    "acceptance_rate": agent.get("acceptance_rate"),
                    "reliability": agent.get("reliability"),
                    "duration_ms": agent.get("duration_ms"),
                    "token_usage": agent.get("token_usage"),
                    "evidence_coverage": agent.get("evidence_coverage"),
                    "findings_count": agent.get("findings_count"),
                    "execution_verdict": agent.get("execution_verdict"),
                }
            )
    return {"rounds": rounds, "agents": agents}


def benchmark_versions(base: Any, target: Any) -> dict[str, Any]:
    comparison = compare_rounds(base, target)
    controlled = comparison["controlled_quality_comparison"]
    agent_benchmarks = []
    for row in comparison["agent_comparison"]:
        delta = row["delta"]["quality_score"]
        base_quality = row["base"].get("quality_score")
        target_quality = row["target"].get("quality_score")
        agent_benchmarks.append(
            {
                "agent_id": row["agent_id"],
                "baseline_version": row["base"].get("agent_version"),
                "candidate_version": row["target"].get("agent_version"),
                "baseline_prompt_version": row["base"].get("prompt_version"),
                "candidate_prompt_version": row["target"].get("prompt_version"),
                "baseline_quality": base_quality,
                "candidate_quality": target_quality,
                "quality_delta": delta,
                "improved": delta is not None and delta > 0,
                "regressed": delta is not None and delta < 0,
            }
        )
    improved = [item["agent_id"] for item in agent_benchmarks if item["improved"]]
    regressed = [item["agent_id"] for item in agent_benchmarks if item["regressed"]]
    return {
        "baseline_round_id": comparison["base_round_id"],
        "candidate_round_id": comparison["target_round_id"],
        "controlled_eligible": controlled["eligible"],
        "checks": controlled["checks"],
        "caveats": controlled["reasons"],
        "interpretation": controlled["interpretation"],
        "agent_benchmarks": agent_benchmarks,
        "improved_agents": improved,
        "regressed_agents": regressed,
        "comparison": comparison,
    }


def build_round_history_data(
    previous_snapshots: list[dict[str, Any]],
    current_result: dict[str, Any],
    *,
    current_round_number: int | None = None,
) -> dict[str, Any]:
    rounds = list(previous_snapshots)
    previous_rounds = [snapshot for snapshot in rounds if _round_id(snapshot["result"], snapshot)]
    comparison = None
    previous_round_id = None
    if previous_rounds:
        previous_snapshots_sorted = sorted(
            previous_rounds,
            key=lambda item: (
                int((item.get("round") or {}).get("round_number") or 0),
                str((item.get("round") or {}).get("round_id") or ""),
            ),
        )
        previous = previous_snapshots_sorted[-1]
        previous_round_id = (previous.get("round") or {}).get("round_id")
        comparison = compare_rounds(previous, current_result)
    items = [snapshot["result"] for snapshot in previous_rounds] + [current_result]
    trends = compute_trends(items)
    current_issues = current_result.get("issues") or []
    current_tasks = current_result.get("improvement_tasks") or []
    summaries = []
    for snapshot in previous_rounds:
        meta = snapshot.get("round") or {}
        summary = snapshot.get("summary") or meta.get("summary") or {}
        summaries.append(
            {
                "round_id": meta.get("round_id"),
                "round_number": meta.get("round_number"),
                "status": meta.get("status"),
                "workflow_id": meta.get("workflow_id"),
                "workflow_version": meta.get("workflow_version"),
                "market_date": meta.get("market_date"),
                "started_at": meta.get("started_at"),
                "completed_at": meta.get("completed_at"),
                "agent_execution_count": summary.get("agent_execution_count"),
                "issue_count": summary.get("issue_count"),
                "improvement_task_count": summary.get("improvement_task_count"),
                "findings_count": summary.get("findings_count"),
                "tava_status": summary.get("tava_status"),
                "risk_gate_status": summary.get("risk_gate_status"),
                "quality_average": summary.get("quality_average"),
                "execution_acceptance_average": summary.get("execution_acceptance_average"),
                "domain_quality_average": summary.get("domain_quality_average"),
                "governance_pass_rate": summary.get("governance_pass_rate"),
                "accepted_agent_count": summary.get("accepted_agent_count"),
                "waiting_for_approval": summary.get("waiting_for_approval"),
                "is_current": False,
            }
        )
    current_summary = current_result.get("summary") or {}
    summaries.append(
        {
            "round_id": current_result.get("run_id"),
            "round_number": current_round_number,
            "status": current_result.get("status"),
            "workflow_id": current_result.get("workflow_id"),
            "workflow_version": (
                (current_result.get("metadata") or {}).get("config_versions") or {}
            ).get("workflow"),
            "market_date": (current_result.get("data_validation") or {}).get("as_of"),
            "started_at": current_result.get("run_timestamp"),
            "completed_at": (current_result.get("metadata") or {}).get("completed_at"),
            "agent_execution_count": len(current_result.get("tasks") or []),
            "issue_count": len(current_issues),
            "improvement_task_count": len(current_tasks),
            "findings_count": len(current_result.get("findings") or []),
            "tava_status": (current_result.get("verification") or {}).get("status"),
            "risk_gate_status": (current_result.get("risk_gate") or {}).get("status"),
            "quality_average": _summary_quality_average(current_result),
            "execution_acceptance_average": (current_result.get("metrics") or {}).get(
                "execution_acceptance_average", _summary_quality_average(current_result)
            ),
            "domain_quality_average": (current_result.get("metrics") or {}).get(
                "domain_quality_average", _summary_domain_quality_average(current_result)
            ),
            "governance_pass_rate": (current_result.get("metrics") or {}).get(
                "governance_pass_rate"
            ),
            "accepted_agent_count": sum(
                1 for task in current_result.get("tasks") or [] if task.get("accepted")
            ),
            "waiting_for_approval": bool(current_result.get("waiting_for_approval", True)),
            "is_current": True,
        }
    )
    summaries.sort(key=lambda item: (int(item.get("round_number") or 0), str(item.get("round_id"))))
    improvement_tracking = None
    if comparison is not None:
        improvement_tracking = comparison["improvement_tracking"]
    else:
        improvement_tracking = {
            "base_task_count": 0,
            "target_task_count": len(current_tasks),
            "new_tasks": current_tasks,
            "persisting_tasks": [],
            "resolved_tasks": [],
            "status_counts": {},
            "linked_issues": sorted(
                {
                    str(issue_id)
                    for item in current_tasks
                    if isinstance(item, dict)
                    for issue_id in (
                        item.get("linked_issue_ids")
                        or ([item.get("issue_id")] if item.get("issue_id") else [])
                    )
                    if issue_id
                }
            ),
        }
    return {
        "rounds": summaries,
        "total_rounds": len(summaries),
        "previous_round_id": previous_round_id,
        "current_round_id": current_result.get("run_id"),
        "comparison_with_previous": comparison,
        "trends": trends,
        "version_comparison": _version_comparison(current_result),
        "improvement_tracking": improvement_tracking,
    }


def _summary_quality_average(result: dict[str, Any]) -> float | None:
    scores = []
    for task in result.get("tasks") or []:
        evaluation = task.get("evaluation")
        if isinstance(evaluation, dict):
            score = task.get("execution_acceptance_score", evaluation.get("score"))
            if isinstance(score, (int, float)) and not isinstance(score, bool):
                scores.append(float(score))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 2)


def _summary_domain_quality_average(result: dict[str, Any]) -> float | None:
    scores = []
    scorecards = result.get("quality_scorecards")
    if isinstance(scorecards, dict):
        for item in scorecards.values():
            if isinstance(item, dict):
                value = item.get("domain_quality_score")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    scores.append(float(value))
    if not scores:
        for task in result.get("tasks") or []:
            value = task.get("domain_quality_score")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                scores.append(float(value))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 2)


def _version_comparison(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for task in result.get("tasks") or []:
        evaluation = task.get("evaluation") if isinstance(task.get("evaluation"), dict) else {}
        rows.append(
            {
                "agent_id": task.get("agent_id"),
                "agent_version": task.get("agent_version"),
                "prompt_version": task.get("prompt_version"),
                "model": task.get("model_config_ref"),
                "quality_score": evaluation.get("score", task.get("score")),
                "acceptance_rate": 1.0 if task.get("accepted") else 0.0,
            }
        )
    return rows
