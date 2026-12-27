from __future__ import annotations

from typing import Any

STANDARD_REPORT_FIELDS = (
    "agent_id",
    "agent_version",
    "model",
    "prompt_version",
    "skills_used",
    "workflow_id",
    "input_refs",
    "execution_status",
    "result",
    "advice",
    "confidence",
    "limitations",
    "issues",
    "improvement_suggestions",
    "evidence_refs",
    "started_at",
    "completed_at",
)

VALID_EXECUTION_STATUSES = {
    "success",
    "partial",
    "failed",
    "blocked",
    "completed",
}

ROLE_EXTRA_KEYS = (
    "recommendation",
    "disagreements",
    "verification",
    "report",
    "agent_evaluations",
    "next_round_proposal",
    "improvement_tasks",
    "veto",
    "hard_breach",
    "direction",
    "score",
    "consolidated_report",
    "investment_eligibility",
    "data_gate",
    "risk_gate",
    "audit_gate",
    "candidate",
    "candidate_status",
    "evidence_completeness",
    "country_coverage",
    "data_freshness",
    "sizing_explanation",
    "decision_explanation",
)


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def looks_like_standard_report(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if "execution_status" not in value:
        return False
    core_internal = ("run_id", "task_id", "status", "summary", "findings", "risks", "data_quality")
    return not all(field in value for field in core_internal)


def validate_standard_report(
    report: dict[str, Any],
    *,
    envelope: dict[str, Any],
    agent: dict[str, Any],
    workflow_id: str | None = None,
) -> list[str]:
    errors: list[str] = []
    for field in STANDARD_REPORT_FIELDS:
        if field not in report:
            errors.append(f"Missing standard report field '{field}'")
    for field in (
        "agent_id",
        "agent_version",
        "model",
        "prompt_version",
        "workflow_id",
        "started_at",
        "completed_at",
    ):
        if field in report and not _non_empty_string(report.get(field)):
            errors.append(f"Standard report field '{field}' must be a non-empty string")
    for field in (
        "skills_used",
        "input_refs",
        "limitations",
        "issues",
        "improvement_suggestions",
        "evidence_refs",
    ):
        if field in report and not isinstance(report.get(field), list):
            errors.append(f"Standard report field '{field}' must be a list")

    if "execution_status" in report:
        status = str(report.get("execution_status", "")).strip().lower()
        if status not in VALID_EXECUTION_STATUSES:
            errors.append(
                f"Standard report execution_status '{report.get('execution_status')}' is invalid"
            )

    if "confidence" in report:
        confidence = report.get("confidence")
        if isinstance(confidence, dict):
            value = confidence.get("value", confidence.get("score", confidence.get("confidence")))
            if not _is_number(value) or not 0 <= value <= 1:
                errors.append(
                    "Standard report confidence object must contain a numeric value/score in [0, 1]"
                )
        elif not _is_number(confidence) or not 0 <= confidence <= 1:
            errors.append("Standard report confidence must be a number in [0, 1] or an object")

    if "agent_id" in report and report.get("agent_id") != envelope.get("agent_id"):
        errors.append(
            f"Standard report agent_id '{report.get('agent_id')}' does not match envelope '{envelope.get('agent_id')}'"
        )
    if "agent_version" in report and report.get("agent_version") != envelope.get("agent_version"):
        errors.append("Standard report agent_version does not match envelope agent_version")
    if (
        workflow_id
        and _non_empty_string(report.get("workflow_id"))
        and report.get("workflow_id") != workflow_id
    ):
        errors.append(
            f"Standard report workflow_id '{report.get('workflow_id')}' does not match '{workflow_id}'"
        )
    return errors


def _extract_confidence(value: Any) -> float | None:
    if _is_number(value):
        number = float(value)
        return number if 0 <= number <= 1 else None
    if isinstance(value, dict):
        candidate = value.get("value", value.get("score", value.get("confidence")))
        if _is_number(candidate):
            number = float(candidate)
            return number if 0 <= number <= 1 else None
    return None


def _extract_refs(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    refs: list[str] = []
    for item in items:
        if _non_empty_string(item):
            refs.append(str(item).strip())
        elif isinstance(item, dict):
            for key in ("ref", "uri", "evidence_ref", "input_ref", "output_ref"):
                if _non_empty_string(item.get(key)):
                    refs.append(str(item[key]).strip())
                    break
    return refs


def _as_text(value: Any) -> str:
    if _non_empty_string(value):
        return str(value).strip()
    if isinstance(value, dict):
        for key in ("summary", "text", "conclusion", "description", "outlook"):
            if _non_empty_string(value.get(key)):
                return str(value[key]).strip()
    return ""


def _findings_from_result(
    result_obj: Any,
    issues: list[Any],
    evidence_refs: list[str],
    summary: str,
) -> list[dict[str, Any]]:
    fallback_ref = evidence_refs[0] if evidence_refs else "evidence-unavailable"
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(statement: str, evidence_ref: Any) -> None:
        if not statement or statement in seen:
            return
        seen.add(statement)
        findings.append(
            {
                "statement": statement,
                "evidence_ref": str(evidence_ref).strip()
                if _non_empty_string(evidence_ref)
                else fallback_ref,
            }
        )

    if isinstance(result_obj, dict) and isinstance(result_obj.get("findings"), list):
        for item in result_obj["findings"]:
            if isinstance(item, dict):
                statement = _as_text(item.get("statement")) or _as_text(item.get("description"))
                evidence_ref = (
                    item.get("evidence_ref")
                    or item.get("ref")
                    or (item.get("evidence_refs") or [None])[0]
                )
                if statement:
                    add(statement, evidence_ref)
            elif _non_empty_string(item):
                add(str(item).strip(), None)
    for issue in issues:
        if isinstance(issue, dict):
            statement = (
                _as_text(issue.get("description"))
                or _as_text(issue.get("statement"))
                or _as_text(issue.get("issue"))
            )
            evidence_ref = issue.get("evidence_ref") or (issue.get("evidence_refs") or [None])[0]
        else:
            statement = str(issue).strip() if _non_empty_string(issue) else ""
            evidence_ref = None
        if statement:
            add(statement, evidence_ref)
    if not findings and summary:
        add(summary, None)
    return findings


def normalize_standard_report(
    report: dict[str, Any],
    *,
    envelope: dict[str, Any],
    agent: dict[str, Any],
    run_input: dict[str, Any],
    workflow_id: str | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    errors = validate_standard_report(
        report,
        envelope=envelope,
        agent=agent,
        workflow_id=workflow_id
        or (run_input.get("workflow_id") if isinstance(run_input, dict) else None),
    )
    if errors:
        return None, errors

    result_obj = report.get("result")
    advice_obj = report.get("advice")
    advice_text = _as_text(advice_obj)
    result_summary = _as_text(result_obj)
    if not result_summary and isinstance(result_obj, str):
        result_summary = result_obj.strip()
    summary = result_summary or advice_text or f"{agent.get('name', agent['id'])} {report.get('execution_status')} report"
    evidence_refs = _extract_refs(report.get("evidence_refs"))
    issues = report.get("issues") if isinstance(report.get("issues"), list) else []
    limitations = report.get("limitations") if isinstance(report.get("limitations"), list) else []
    findings = _findings_from_result(result_obj, issues, evidence_refs, summary)

    risks: list[Any] = []
    if isinstance(result_obj, dict) and isinstance(result_obj.get("risks"), list):
        risks = list(result_obj["risks"])

    confidence_value = _extract_confidence(report.get("confidence"))
    if confidence_value is None:
        confidence_value = 0.5

    input_refs = _extract_refs(report.get("input_refs"))
    input_ref = input_refs[0] if input_refs else envelope.get("input_ref") or ""
    model_ref = str(report.get("model") or "").strip() or agent.get("model_config_ref", "")

    execution_status = str(report.get("execution_status", "")).strip().lower()
    if execution_status == "completed":
        execution_status = "success"
    data_quality: dict[str, Any] = {
        "status": "DEGRADED" if execution_status == "partial" else "OK",
        "as_of": envelope.get("as_of") or "",
    }
    if isinstance(result_obj, dict) and isinstance(result_obj.get("data_quality"), dict):
        overrides = result_obj["data_quality"]
        if _non_empty_string(overrides.get("status")):
            data_quality["status"] = overrides["status"]
        if _non_empty_string(overrides.get("as_of")):
            data_quality["as_of"] = overrides["as_of"]
        if isinstance(overrides.get("critical"), bool):
            data_quality["critical"] = overrides["critical"]
    if execution_status == "partial":
        data_quality["status"] = "DEGRADED"

    normalized: dict[str, Any] = {
        "run_id": envelope["run_id"],
        "task_id": envelope["task_id"],
        "agent_id": envelope["agent_id"],
        "agent_version": envelope["agent_version"],
        "status": "COMPLETED",
        "summary": summary,
        "findings": findings,
        "risks": risks,
        "limitations": limitations,
        "confidence": confidence_value,
        "evidence_refs": evidence_refs,
        "input_ref": input_ref,
        "model_config_ref": model_ref,
        "data_quality": data_quality,
        "model": report.get("model"),
        "prompt_version": report.get("prompt_version"),
        "skills_used": report.get("skills_used"),
        "workflow_id": report.get("workflow_id"),
        "input_refs": report.get("input_refs"),
        "execution_status": report.get("execution_status"),
        "advice": report.get("advice"),
        "issues": report.get("issues"),
        "improvement_suggestions": report.get("improvement_suggestions"),
        "started_at": report.get("started_at"),
        "completed_at": report.get("completed_at"),
    }

    sources: list[dict[str, Any]] = []
    if isinstance(advice_obj, dict):
        sources.append(advice_obj)
    if isinstance(result_obj, dict):
        sources.append(result_obj)
    sources.append(report)
    for key in ROLE_EXTRA_KEYS:
        for source in sources:
            if key in source and source[key] is not None:
                normalized[key] = source[key]
                break
    if agent.get("role") == "decision":
        recommendation = normalized.get("recommendation")
        if not isinstance(recommendation, dict) and isinstance(advice_obj, dict):
            action = advice_obj.get("action") or advice_obj.get("recommendation")
            if isinstance(action, dict):
                normalized["recommendation"] = action
            elif _non_empty_string(action):
                normalized["recommendation"] = {"action": action}
        elif not isinstance(recommendation, dict):
            action = advice_obj if _non_empty_string(advice_obj) else None
            if action:
                normalized["recommendation"] = {"action": action}
        if "disagreements" not in normalized:
            normalized["disagreements"] = []
    if agent.get("role") == "independent_verifier":
        if "verification" not in normalized and isinstance(result_obj, dict):
            verdict = result_obj.get("verdict") or result_obj.get("verification_status")
            score = result_obj.get("score", result_obj.get("verification_score"))
            if _non_empty_string(verdict) and _is_number(score):
                normalized["verification"] = {"status": verdict, "score": score}
    if agent.get("role") == "report" and not isinstance(normalized.get("report"), dict):
        normalized["report"] = {
            "title": summary,
            "sections": result_obj if isinstance(result_obj, list) else [{"heading": "Round result", "content": summary}],
        }
    return normalized, []


def extract_skill_executions(
    result: dict[str, Any],
    *,
    task_id: str,
    run_id: str,
    agent: dict[str, Any],
    input_ref: str,
    output_ref: str | None,
    started_at: str | None,
    completed_at: str | None,
) -> list[dict[str, Any]]:
    skills_used = result.get("skills_used") if isinstance(result, dict) else None
    if not isinstance(skills_used, list):
        return []
    prompt_version = str(result.get("prompt_version") or agent.get("prompt_version") or agent.get("version") or "unknown")
    records: list[dict[str, Any]] = []
    for index, item in enumerate(skills_used, start=1):
        if isinstance(item, dict):
            skill_id = (
                item.get("skill_id")
                or item.get("id")
                or item.get("name")
                or f"skill-{index}"
            )
            skill_version = item.get("skill_version") or item.get("version") or prompt_version
            invocation_status = str(
                item.get("invocation_status") or item.get("status") or "EXECUTED"
            ).strip().upper()
            skill_input_ref = item.get("input_ref") or input_ref
            skill_output_ref = item.get("output_ref") or output_ref
            skill_started = item.get("started_at") or started_at
            skill_completed = item.get("completed_at") or completed_at
        elif _non_empty_string(item):
            skill_id = str(item).strip()
            skill_version = prompt_version
            invocation_status = "EXECUTED"
            skill_input_ref = input_ref
            skill_output_ref = output_ref
            skill_started = started_at
            skill_completed = completed_at
        else:
            continue
        records.append(
            {
                "skill_execution_id": f"SKILL-{run_id}-{task_id}-{index:02d}",
                "round_id": run_id,
                "task_id": task_id,
                "skill_id": str(skill_id),
                "skill_version": str(skill_version),
                "invocation_status": invocation_status,
                "input_ref": skill_input_ref,
                "output_ref": skill_output_ref,
                "started_at": skill_started,
                "completed_at": skill_completed,
            }
        )
    return records


def skills_executed(skill_executions: list[dict[str, Any]]) -> list[str]:
    return [
        str(item.get("skill_id"))
        for item in skill_executions
        if str(item.get("invocation_status", "")).upper() == "EXECUTED"
        and item.get("skill_id")
    ]
