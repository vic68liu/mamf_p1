from __future__ import annotations

from typing import Any

from . import EVALUATOR_VERSION
from .findings import assign_evaluation_finding_ids, make_finding

WEIGHT_KEYS = (
    "evidence_traceability",
    "completeness",
    "reasoning_consistency",
    "uncertainty_calibration",
    "reproducibility",
    "efficiency",
)


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _budget_score(value: float, budget: float) -> float:
    if budget <= 0:
        return 0.0
    if value <= budget:
        return 100.0
    ratio = value / budget
    return max(0.0, min(100.0, 100.0 * (2.0 - ratio)))


def evaluate_result(
    result: dict[str, Any],
    validation: dict[str, Any],
    *,
    envelope: dict[str, Any],
    agent: dict[str, Any],
    config: dict[str, Any],
    execution_metrics: dict[str, Any] | None = None,
    run_input: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = context or {}
    execution_metrics = execution_metrics or {}
    run_input = run_input or {}
    policies = config["policies"]
    evaluation_policy = policies.get("evaluation") or {}
    weights_raw = evaluation_policy.get("weights") or {}
    weights = {key: float(weights_raw.get(key, 0.0)) for key in WEIGHT_KEYS}
    accept_threshold = float(evaluation_policy.get("accept_threshold", 85))
    conditional_threshold = float(evaluation_policy.get("conditional_threshold", 70))

    findings: list[dict[str, Any]] = [dict(item) for item in validation.get("findings", [])]
    conditions: list[str] = list(validation.get("conditions", []))
    hard_violations: list[str] = list(validation.get("hard_violations", []))
    evaluated_at = context.get("evaluated_at") or envelope.get("as_of") or ""
    efficiency_incomplete = False

    def build_evaluation(
        dimensions: dict[str, float],
        score: float,
        verdict: str,
        accepted: bool,
        extra_findings: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        all_findings = findings + list(extra_findings or [])
        return {
            "evaluation_id": f"EVAL-{envelope['task_id']}-{agent['id']}",
            "run_id": envelope["run_id"],
            "task_id": envelope["task_id"],
            "agent_id": agent["id"],
            "agent_version": agent["version"],
            "evaluator_version": str(evaluation_policy.get("evaluator_version", EVALUATOR_VERSION)),
            "evaluated_at": evaluated_at,
            "weights": weights,
            "dimensions": dimensions,
            "score": score,
            "verdict": verdict,
            "accepted": accepted,
            "conditions": conditions,
            "hard_policy_violations": hard_violations,
            "efficiency_incomplete": efficiency_incomplete,
            "findings": assign_evaluation_finding_ids(all_findings, envelope["task_id"]),
            "human_approval_required": verdict != "ACCEPTED",
        }

    if not validation.get("contract_valid"):
        zero = {key: 0.0 for key in WEIGHT_KEYS}
        return build_evaluation(zero, 0.0, "REJECTED", False)

    # Dimension 1: evidence traceability.
    evidence_refs = result.get("evidence_refs") or []
    if not evidence_refs:
        evidence_score = 0.0
    else:
        result_findings = result.get("findings") or []
        if result_findings:
            covered = sum(
                1
                for item in result_findings
                if isinstance(item, dict)
                and isinstance(item.get("evidence_ref"), str)
                and item["evidence_ref"].strip()
            )
            evidence_score = 100.0 * covered / len(result_findings)
        else:
            evidence_score = 100.0

    # Dimension 2: completeness.
    completeness = 100.0
    roles_requiring_findings = set(evaluation_policy.get("roles_requiring_findings") or [])
    if agent["role"] in roles_requiring_findings and not (result.get("findings") or []):
        completeness -= 30.0
        findings.append(
            make_finding(
                "EMPTY_FINDINGS",
                "MINOR",
                "EVALUATION",
                "Agent result contains no findings for a role that requires them.",
                f"agent_id='{agent['id']}', role='{agent['role']}', findings=[]",
                "The evaluation has limited evidence of analysis coverage.",
                "Require at least one evidence-backed finding for this role.",
                human_approval_required=False,
            )
        )
    if len(str(result.get("summary", "")).strip()) < 10:
        completeness -= 10.0
        findings.append(
            make_finding(
                "INCOMPLETE_SUMMARY",
                "MINOR",
                "EVALUATION",
                "Agent result summary is missing or too short to explain its conclusion.",
                f"summary_length={len(str(result.get('summary', '')).strip())}",
                "Consumers cannot understand the agent's conclusion from the output.",
                "Provide a meaningful summary of the analysis and conclusion.",
                human_approval_required=False,
            )
        )

    # Dimension 3: reasoning consistency.
    consistency = 100.0
    if validation.get("risk_inconsistent"):
        consistency -= 40.0
    if validation.get("unexplained_disagreement"):
        consistency -= 25.0

    # Dimension 4: uncertainty calibration.
    calibration = 100.0
    confidence = float(result.get("confidence", 0.0))
    limitations = result.get("limitations") or []
    max_without_limitations = float(evaluation_policy.get("max_confidence_without_limitations", 0.90))
    max_when_degraded = float(evaluation_policy.get("max_confidence_when_degraded", 0.75))
    if confidence > max_without_limitations and not limitations:
        calibration -= 20.0
        findings.append(
            make_finding(
                "OVERCONFIDENCE_WITHOUT_LIMITATIONS",
                "MINOR",
                "EVALUATION",
                "High confidence is reported without any stated limitations.",
                f"confidence={confidence}, limitations=[]",
                "Confidence appears over-calibrated relative to the uncertainty disclosure.",
                "State material limitations or calibrate confidence lower.",
                human_approval_required=False,
            )
        )
    data_quality = result.get("data_quality") or {}
    data_status = str(data_quality.get("status", "")).strip().upper()
    dq_policy = policies.get("data_quality") or {}
    degraded_statuses = {
        str(item).upper() for item in (dq_policy.get("degraded_statuses") or [])
    } | {str(item).upper() for item in (dq_policy.get("stale_statuses") or [])}
    if data_status in degraded_statuses and confidence > max_when_degraded:
        calibration -= 30.0
        findings.append(
            make_finding(
                "CONFIDENCE_NOT_CALIBRATED_TO_DATA_QUALITY",
                "MINOR",
                "EVALUATION",
                "Confidence is high relative to reported stale or degraded data quality.",
                f"confidence={confidence}, data_quality.status='{data_status}', max={max_when_degraded}",
                "Confidence overstates the reliability of lower-quality inputs.",
                "Lower confidence or explain why confidence remains justified despite data quality.",
                human_approval_required=False,
            )
        )

    # Dimension 5: reproducibility / provenance.
    reproducibility = 100.0
    inputs = run_input.get("inputs") if isinstance(run_input.get("inputs"), dict) else {}
    input_ref = result.get("input_ref")
    if input_ref not in inputs:
        reproducibility -= 30.0
        findings.append(
            make_finding(
                "UNRESOLVED_INPUT_REF",
                "MINOR",
                "PROVENANCE",
                "Agent input_ref cannot be resolved in the run inputs registry.",
                f"input_ref='{input_ref}', available_inputs={sorted(inputs.keys())}",
                "The result cannot be fully traced back to a registered input payload.",
                "Reference an input that exists in the run input package.",
                human_approval_required=False,
            )
        )
    expected_model = agent.get("model_config_ref")
    if expected_model and result.get("model_config_ref") != expected_model:
        reproducibility -= 20.0
        findings.append(
            make_finding(
                "MODEL_CONFIG_MISMATCH",
                "MINOR",
                "PROVENANCE",
                "Result model_config_ref does not match the registered Agent configuration.",
                f"expected='{expected_model}', got='{result.get('model_config_ref')}'",
                "Model provenance for the output is not reproducible.",
                "Use the registered model configuration reference in the Agent output.",
                human_approval_required=False,
            )
        )

    # Dimension 6: efficiency.
    budgets = evaluation_policy.get("budgets") or {}
    duration_budget = float(budgets.get("max_duration_ms", 300000))
    token_budget = float(budgets.get("max_tokens", 20000))
    result_metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
    duration_ms = execution_metrics.get("duration_ms")
    if duration_ms is None:
        duration_ms = result_metrics.get("duration_ms")
    token_usage = execution_metrics.get("token_usage")
    if token_usage is None:
        token_usage = result_metrics.get("token_usage")

    efficiency_parts: list[float] = []
    budget_exceeded = False
    missing_metrics = False
    if _is_number(duration_ms):
        efficiency_parts.append(_budget_score(float(duration_ms), duration_budget))
        if float(duration_ms) > duration_budget:
            budget_exceeded = True
    else:
        missing_metrics = True
    if _is_number(token_usage):
        efficiency_parts.append(_budget_score(float(token_usage), token_budget))
        if float(token_usage) > token_budget:
            budget_exceeded = True
    else:
        missing_metrics = True

    if missing_metrics:
        efficiency_incomplete = True
        findings.append(
            make_finding(
                "MISSING_EXECUTION_METRICS",
                "MINOR",
                "EVALUATION",
                "Execution duration or token usage metrics are missing.",
                f"duration_ms={duration_ms!r}, token_usage={token_usage!r}",
                "Efficiency cannot be fully measured.",
                "Record duration_ms and token_usage for every execution.",
                human_approval_required=False,
            )
        )
    if not efficiency_parts:
        efficiency = 80.0
    else:
        efficiency = min(efficiency_parts)
        if missing_metrics:
            efficiency = min(efficiency, 85.0)
    if budget_exceeded:
        findings.append(
            make_finding(
                "EFFICIENCY_BUDGET_EXCEEDED",
                "MINOR",
                "EVALUATION",
                "Agent execution exceeded its duration or token budget.",
                f"duration_ms={duration_ms!r} (budget {duration_budget:g}), token_usage={token_usage!r} (budget {token_budget:g})",
                "Agent efficiency is reduced; cost or latency may impact operations.",
                "Optimize the Agent or raise the budget through governed configuration change.",
                human_approval_required=False,
            )
        )

    dimensions = {
        "evidence_traceability": round(max(0.0, min(100.0, evidence_score)), 2),
        "completeness": round(max(0.0, min(100.0, completeness)), 2),
        "reasoning_consistency": round(max(0.0, min(100.0, consistency)), 2),
        "uncertainty_calibration": round(max(0.0, min(100.0, calibration)), 2),
        "reproducibility": round(max(0.0, min(100.0, reproducibility)), 2),
        "efficiency": round(max(0.0, min(100.0, efficiency)), 2),
    }
    score = round(
        sum(weights[key] * dimensions[key] for key in WEIGHT_KEYS),
        2,
    )

    extra_findings: list[dict[str, Any]] = []
    if hard_violations:
        verdict = "REJECTED"
        accepted = False
    elif conditions:
        if score >= conditional_threshold:
            verdict = "CONDITIONAL"
            accepted = True
        else:
            verdict = "REJECTED"
            accepted = False
            extra_findings.append(
                make_finding(
                    "EVALUATION_SCORE_REJECTED",
                    "CRITICAL",
                    "EVALUATION",
                    "Evaluation score is below the conditional threshold.",
                    f"score={score}, conditional_threshold={conditional_threshold}",
                    "The output does not meet minimum quality standards.",
                    "Reject the output and require a corrected Agent result.",
                )
            )
    elif score >= accept_threshold:
        verdict = "ACCEPTED"
        accepted = True
    elif score >= conditional_threshold:
        verdict = "CONDITIONAL"
        accepted = True
        conditions.append("LOW_EVALUATION_SCORE")
        extra_findings.append(
            make_finding(
                "EVALUATION_SCORE_BELOW_ACCEPTANCE",
                "MAJOR",
                "EVALUATION",
                "Evaluation score is below the acceptance threshold.",
                f"score={score}, accept_threshold={accept_threshold}",
                "The output requires human review before being treated as accepted.",
                "Review the low-scoring dimensions and require human approval before release.",
            )
        )
    else:
        verdict = "REJECTED"
        accepted = False
        extra_findings.append(
            make_finding(
                "EVALUATION_SCORE_REJECTED",
                "CRITICAL",
                "EVALUATION",
                "Evaluation score is below the conditional threshold.",
                f"score={score}, conditional_threshold={conditional_threshold}",
                "The output does not meet minimum quality standards.",
                "Reject the output and require a corrected Agent result.",
            )
        )

    return build_evaluation(dimensions, score, verdict, accepted, extra_findings)
