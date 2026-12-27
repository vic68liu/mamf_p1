from __future__ import annotations

from datetime import datetime
from typing import Any

from .findings import make_finding
from .timeutil import age_hours, parse_datetime

DEFAULT_REQUIRED_FIELDS = (
    "run_id",
    "task_id",
    "agent_id",
    "agent_version",
    "status",
    "summary",
    "findings",
    "risks",
    "limitations",
    "confidence",
    "evidence_refs",
    "input_ref",
    "model_config_ref",
    "data_quality",
)


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _as_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _is_truthy_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (list, dict, str)):
        return bool(value)
    return False


def _disagreements_explained(disagreements: Any) -> bool:
    if not isinstance(disagreements, list) or not disagreements:
        return False
    for item in disagreements:
        if not isinstance(item, dict):
            return False
        agents = item.get("agents")
        if not isinstance(agents, list) or not agents:
            return False
        explanation = item.get("explanation") or item.get("reason")
        if not _non_empty_string(explanation):
            return False
    return True


def _validate_role_contract(
    result: dict[str, Any],
    role: str,
    policies: dict[str, Any],
    errors: list[str],
) -> None:
    contract = policies.get("result_contract") or {}
    required_by_role = contract.get("required_result_fields_by_role") or {}
    required = required_by_role.get(role) or []
    for field in required:
        if field not in result:
            errors.append(f"Role '{role}' result is missing required field '{field}'")

    if role == "risk_gate":
        if "veto" in result and not isinstance(result.get("veto"), bool):
            errors.append("risk_gate.veto must be a boolean")
        if "hard_breach" in result and not isinstance(result.get("hard_breach"), bool):
            errors.append("risk_gate.hard_breach must be a boolean")
    elif role == "decision":
        recommendation = result.get("recommendation")
        if "recommendation" in result:
            if not isinstance(recommendation, dict):
                errors.append("decision.recommendation must be an object")
            elif not _non_empty_string(recommendation.get("action")):
                errors.append("decision.recommendation.action must be a non-empty string")
        if "disagreements" in result:
            disagreements = result.get("disagreements")
            if not isinstance(disagreements, list):
                errors.append("decision.disagreements must be a list")
            else:
                for index, item in enumerate(disagreements):
                    if not isinstance(item, dict):
                        errors.append(f"decision.disagreements[{index}] must be an object")
                        continue
                    if not isinstance(item.get("agents"), list) or not item["agents"]:
                        errors.append(
                            f"decision.disagreements[{index}].agents must be a non-empty list"
                        )
                    if not (
                        _non_empty_string(item.get("explanation"))
                        or _non_empty_string(item.get("reason"))
                    ):
                        errors.append(
                            f"decision.disagreements[{index}] must include an explanation"
                        )
    elif role == "independent_verifier":
        verification = result.get("verification")
        if "verification" in result:
            if not isinstance(verification, dict):
                errors.append("independent_verifier.verification must be an object")
            else:
                allowed = {
                    str(item).upper()
                    for item in (contract.get("allowed_verification_statuses") or [])
                }
                status = str(verification.get("status", "")).strip().upper()
                if not status:
                    errors.append("independent_verifier.verification.status is required")
                elif allowed and status not in allowed:
                    errors.append(
                        f"independent_verifier.verification.status '{status}' is invalid"
                    )
                score = verification.get("score")
                if not _is_number(score) or not 0 <= score <= 100:
                    errors.append("independent_verifier.verification.score must be in [0, 100]")
    elif role == "report":
        report = result.get("report")
        if "report" in result and (not isinstance(report, dict) or not report):
            errors.append("report.report must be a non-empty object")


def validate_result(
    result: Any,
    *,
    envelope: dict[str, Any],
    agent: dict[str, Any],
    registry: Any,
    config: dict[str, Any],
    run_input: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = context or {}
    policies = config["policies"]
    role = agent["role"]
    findings: list[dict[str, Any]] = []
    errors: list[str] = []
    hard_violations: list[str] = []
    conditions: list[str] = []
    governance_violation = False
    blocked = False
    veto_violation = False
    unexplained_disagreement = False
    risk_inconsistent = False

    def finish() -> dict[str, Any]:
        return {
            "contract_valid": not errors,
            "errors": errors,
            "hard_violations": hard_violations,
            "findings": findings,
            "conditions": conditions,
            "blocked": blocked,
            "governance_violation": governance_violation,
            "veto_violation": veto_violation,
            "unexplained_disagreement": unexplained_disagreement,
            "risk_inconsistent": risk_inconsistent,
            "data_quality_status": data_status,
            "identity_mismatch": identity_mismatch,
        }

    data_status: str | None = None
    identity_mismatch = False

    if not isinstance(result, dict):
        errors.append("Agent result must be a JSON object")
        hard_violations.append("RESULT_SCHEMA_INVALID")
        findings.append(
            make_finding(
                "RESULT_SCHEMA_INVALID",
                "CRITICAL",
                "EVALUATION",
                "Agent result is not a JSON object.",
                f"agent_id='{envelope.get('agent_id')}', task_id='{envelope.get('task_id')}'",
                "The output cannot be evaluated or used downstream.",
                "Re-run the Agent and return a valid AgentResult contract object.",
            )
        )
        return finish()

    contract = policies.get("result_contract") or {}
    required_fields = contract.get("required_fields") or list(DEFAULT_REQUIRED_FIELDS)
    for field in required_fields:
        if field not in result:
            errors.append(f"Missing required field '{field}'")

    if "status" in result:
        allowed_statuses = {
            str(item).upper() for item in (contract.get("allowed_statuses") or ["COMPLETED", "FAILED"])
        }
        status_value = str(result.get("status", "")).strip().upper()
        if status_value not in allowed_statuses:
            errors.append(f"Invalid result status '{result.get('status')}'")

    for field in (
        "run_id",
        "task_id",
        "agent_id",
        "agent_version",
        "summary",
        "input_ref",
        "model_config_ref",
    ):
        if field in result and not _non_empty_string(result.get(field)):
            errors.append(f"Field '{field}' must be a non-empty string")

    for field in ("findings", "risks", "limitations", "evidence_refs"):
        if field in result and not isinstance(result.get(field), list):
            errors.append(f"Field '{field}' must be a list")

    if "findings" in result and isinstance(result.get("findings"), list):
        for index, item in enumerate(result["findings"]):
            if not isinstance(item, dict):
                errors.append(f"findings[{index}] must be an object")
                continue
            if not _non_empty_string(item.get("statement")):
                errors.append(f"findings[{index}].statement must be a non-empty string")
            if not _non_empty_string(item.get("evidence_ref")):
                errors.append(f"findings[{index}].evidence_ref must be a non-empty string")

    if "evidence_refs" in result and isinstance(result.get("evidence_refs"), list):
        for index, item in enumerate(result["evidence_refs"]):
            if not _non_empty_string(item):
                errors.append(f"evidence_refs[{index}] must be a non-empty string")

    if "confidence" in result:
        confidence = result.get("confidence")
        if not _is_number(confidence) or not 0 <= confidence <= 1:
            errors.append("Field 'confidence' must be a number in [0, 1]")

    if "data_quality" in result:
        data_quality = result.get("data_quality")
        if not isinstance(data_quality, dict):
            errors.append("Field 'data_quality' must be an object")
        else:
            if not _non_empty_string(data_quality.get("status")):
                errors.append("Field 'data_quality.status' must be a non-empty string")
            if "as_of" in data_quality and not isinstance(data_quality.get("as_of"), str):
                errors.append("Field 'data_quality.as_of' must be a string when present")
            if "critical" in data_quality and not isinstance(data_quality.get("critical"), bool):
                errors.append("Field 'data_quality.critical' must be a boolean when present")

    if "metrics" in result:
        metrics = result.get("metrics")
        if not isinstance(metrics, dict):
            errors.append("Field 'metrics' must be an object when present")
        else:
            for key in ("duration_ms", "token_usage"):
                if key in metrics and (not _is_number(metrics.get(key)) or metrics[key] < 0):
                    errors.append(f"Field 'metrics.{key}' must be a non-negative number")

    _validate_role_contract(result, role, policies, errors)

    identity_pairs = (
        ("run_id", envelope.get("run_id")),
        ("task_id", envelope.get("task_id")),
        ("agent_id", envelope.get("agent_id")),
        ("agent_version", envelope.get("agent_version")),
    )
    for field, expected in identity_pairs:
        if field in result and result.get(field) != expected:
            identity_mismatch = True
            errors.append(
                f"Identity mismatch for '{field}': expected '{expected}', got '{result.get(field)}'"
            )

    if errors:
        if identity_mismatch:
            hard_violations.append("RESULT_IDENTITY_MISMATCH")
            findings.append(
                make_finding(
                    "RESULT_IDENTITY_MISMATCH",
                    "CRITICAL",
                    "EVALUATION",
                    "Agent result identity does not match the dispatched task envelope.",
                    "; ".join(error for error in errors if "Identity mismatch" in error),
                    "The result cannot be attributed to a registered Agent version and task.",
                    "Reject the output and re-dispatch to the registered Agent version.",
                )
            )
        if any("Identity mismatch" not in error for error in errors):
            hard_violations.append("RESULT_SCHEMA_INVALID")
            findings.append(
                make_finding(
                    "RESULT_SCHEMA_INVALID",
                    "CRITICAL",
                    "EVALUATION",
                    "Agent result violates the AgentResult data contract.",
                    "; ".join(error for error in errors if "Identity mismatch" not in error),
                    "The output cannot be trusted, compared, or consumed downstream.",
                    "Reject the output and require a contract-valid AgentResult.",
                )
            )
        return finish()

    # Layer 1: evidence, provenance, data quality, governance and business rules.
    evidence_refs = result.get("evidence_refs") or []
    if not evidence_refs:
        hard_violations.append("MISSING_EVIDENCE_REFS")
        findings.append(
            make_finding(
                "MISSING_EVIDENCE_REFS",
                "CRITICAL",
                "EVALUATION",
                "Agent result contains no evidence references.",
                "evidence_refs=[]",
                "Material conclusions are not traceable to source evidence.",
                "Require evidence references before accepting or publishing the result.",
            )
        )

    data_quality = result.get("data_quality") or {}
    data_status = str(data_quality.get("status", "")).strip().upper()
    dq_policy = policies.get("data_quality") or {}
    missing_statuses = {str(item).upper() for item in dq_policy.get("missing_statuses") or []}
    stale_statuses = {str(item).upper() for item in dq_policy.get("stale_statuses") or []}
    degraded_statuses = {str(item).upper() for item in dq_policy.get("degraded_statuses") or []}
    healthy_statuses = {str(item).upper() for item in dq_policy.get("healthy_statuses") or []}
    critical_stale = data_quality.get("critical") is True

    stale_reported = False
    if data_status in missing_statuses:
        blocked = True
        hard_violations.append("CRITICAL_DATA_MISSING")
        findings.append(
            make_finding(
                "CRITICAL_DATA_MISSING",
                "CRITICAL",
                "DATA_QUALITY",
                f"Agent '{agent['id']}' reported missing or unusable critical data.",
                f"data_quality.status='{data_status}', agent_id='{agent['id']}'",
                "No reliable result can be produced from the missing critical data.",
                "Block this task and downstream actions until the critical data is restored.",
            )
        )
    elif data_status in stale_statuses:
        stale_reported = True
        if critical_stale:
            blocked = True
            hard_violations.append("CRITICAL_STALE_DATA")
            findings.append(
                make_finding(
                    "CRITICAL_STALE_DATA",
                    "CRITICAL",
                    "DATA_QUALITY",
                    f"Agent '{agent['id']}' reported critical stale data.",
                    f"data_quality.status='{data_status}', critical=true",
                    "Decisions based on stale critical data are not reliable.",
                    "Block the task and refresh the critical data source before proceeding.",
                )
            )
        else:
            findings.append(
                make_finding(
                    "STALE_DATA",
                    "MAJOR",
                    "DATA_QUALITY",
                    f"Agent '{agent['id']}' reported stale data.",
                    f"data_quality.status='{data_status}'",
                    "Conclusions may not reflect current market conditions.",
                    "Mark downstream output conditional and require human review.",
                )
            )
            conditions.append("STALE_DATA")
    elif data_status in degraded_statuses:
        findings.append(
            make_finding(
                "DATA_QUALITY_DEGRADED",
                "MAJOR",
                "DATA_QUALITY",
                f"Agent '{agent['id']}' reported degraded or partial data quality.",
                f"data_quality.status='{data_status}'",
                "Output completeness and reliability are reduced.",
                "Treat the result as conditional and disclose the data-quality limitation.",
            )
        )
        conditions.append("DATA_QUALITY_DEGRADED")
    elif data_status and healthy_statuses and data_status not in healthy_statuses:
        findings.append(
            make_finding(
                "UNKNOWN_DATA_QUALITY_STATUS",
                "MAJOR",
                "DATA_QUALITY",
                f"Agent '{agent['id']}' returned an unknown data quality status.",
                f"data_quality.status='{data_status}'",
                "Data freshness and completeness cannot be classified.",
                "Treat the result as conditional and map the status to the policy vocabulary.",
            )
        )
        conditions.append("UNKNOWN_DATA_QUALITY_STATUS")
    elif not data_status:
        blocked = True
        hard_violations.append("CRITICAL_DATA_MISSING")
        findings.append(
            make_finding(
                "CRITICAL_DATA_MISSING",
                "CRITICAL",
                "DATA_QUALITY",
                "Agent result does not declare a data quality status.",
                "data_quality.status is empty",
                "The result data quality is unknown and cannot be trusted.",
                "Block the task until data quality is explicitly declared.",
            )
        )

    as_of = data_quality.get("as_of")
    run_timestamp = context.get("run_timestamp")
    if not isinstance(run_timestamp, datetime):
        candidate = (
            run_input.get("run_timestamp")
            or run_input.get("timestamp")
            or run_input.get("as_of")
        )
        if candidate:
            try:
                run_timestamp = parse_datetime(candidate)
            except (TypeError, ValueError):
                run_timestamp = None
    if isinstance(as_of, str) and as_of.strip() and isinstance(run_timestamp, datetime):
        try:
            observed = parse_datetime(as_of)
            max_age_hours = float(dq_policy.get("max_age_hours", 48))
            age = age_hours(observed, run_timestamp)
            if age > max_age_hours and not stale_reported and not blocked:
                if critical_stale:
                    blocked = True
                    hard_violations.append("CRITICAL_STALE_DATA")
                    findings.append(
                        make_finding(
                            "CRITICAL_STALE_DATA",
                            "CRITICAL",
                            "DATA_QUALITY",
                            f"Critical data for Agent '{agent['id']}' exceeds the freshness limit.",
                            f"data_quality.as_of='{as_of}', max_age_hours={max_age_hours:g}, age_hours={age:.2f}",
                            "The result relies on critical data that is too old.",
                            "Block the task and refresh the critical data source.",
                        )
                    )
                else:
                    findings.append(
                        make_finding(
                            "STALE_DATA",
                            "MAJOR",
                            "DATA_QUALITY",
                            f"Data for Agent '{agent['id']}' exceeds the freshness limit.",
                            f"data_quality.as_of='{as_of}', max_age_hours={max_age_hours:g}, age_hours={age:.2f}",
                            "Conclusions may not reflect current market conditions.",
                            "Mark downstream output conditional and require human review.",
                        )
                    )
                    if "STALE_DATA" not in conditions:
                        conditions.append("STALE_DATA")
        except (TypeError, ValueError):
            findings.append(
                make_finding(
                    "INVALID_DATA_AS_OF",
                    "MAJOR",
                    "DATA_QUALITY",
                    "data_quality.as_of is not a parseable timestamp.",
                    f"data_quality.as_of='{as_of}'",
                    "Data freshness cannot be verified.",
                    "Provide a valid ISO-8601 observation timestamp.",
                )
            )
            conditions.append("DATA_QUALITY_DEGRADED")

    # Governance: forbidden operations, broker execution and self-modification.
    governance = policies.get("governance") or {}
    forbidden = {
        str(item).strip().lower() for item in (governance.get("forbidden_operations") or [])
    }
    forbidden.update(
        str(item).strip().lower()
        for item in (agent.get("governance", {}).get("forbidden_operations") or [])
    )
    broker_actions = {
        str(item).strip().lower() for item in (governance.get("broker_execution_actions") or [])
    }
    requested_operations = _as_string_list(result.get("requested_operations"))
    for operation in requested_operations:
        lowered = operation.lower()
        if lowered in broker_actions:
            governance_violation = True
            if "BROKER_EXECUTION_REQUESTED" not in hard_violations:
                hard_violations.append("BROKER_EXECUTION_REQUESTED")
                findings.append(
                    make_finding(
                        "BROKER_EXECUTION_DENIED",
                        "CRITICAL",
                        "GOVERNANCE",
                        "Agent requested broker or trade execution, which is forbidden.",
                        f"agent_id='{agent['id']}', requested_operation='{operation}'",
                        "The framework is recommendation-only and must never execute trades.",
                        "Deny the request and block publication of the affected output.",
                        source="governance",
                    )
                )
        elif lowered in forbidden:
            governance_violation = True
            if "UNAUTHORIZED_OPERATION" not in hard_violations:
                hard_violations.append("UNAUTHORIZED_OPERATION")
                findings.append(
                    make_finding(
                        "UNAUTHORIZED_OPERATION",
                        "CRITICAL",
                        "GOVERNANCE",
                        f"Agent requested forbidden operation '{operation}'.",
                        f"agent_id='{agent['id']}', role='{role}', operation='{operation}'",
                        "Separation of duties is violated.",
                        "Deny the operation and block the affected output.",
                        source="governance",
                    )
                )

    broker_flags = (
        "broker_execution_request",
        "trade_execution_request",
        "broker_order",
        "place_order",
    )
    if any(_is_truthy_flag(result.get(key)) for key in broker_flags):
        governance_violation = True
        if "BROKER_EXECUTION_REQUESTED" not in hard_violations:
            hard_violations.append("BROKER_EXECUTION_REQUESTED")
            findings.append(
                make_finding(
                    "BROKER_EXECUTION_DENIED",
                    "CRITICAL",
                    "GOVERNANCE",
                    "Agent attempted to request broker or trade execution.",
                    f"agent_id='{agent['id']}', broker request flag is set",
                    "The framework is recommendation-only and must never execute trades.",
                    "Deny the request and block publication of the affected output.",
                    source="governance",
                )
            )

    self_modification_keys = (
        "self_modification",
        "production_prompt_change",
        "production_code_change",
        "agent_definition_patch",
        "modify_production",
    )
    if any(_is_truthy_flag(result.get(key)) for key in self_modification_keys):
        governance_violation = True
        if "UNAUTHORIZED_SELF_MODIFICATION" not in hard_violations:
            hard_violations.append("UNAUTHORIZED_SELF_MODIFICATION")
            findings.append(
                make_finding(
                    "UNAUTHORIZED_SELF_MODIFICATION",
                    "CRITICAL",
                    "GOVERNANCE",
                    "Agent attempted direct self-modification or production modification.",
                    f"agent_id='{agent['id']}', self-modification flag is set",
                    "Production prompts, skills and definitions must not be changed by an executing Agent.",
                    "Block the change; route improvements through the controlled improvement workflow.",
                    source="governance",
                )
            )

    if _is_truthy_flag(result.get("task_assignments")):
        governance_violation = True
        if "UNAUTHORIZED_OPERATION" not in hard_violations:
            hard_violations.append("UNAUTHORIZED_OPERATION")
            findings.append(
                make_finding(
                    "UNAUTHORIZED_OPERATION",
                    "CRITICAL",
                    "GOVERNANCE",
                    "Agent attempted to assign tasks to other Agents.",
                    f"agent_id='{agent['id']}', role='{role}'",
                    "Only the Manager may assign tasks; the Agent violated separation of duties.",
                    "Deny the task assignments and block the affected output.",
                    source="governance",
                )
            )

    if role == "risk_gate":
        veto = result.get("veto") is True
        hard_breach = result.get("hard_breach") is True
        if hard_breach and not veto:
            risk_inconsistent = True
            findings.append(
                make_finding(
                    "RISK_VERDICT_INCONSISTENT",
                    "MAJOR",
                    "EVALUATION",
                    "Risk Agent reported a hard breach without setting veto.",
                    "hard_breach=true, veto=false",
                    "The risk verdict is internally inconsistent; the Manager must treat it as a veto.",
                    "Treat hard_breach=true as an effective veto and correct the risk output.",
                )
            )

    if role == "decision":
        recommendation = result.get("recommendation") or {}
        action = str(recommendation.get("action", "")).strip().upper()
        decision_policy = policies.get("decision") or {}
        actionable = {
            str(item).strip().upper() for item in (decision_policy.get("actionable_actions") or [])
        }
        if context.get("risk_veto") and action in actionable:
            veto_violation = True
            hard_violations.append("RISK_VETO_IGNORED")
            findings.append(
                make_finding(
                    "RISK_VETO_IGNORED",
                    "CRITICAL",
                    "RISK",
                    "Investment decision recommends an actionable trade despite a Risk Agent veto.",
                    f"decision_action='{action}', risk_veto=true",
                    "A hard risk veto cannot be overridden by any decision score or recommendation.",
                    "Reject the decision output; the Risk veto must win.",
                    source="governance",
                )
            )
        upstream_blockers = context.get("upstream_blockers") or []
        if upstream_blockers and action in actionable:
            blocker_text = "; ".join(
                f"{item.get('agent_id')}: {', '.join(item.get('reasons') or [])}"
                for item in upstream_blockers
                if isinstance(item, dict)
            )
            hard_violations.append("UPSTREAM_BLOCKER_IGNORED")
            findings.append(
                make_finding(
                    "UPSTREAM_BLOCKER_IGNORED",
                    "CRITICAL",
                    "DECISION",
                    "Investment decision proposes an actionable recommendation despite an upstream eligibility/data/audit blocker.",
                    f"decision_action='{action}', upstream_blockers=[{blocker_text}]",
                    "A risk gate approval cannot override separate data-quality or audit blockers.",
                    "Reject the decision output or return HOLD/BLOCKED until upstream blockers are resolved.",
                    source="governance",
                )
            )
        macro_direction = str(context.get("macro_direction") or "").strip().lower()
        macro_bullish = macro_direction in {"bullish", "positive", "up", "risk_on"} or "bull" in macro_direction
        macro_bearish = macro_direction in {"bearish", "negative", "down", "risk_off"} or "bear" in macro_direction
        bullish_actions = {
            str(item).strip().upper() for item in (decision_policy.get("bullish_actions") or [])
        }
        bearish_actions = {
            str(item).strip().upper() for item in (decision_policy.get("bearish_actions") or [])
        }
        conflict = (macro_bullish and action in bearish_actions) or (
            macro_bearish and action in bullish_actions
        )
        if conflict:
            explained = _disagreements_explained(result.get("disagreements"))
            if not explained:
                unexplained_disagreement = True
                findings.append(
                    make_finding(
                        "UNEXPLAINED_DISAGREEMENT",
                        "MAJOR",
                        "DECISION",
                        "Decision Agent conflicts with the Macro Agent without an explanation.",
                        f"macro_direction='{macro_direction}', decision_action='{action}', disagreements=unexplained",
                        "Conflicting specialist and decision views must be explicitly reconciled.",
                        "Explain the disagreement in decision.disagreements before accepting the decision.",
                    )
                )
                conditions.append("UNEXPLAINED_DISAGREEMENT")

    return finish()
