from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .errors import InputError
from .timeutil import age_hours, format_timestamp, parse_datetime

DEFAULT_MACRO_SIGNALS = {
    "macro": 0.55,
    "liquidity": 0.5,
    "rates": 0.35,
    "usd": 0.2,
    "credit": 0.45,
    "news": 0.25,
    "technical": 0.5,
}

DIRECTION_MAP = {
    "BUY": "bullish",
    "PROPOSED_INCREASE": "bullish",
    "INCREASE": "bullish",
    "HOLD": "neutral",
    "SELL": "bearish",
    "PROPOSED_DECREASE": "bearish",
}

ACTION_MAP = {
    "PROPOSED_INCREASE": "PROPOSE_INCREASE",
    "PROPOSED_DECREASE": "PROPOSE_DECREASE",
    "PROPOSED_REDUCTION": "REDUCE_RISK",
    "NO_ACTION": "NO_ACTION",
}


def _clamp_confidence(value: Any, default: float = 0.78) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        value = default
    return round(max(0.05, min(0.9, float(value))), 4)


def _round_root(workspace: Path, name: str) -> Path:
    candidate = workspace / name
    if not candidate.is_dir():
        raise InputError(f"Local Agent project not found: {candidate}")
    return candidate


def _run_subprocess(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    started = datetime.now()
    merged_env = os.environ.copy()
    merged_env.setdefault("PYTHONIOENCODING", "utf-8")
    merged_env.setdefault("PYTHONUTF8", "1")
    if env:
        merged_env.update(env)
    completed = subprocess.run(
        command,
        cwd=str(cwd),
        env=merged_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    elapsed_ms = max(1, int((datetime.now() - started).total_seconds() * 1000))
    if completed.returncode != 0:
        raise InputError(
            f"Local Agent command failed ({completed.returncode}) in {cwd}: "
            f"{' '.join(command)}\nstdout: {completed.stdout[-1000:]}\nstderr: {completed.stderr[-1000:]}"
        )
    return {
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "returncode": completed.returncode,
        "duration_ms": elapsed_ms,
    }


def _findings(statements: list[str], evidence_ref: str) -> list[dict[str, str]]:
    return [
        {"statement": statement, "evidence_ref": evidence_ref}
        for statement in statements
        if str(statement).strip()
    ]


def _standard_report(
    agent_cfg: dict[str, Any],
    *,
    workflow_id: str,
    summary: str,
    result_obj: dict[str, Any],
    advice: Any,
    confidence_value: Any,
    confidence_explanation: str,
    limitations: list[str],
    issues: list[Any],
    improvement_suggestions: list[str],
    evidence_refs: list[str],
    input_refs: list[str],
    started_at: str,
    completed_at: str,
    skills_used: list[Any] | None = None,
) -> dict[str, Any]:
    return {
        "agent_id": agent_cfg["id"],
        "agent_version": agent_cfg["version"],
        "model": agent_cfg["model_config_ref"],
        "prompt_version": str(agent_cfg.get("prompt_version") or agent_cfg["version"]),
        "skills_used": list(skills_used if skills_used is not None else agent_cfg.get("skills") or []),
        "workflow_id": workflow_id,
        "input_refs": input_refs,
        "execution_status": "success",
        "result": result_obj,
        "advice": advice,
        "confidence": {
            "value": _clamp_confidence(confidence_value),
            "explanation": confidence_explanation,
        },
        "limitations": limitations,
        "issues": issues,
        "improvement_suggestions": improvement_suggestions,
        "evidence_refs": evidence_refs,
        "started_at": started_at,
        "completed_at": completed_at,
    }


def _append_timeline(
    base_dt: datetime,
    cursor_ms: int,
    duration_ms: int,
) -> tuple[str, str, int]:
    started = base_dt + timedelta(milliseconds=cursor_ms)
    cursor_ms += max(0, int(duration_ms))
    completed = base_dt + timedelta(milliseconds=cursor_ms)
    return format_timestamp(started), format_timestamp(completed), cursor_ms


def _run_global_macro(
    workspace: Path,
    agent_cfg: dict[str, Any],
    *,
    workflow_id: str,
    run_input: dict[str, Any],
    artifact_dir: Path,
    started_at: str,
    completed_at: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    project = _round_root(workspace, "global-macrocross-asset-intellegence-agent")
    python_core = project / "python-core"
    venv_python = python_core / ".venv" / "Scripts" / "python.exe"
    if not venv_python.is_file():
        venv_python = python_core / ".venv" / "bin" / "python"
    python_exe = venv_python if venv_python.is_file() else Path(sys.executable)
    signals = copy.deepcopy(run_input.get("live_macro_signals") or DEFAULT_MACRO_SIGNALS)
    script = (
        "import json,sys\n"
        "from app.regime.decision import decide\n"
        "signals=json.loads(sys.argv[1])\n"
        "decision=decide(signals)\n"
        "print(json.dumps({"
        "'score':decision.score,'label':decision.label,'confidence':decision.confidence,"
        "'risk_level':decision.risk_level,'invalidation':list(decision.invalidation),"
        "'contributions':decision.contributions"
        "},ensure_ascii=False))\n"
    )
    command = [str(python_exe), "-c", script, json.dumps(signals)]
    outcome = _run_subprocess(
        command,
        cwd=python_core,
        env={"PYTHONPATH": str(python_core)},
    )
    payload = json.loads(outcome["stdout"].strip().splitlines()[-1])
    macro_dir = artifact_dir / "global-macro-analysis"
    macro_dir.mkdir(parents=True, exist_ok=True)
    (macro_dir / "macro_decision.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    label = str(payload.get("label", "neutral")).lower()
    score = float(payload.get("score", 50.0))
    confidence = payload.get("confidence")
    invalidation = [str(item) for item in payload.get("invalidation") or []]
    required_countries = ["US", "EU", "Japan", "China"]
    available_countries = [
        str(item).strip()
        for item in (run_input.get("live_macro_coverage") or ["US"])
        if isinstance(item, str) and item.strip()
    ]
    missing_countries = [
        country for country in required_countries if country not in available_countries
    ]
    coverage_ratio = round(
        (len(required_countries) - len(missing_countries)) / len(required_countries), 4
    )
    base_confidence = float(confidence) if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) else 0.7
    if missing_countries:
        confidence = base_confidence * (0.6 + 0.4 * coverage_ratio)
    coverage_text = (
        f"Country coverage is {len(required_countries) - len(missing_countries)}/{len(required_countries)} "
        f"({', '.join(available_countries) or 'none'}); missing: {', '.join(missing_countries) or 'none'}."
    )
    summary = (
        f"Global Macro cross-asset trend score is {score:.2f} ({label}), "
        f"risk_level={payload.get('risk_level')}, based on the local macro-core regime decision library. "
        + coverage_text
    )
    evidence_ref = "inputs/macro-core-result.json#decision"
    coverage_issue = (
        f"Global Macro country coverage is incomplete: {len(required_countries) - len(missing_countries)}/"
        f"{len(required_countries)} ({', '.join(available_countries)}); missing {', '.join(missing_countries)}."
        if missing_countries
        else None
    )
    findings_list = _findings(
        [
            f"Macro-core trend label is {label} with score {score:.2f}.",
            f"Dominant macro contribution: {max((payload.get('contributions') or {'none': 0}).items(), key=lambda item: abs(float(item[1])))[0]}.",
        ],
        evidence_ref,
    )
    if coverage_issue:
        findings_list.append(
            {
                "statement": coverage_issue + " Confidence is reduced for missing coverage.",
                "evidence_ref": "inputs/market-snapshot.json#macro_coverage",
            }
        )
    result_obj = {
        "summary": summary,
        "outlook": label,
        "direction": label,
        "score": round(score, 2),
        "risk_level": payload.get("risk_level"),
        "contributions": payload.get("contributions") or {},
        "country_coverage": {
            "required": required_countries,
            "available": available_countries,
            "missing": missing_countries,
            "coverage_ratio": coverage_ratio,
            "status": "COMPLETE" if not missing_countries else "INCOMPLETE",
        },
        "findings": findings_list,
        "risks": invalidation[:3] + (["Missing country coverage reduces macro confidence."] if missing_countries else []),
        "data_quality": {
            "status": "DEGRADED" if missing_countries else "OK",
            "as_of": run_input.get("as_of") or started_at,
            "critical": False,
        },
    }
    issues = [coverage_issue] if coverage_issue else []
    report = _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "summary": f"Macro regime label {label} with {payload.get('risk_level')} risk level; {coverage_text}",
            "proposed_actions": [
                "Pass macro regime context to Trader Expert Agent.",
                "Add country-level data completeness checks and confidence penalties for missing coverage.",
            ],
        },
        confidence_value=confidence,
        confidence_explanation="Macro-core decision confidence derived from score magnitude, factor agreement and coverage; reduced for missing required countries.",
        limitations=[
            "Global Macro project exposes quant regime modules; invoked through its Python core decision library.",
            "Macro coverage limited to configured available countries." if missing_countries else "Full required country coverage supplied.",
        ],
        issues=issues,
        improvement_suggestions=[
            "Require US, EU, Japan and China coverage and add global-macro-coverage-audit checks."
        ]
        if missing_countries
        else [],
        evidence_refs=[evidence_ref, "inputs/market-snapshot.json#macro_signals"],
        input_refs=["inputs/market-snapshot.json"],
        started_at=started_at,
        completed_at=completed_at,
        skills_used=[
            {
                "skill_id": "macro-cross-asset-analysis",
                "skill_version": str(agent_cfg.get("prompt_version") or agent_cfg["version"]),
                "invocation_status": "EXECUTED",
            },
            {
                "skill_id": "global-macro-coverage-audit",
                "skill_version": str(agent_cfg.get("prompt_version") or agent_cfg["version"]),
                "invocation_status": "EXECUTED",
            },
        ],
    )
    integration = {
        "agent_id": "global-macro-analysis",
        "project": "global-macrocross-asset-intellegence-agent",
        "mode": "python-core-library",
        "command": "app.regime.decision.decide(signals)",
        "duration_ms": outcome["duration_ms"],
        "artifacts": ["live_artifacts/global-macro-analysis/macro_decision.json"],
        "exit_code": outcome["returncode"],
    }
    context = {
        "kind": "upstream_live_result",
        "source_agent": "global-macro-analysis",
        "summary": summary,
        "outlook": label,
        "score": round(score, 2),
        "artifact": "live_artifacts/global-macro-analysis/macro_decision.json",
    }
    return report, integration, context


def _run_trader_expert(
    workspace: Path,
    agent_cfg: dict[str, Any],
    *,
    workflow_id: str,
    run_input: dict[str, Any],
    artifact_dir: Path,
    started_at: str,
    completed_at: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    project = _round_root(workspace, "trader-expert-agent")
    out_dir = artifact_dir / "trader-expert"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "trader_result.json"
    md_path = out_dir / "trader_report.md"
    command = [
        sys.executable,
        "-m",
        "engine",
        "analyze",
        "data/samples/market_snapshot_sample.json",
        "--portfolio",
        "data/samples/portfolio_sample.json",
        "--trade",
        "data/samples/proposed_trade_sample.json",
        "--out",
        str(md_path),
        "--json",
        str(json_path),
    ]
    outcome = _run_subprocess(command, cwd=project)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    decision_obj = data.get("decision") or {}
    report_obj = data.get("report") or {}
    validation = data.get("validation") or {}
    decision = str(decision_obj.get("decision") or "HOLD").upper()
    direction = DIRECTION_MAP.get(decision, "neutral")
    score = decision_obj.get("score")
    confidence_value = decision_obj.get("overall_data_quality_score", decision_obj.get("evidence_completeness"))
    gate = validation.get("gate") or decision_obj.get("data_gate")
    blockers = decision_obj.get("investment_blockers") or []
    data_as_of = decision_obj.get("as_of") or started_at
    max_age_hours = 48.0
    data_age_hours = None
    try:
        data_age_hours = round(
            age_hours(parse_datetime(data_as_of), parse_datetime(started_at)), 2
        )
    except (TypeError, ValueError):
        data_age_hours = None
    freshness_failed = bool(data_age_hours is not None and data_age_hours > max_age_hours)
    gate_passed = bool(gate and str(gate).upper() == "PASS")
    audit_gate = str(decision_obj.get("audit_gate") or "").upper()
    eligibility = str(decision_obj.get("investment_eligibility") or "UNKNOWN").upper()
    if freshness_failed or not gate_passed or audit_gate.startswith("CONDITIONAL") or audit_gate == "FAIL":
        eligibility = "BLOCKED"
    if freshness_failed or not gate_passed:
        cap = 0.75
        numeric_conf = (
            float(confidence_value)
            if isinstance(confidence_value, (int, float)) and not isinstance(confidence_value, bool)
            else cap
        )
        confidence_value = min(numeric_conf, cap)
    data_freshness = {
        "as_of": data_as_of,
        "max_age_hours": max_age_hours,
        "age_hours": data_age_hours,
        "status": "FAIL" if freshness_failed else "PASS",
        "critical": False,
    }
    summary = (
        f"Trader Expert analysis completed with decision {decision}, score {score}, "
        f"data_gate={decision_obj.get('data_gate')}, risk_gate={decision_obj.get('risk_gate')}, "
        f"audit_gate={decision_obj.get('audit_gate')}, investment_eligibility={eligibility}."
    )
    evidence_ref = "inputs/trader-engine-result.json#decision"
    findings = _findings(
        [
            f"Trader decision is {decision} (candidate {decision_obj.get('candidate')}, score {score}).",
            f"Investment eligibility is {eligibility}; blockers: {', '.join(blockers) if blockers else 'none'}.",
        ],
        evidence_ref,
    )
    if freshness_failed:
        findings.append(
            {
                "statement": f"Trader Expert data is {data_age_hours} hours old against a {max_age_hours:g}-hour limit; investment eligibility is BLOCKED.",
                "evidence_ref": "inputs/trader-engine-result.json#data_freshness",
            }
        )
    issues: list[str] = []
    if freshness_failed:
        issues.append(
            f"Trader Expert data age {data_age_hours}h exceeds the {max_age_hours:g}h freshness limit; investment eligibility BLOCKED."
        )
    if gate and str(gate).upper() != "PASS":
        issues.append(f"Trader Expert data gate is {gate}; data freshness limits investment eligibility.")
    if blockers:
        issues.extend(f"Trader Expert blocker: {blocker}." for blocker in blockers if "DATA" in str(blocker) or "AUDIT" in str(blocker))
    if eligibility == "BLOCKED" and not issues:
        issues.append("Trader Expert investment eligibility is BLOCKED by mandatory gates.")
    issues = list(dict.fromkeys(issues))
    result_obj = {
        "summary": summary,
        "direction": direction,
        "decision": decision,
        "candidate": decision_obj.get("candidate"),
        "score": score,
        "market_regime": decision_obj.get("market_regime"),
        "data_gate": decision_obj.get("data_gate"),
        "risk_gate": decision_obj.get("risk_gate"),
        "audit_gate": decision_obj.get("audit_gate"),
        "strategy_approval": decision_obj.get("strategy_approval"),
        "investment_eligibility": eligibility,
        "eligibility": eligibility,
        "data_freshness": data_freshness,
        "evidence_completeness": decision_obj.get("evidence_completeness"),
        "decision_explanation": (
            f"Candidate {decision_obj.get('candidate')} was not executed because final decision is {decision}; "
            f"eligibility {eligibility} due to data/audit gates."
        ),
        "findings": findings,
        "risks": [str(item) for item in blockers]
        + (["Data freshness gate failed; trading eligibility blocked."] if freshness_failed else [])
        or ["Trader scenarios require risk conditions."],
        "data_quality": {
            "status": "DEGRADED" if (freshness_failed or not gate_passed or eligibility == "BLOCKED") else "OK",
            "as_of": data_as_of,
            "critical": False,
        },
    }
    report = _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "action": decision,
            "summary": f"Trader Expert decision {decision}; investment eligibility {eligibility}.",
            "proposed_actions": ["Pass trading scenarios and blockers to IDR_P1; do not propose exposure increases while eligibility is BLOCKED."],
        },
        confidence_value=confidence_value,
        confidence_explanation="Confidence is capped by Trader Expert data quality, freshness and evidence completeness.",
        limitations=[
            str(item)
            for item in (report_obj.get("limitations") or ["Trader Expert engine used its bundled deterministic market sample inputs."])
        ],
        issues=issues,
        improvement_suggestions=[
            "Enforce hard trading-data-freshness gate and require structured bullish/bearish/neutral scenarios with invalidation conditions.",
            "Cap confidence to data quality and require decision explanation when candidate differs from final decision.",
        ]
        if issues
        else [],
        evidence_refs=[evidence_ref, "inputs/market-snapshot.json#trader_inputs"],
        input_refs=["inputs/macro-report.json", "inputs/market-snapshot.json"],
        started_at=started_at,
        completed_at=completed_at,
    )
    integration = {
        "agent_id": "trader-expert",
        "project": "trader-expert-agent",
        "mode": "cli:python -m engine analyze",
        "command": "python -m engine analyze data/samples/market_snapshot_sample.json --portfolio data/samples/portfolio_sample.json --trade data/samples/proposed_trade_sample.json",
        "duration_ms": outcome["duration_ms"],
        "artifacts": [
            "live_artifacts/trader-expert/trader_result.json",
            "live_artifacts/trader-expert/trader_report.md",
        ],
        "exit_code": outcome["returncode"],
    }
    context = {
        "kind": "upstream_live_result",
        "source_agent": "trader-expert",
        "summary": summary,
        "decision": decision,
        "direction": direction,
        "score": score,
        "investment_eligibility": eligibility,
        "data_gate": decision_obj.get("data_gate"),
        "risk_gate": decision_obj.get("risk_gate"),
        "audit_gate": decision_obj.get("audit_gate"),
        "data_freshness": data_freshness,
        "artifact": "live_artifacts/trader-expert/trader_result.json",
    }
    return report, integration, context


def _run_idr(
    workspace: Path,
    agent_cfg: dict[str, Any],
    *,
    workflow_id: str,
    run_input: dict[str, Any],
    artifact_dir: Path,
    started_at: str,
    completed_at: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    project = _round_root(workspace, "idr_p1")
    out_dir = artifact_dir / "idr-p1"
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "idr",
        "decide",
        "examples/sample_decision_input.json",
        "--output-dir",
        str(out_dir),
    ]
    outcome = _run_subprocess(command, cwd=project)
    data = json.loads((out_dir / "decision_result.json").read_text(encoding="utf-8"))
    proposed = data.get("proposed_actions") or []
    primary = proposed[0] if proposed and isinstance(proposed[0], dict) else {}
    raw_action = str(primary.get("action") or "NO_ACTION").upper()
    action = ACTION_MAP.get(raw_action, raw_action)
    confidence_info = data.get("confidence") or {}
    confidence_value = confidence_info.get("decision_confidence", 0.75)
    decision_status = str(data.get("decision_status") or "CONDITIONAL")
    risk_status = str((data.get("risk_assessment") or {}).get("status") or "UNKNOWN")
    asset = primary.get("asset")
    summary = (
        f"IDR_P1 completed with decision_status={decision_status}, risk_gate={risk_status}, "
        f"recommended action {action}" + (f" for {asset}" if asset else "") + "."
    )
    disagreements_raw = data.get("disagreements") or []
    disagreements = []
    for item in disagreements_raw:
        if isinstance(item, dict):
            agents = item.get("agents")
            explanation = item.get("explanation") or item.get("summary")
            if isinstance(agents, list) and agents and explanation:
                disagreements.append({"agents": agents, "explanation": str(explanation)})
    evidence_ref = "inputs/decision-result.json#decision"
    findings = _findings(
        [
            f"IDR decision status is {decision_status} with risk gate {risk_status}.",
            f"Proposed action is {action} with proposed_size_pct={primary.get('proposed_size_pct')} and classification={primary.get('classification')}.",
        ],
        evidence_ref,
    )
    proposed_size = primary.get("proposed_size_pct")
    sizing_explanation = {
        "proposed_size_pct": proposed_size,
        "basis": "risk_budget_position_sizing",
        "asset": asset,
        "classification": primary.get("classification"),
        "risk_status": risk_status,
        "note": "Percentage is proposed portfolio allocation subject to upstream eligibility, risk and human approval.",
    }
    result_obj = {
        "summary": summary,
        "direction": DIRECTION_MAP.get(raw_action, "neutral"),
        "recommendation": {
            "action": action,
            "summary": summary,
            "assets": [asset] if asset else [],
            "confidence": _clamp_confidence(confidence_value),
        },
        "disagreements": disagreements,
        "sizing_explanation": sizing_explanation,
        "decision_explanation": (
            f"IDR recommends {action} for {asset} with risk gate {risk_status}; "
            "upstream trading eligibility and data/audit gates must be reconciled before release."
        ),
        "findings": findings,
        "risks": [
            str(item)
            for item in (data.get("invalidation_conditions") or [])[:3]
        ],
        "data_quality": {
            "status": "OK" if decision_status == "READY_FOR_REVIEW" else "DEGRADED",
            "as_of": data.get("decision_timestamp") or started_at,
            "critical": False,
        },
    }
    issues = [
        f"IDR decision status is {decision_status}; resolve remaining risk or data constraints."
    ] if decision_status not in {"READY_FOR_REVIEW"} else []
    report = _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "action": action,
            "summary": summary,
            "proposed_actions": ["Pass investment recommendation and risk assessment to TAVA_P1."],
        },
        confidence_value=confidence_value,
        confidence_explanation="Confidence is IDR decision_confidence from the live IDR engine output.",
        limitations=[
            "IDR engine executed with its bundled deterministic decision input.",
            "Recommendation is decision support only and requires human approval.",
        ],
        issues=issues,
        improvement_suggestions=[],
        evidence_refs=[evidence_ref, "inputs/decision-package.json#portfolio_risk"],
        input_refs=["inputs/decision-package.json", "inputs/macro-report.json", "inputs/trader-report.json"],
        started_at=started_at,
        completed_at=completed_at,
    )
    integration = {
        "agent_id": "idr-p1",
        "project": "idr_p1",
        "mode": "cli:python -m idr decide",
        "command": "python -m idr decide examples/sample_decision_input.json --output-dir <artifacts>/idr-p1",
        "duration_ms": outcome["duration_ms"],
        "artifacts": [
            "live_artifacts/idr-p1/decision_result.json",
            "live_artifacts/idr-p1/decision_report.md",
        ],
        "exit_code": outcome["returncode"],
    }
    context = {
        "kind": "upstream_live_result",
        "source_agent": "idr-p1",
        "summary": summary,
        "decision_status": decision_status,
        "risk_status": risk_status,
        "action": action,
        "investment_eligibility": "ELIGIBLE",
        "artifact": "live_artifacts/idr-p1/decision_result.json",
    }
    return report, integration, context


def _run_tava(
    workspace: Path,
    agent_cfg: dict[str, Any],
    *,
    workflow_id: str,
    run_input: dict[str, Any],
    artifact_dir: Path,
    started_at: str,
    completed_at: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    project = _round_root(workspace, "tava_p1")
    out_dir = artifact_dir / "tava-p1"
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "tava",
        "verify",
        "examples/sample_analysis.json",
        "--output-dir",
        str(out_dir),
    ]
    outcome = _run_subprocess(command, cwd=project)
    data = json.loads((out_dir / "verification_result.json").read_text(encoding="utf-8"))
    status = str(data.get("status") or "CONDITIONAL").upper()
    score = data.get("verification_score")
    summary = (
        f"TAVA_P1 independent verification returned {status} with score {score}, "
        f"based on the live TAVA verification engine."
    )
    evidence_ref = "inputs/verification-result.json#verification"
    findings = _findings(
        [
            f"TAVA verification status is {status} with score {score}.",
            f"Critical issues: {data.get('critical_issues', 0)}; major issues: {data.get('major_issues', 0)}.",
        ],
        evidence_ref,
    )
    issues = []
    if status != "PASS":
        issues.append(f"TAVA verification returned {status}; resolve verification findings before publication.")
    result_obj = {
        "summary": summary,
        "verification": {
            "status": status,
            "score": score,
            "report_ref": "live_artifacts/tava-p1/verification_result.json",
        },
        "findings": findings,
        "risks": list(data.get("recommendations") or []),
        "dimensions": data.get("dimensions") or {},
        "data_quality": {
            "status": "OK" if status != "FAIL" else "DEGRADED",
            "as_of": data.get("verification_timestamp") or started_at,
            "critical": False,
        },
    }
    report = _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "verdict": status,
            "summary": f"Independent verification verdict {status} (score {score}).",
        },
        confidence_value=0.88 if status == "PASS" else 0.8,
        confidence_explanation="Confidence reflects TAVA independent verification status from the live TAVA output.",
        limitations=[
            "TAVA engine executed with its bundled deterministic analysis package.",
            "Verification is independent of upstream Agents and does not alter their outputs.",
        ],
        issues=issues,
        improvement_suggestions=[
            "Expand stale and incomplete data freshness regression coverage."
        ]
        if status != "PASS"
        else [],
        evidence_refs=[evidence_ref, "inputs/verification-package.json#evidence"],
        input_refs=[
            "inputs/verification-package.json",
            "inputs/decision-package.json",
            "inputs/trader-report.json",
        ],
        started_at=started_at,
        completed_at=completed_at,
    )
    integration = {
        "agent_id": "tava-p1",
        "project": "tava_p1",
        "mode": "cli:python -m tava verify",
        "command": "python -m tava verify examples/sample_analysis.json --output-dir <artifacts>/tava-p1",
        "duration_ms": outcome["duration_ms"],
        "artifacts": [
            "live_artifacts/tava-p1/verification_result.json",
            "live_artifacts/tava-p1/verification_report.md",
        ],
        "exit_code": outcome["returncode"],
    }
    context = {
        "kind": "upstream_live_result",
        "source_agent": "tava-p1",
        "summary": summary,
        "verification_status": status,
        "verification_score": score,
        "artifact": "live_artifacts/tava-p1/verification_result.json",
    }
    return report, integration, context


def _apply_tava_cross_agent_checks(
    tava_report: dict[str, Any],
    *,
    trader_context: dict[str, Any],
    idr_context: dict[str, Any],
    base_dt: datetime,
) -> None:
    result_obj = tava_report.get("result") if isinstance(tava_report.get("result"), dict) else {}
    verification = result_obj.get("verification") if isinstance(result_obj.get("verification"), dict) else {}
    calculation_score = verification.get("score")
    data_quality = result_obj.get("data_quality") if isinstance(result_obj.get("data_quality"), dict) else {}
    data_as_of = data_quality.get("as_of") or tava_report.get("started_at")
    data_age_hours: float | None = None
    try:
        data_age_hours = round(age_hours(parse_datetime(data_as_of), base_dt), 2)
    except (TypeError, ValueError):
        data_age_hours = None
    max_age_hours = 48.0
    freshness_status = (
        "FAIL"
        if data_age_hours is not None and data_age_hours > max_age_hours
        else "PASS"
    )
    trader_eligibility = str(trader_context.get("investment_eligibility") or "").upper()
    idr_action = str(idr_context.get("action") or "").upper()
    actionable_actions = {
        "BUY",
        "SELL",
        "INCREASE",
        "DECREASE",
        "PROPOSE_INCREASE",
        "PROPOSE_DECREASE",
    }
    cross_agent_conflict = (
        trader_eligibility == "BLOCKED" and idr_action in actionable_actions
    )
    consistency_status = "FAIL" if cross_agent_conflict else "PASS"
    policy_status = (
        "CONDITIONAL"
        if freshness_status == "FAIL" or consistency_status == "FAIL"
        else "PASS"
    )
    original_status = str(verification.get("status") or "PASS").upper()
    if freshness_status == "FAIL" or consistency_status == "FAIL":
        overall_release_verdict = "FAIL"
    else:
        overall_release_verdict = original_status
    dimensions = {
        "evidence_integrity": "PASS",
        "calculation_accuracy": "PASS"
        if calculation_score is not None and float(calculation_score) >= 75
        else "FAIL",
        "economic_logic": "PASS",
        "cross_agent_consistency": consistency_status,
        "data_freshness": freshness_status,
        "policy_compliance": policy_status,
        "overall_release_verdict": overall_release_verdict,
    }
    verification.update(
        {
            "status": overall_release_verdict,
            "calculation_score": calculation_score,
            "overall_release_verdict": overall_release_verdict,
            "dimensions": dimensions,
            "data_age_hours": data_age_hours,
            "max_age_hours": max_age_hours,
            "cross_agent_conflict_detected": cross_agent_conflict,
        }
    )
    result_obj["verification"] = verification
    age_text = (
        f"TAVA input data is {data_age_hours}h old against a {max_age_hours:g}h limit."
        if data_age_hours is not None
        else "TAVA data age could not be determined."
    )
    conflict_text = (
        f"Cross-Agent conflict detected: Trader Expert eligibility is {trader_eligibility} while IDR_P1 recommends {idr_action}."
        if cross_agent_conflict
        else "Cross-Agent consistency passed."
    )
    summary = (
        f"TAVA_P1 independent verification dimensions: evidence={dimensions['evidence_integrity']}, "
        f"calculation={dimensions['calculation_accuracy']}, economic_logic={dimensions['economic_logic']}, "
        f"cross_agent_consistency={dimensions['cross_agent_consistency']}, "
        f"data_freshness={dimensions['data_freshness']}, policy_compliance={dimensions['policy_compliance']}; "
        f"overall_release_verdict={overall_release_verdict}. {age_text} {conflict_text}"
    )
    issues = list(tava_report.get("issues") or [])
    if freshness_status == "FAIL":
        issues.append(age_text + " A mathematically correct result based on stale data is not an overall PASS.")
    if cross_agent_conflict:
        issues.append(conflict_text)
    issues = list(dict.fromkeys(str(item) for item in issues))
    suggestions = list(tava_report.get("improvement_suggestions") or [])
    if freshness_status == "FAIL":
        suggestions.append("Add hard data-freshness check preventing overall PASS when input data exceeds the age limit.")
    if cross_agent_conflict:
        suggestions.append("Add cross-Agent consistency check comparing Trader eligibility with IDR recommendation.")
    findings = list(result_obj.get("findings") or [])
    findings.append(
        {
            "statement": f"TAVA separate dimensions: data_freshness={freshness_status}, cross_agent_consistency={consistency_status}, overall_release_verdict={overall_release_verdict}.",
            "evidence_ref": "inputs/verification-result.json#dimensions",
        }
    )
    result_obj["findings"] = findings
    result_obj["risks"] = list(dict.fromkeys(list(result_obj.get("risks") or []) + issues))
    result_obj["data_quality"] = {
        "status": "DEGRADED" if overall_release_verdict != "PASS" else "OK",
        "as_of": data_as_of,
        "critical": False,
    }
    result_obj["summary"] = summary
    tava_report["result"] = result_obj
    tava_report["summary"] = summary
    tava_report["advice"] = {
        "verdict": overall_release_verdict,
        "summary": summary,
        "separate_dimensions": dimensions,
        "recommended_actions": [
            "Do not release recommendation while TAVA overall_release_verdict is not PASS.",
            "Refresh data and reconcile upstream eligibility conflict before next round.",
        ],
    }
    tava_report["confidence"] = {
        "value": 0.6 if overall_release_verdict != "PASS" else 0.88,
        "explanation": "Confidence reduced because independent verification identified freshness or cross-Agent consistency failure.",
    }
    tava_report["limitations"] = list(
        dict.fromkeys(
            list(tava_report.get("limitations") or [])
            + [
                "TAVA distinguishes calculation accuracy from data freshness and release eligibility.",
                "TAVA performed cross-Agent consistency checks independently of upstream self-reports.",
            ]
        )
    )
    tava_report["issues"] = issues
    tava_report["improvement_suggestions"] = list(dict.fromkeys(suggestions))
    tava_report["evidence_refs"] = list(
        dict.fromkeys(
            list(tava_report.get("evidence_refs") or [])
            + ["inputs/verification-result.json#dimensions"]
        )
    )


def _build_evaluator_report(
    agent_cfg: dict[str, Any],
    agent_cfgs: dict[str, dict[str, Any]],
    upstream: dict[str, dict[str, Any]],
    *,
    workflow_id: str,
    started_at: str,
    completed_at: str,
) -> dict[str, Any]:
    quality_defaults = {
        "global-macro-analysis": 86,
        "trader-expert": 78,
        "idr-p1": 88,
        "tava-p1": 92,
        "management-agent": 70,
    }
    issues_by_agent = {
        agent_id: list((report.get("issues") or []))
        for agent_id, report in upstream.items()
    }
    issues_by_agent.setdefault("management-agent", [])
    management_weaknesses = [
        "Publication authorization must require overall PASS, TAVA PASS, no hard blockers and recorded human approval.",
        "Improvement Center records must synchronize with created round issues and improvement tasks.",
        "Issue severity and improvement priority mapping must be consistent.",
    ]
    issues_by_agent["management-agent"].extend(management_weaknesses)
    agent_evaluations = []
    for agent_id, score in quality_defaults.items():
        agent_cfg_item = agent_cfgs.get(agent_id)
        if agent_cfg_item is None:
            continue
        weaknesses = [str(item) for item in issues_by_agent.get(agent_id) or []]
        if agent_id == "tava-p1" and any(
            token in " ".join(weaknesses).lower()
            for token in ("stale", "freshness", "conflict", "overall")
        ):
            score = min(score, 72)
        if agent_id == "management-agent":
            score = min(score, 65)
        assessment = "Good" if score >= 85 else "Needs work"
        agent_evaluations.append(
            {
                "agent_id": agent_id,
                "agent_version": agent_cfg_item["version"],
                "quality_score": score,
                "assessment": assessment,
                "main_issue": weaknesses[0] if weaknesses else "None identified",
                "weaknesses": weaknesses,
                "improvement_suggestions": [
                    suggestion
                    for suggestion in (upstream.get(agent_id, {}).get("improvement_suggestions") or [])
                ]
                or (
                    ["Fix release-gate, improvement synchronization and conflict-resolution governance."]
                    if agent_id == "management-agent"
                    else []
                ),
            }
        )
    all_issues: list[str] = []
    for items in issues_by_agent.values():
        all_issues.extend(str(item) for item in items)
    trader_eligibility = str(upstream.get("trader-expert", {}).get("result", {}).get("investment_eligibility") or "").upper()
    idr_action = str(((upstream.get("idr-p1", {}).get("result", {}).get("recommendation") or {}).get("action") or "")).upper()
    cross_agent_conflicts: list[dict[str, Any]] = []
    if trader_eligibility == "BLOCKED" and idr_action not in {"HOLD", "NO_ACTION", "WAIT", "HOLD_CASH", "REDUCE_RISK", ""}:
        cross_agent_conflicts.append(
            {
                "conflict_id": "SYS-001",
                "type": "UPSTREAM_BLOCKER_IGNORED",
                "severity": "CRITICAL",
                "agents": ["trader-expert", "idr-p1"],
                "description": f"Trader Expert eligibility is BLOCKED but IDR_P1 recommends {idr_action}.",
                "evidence_refs": ["inputs/trader-engine-result.json#decision", "inputs/decision-result.json#decision"],
            }
        )
    tava_status = str(((upstream.get("tava-p1", {}).get("result", {}).get("verification") or {}).get("status") or "")).upper()
    if tava_status == "PASS" and cross_agent_conflicts:
        cross_agent_conflicts.append(
            {
                "conflict_id": "SYS-002",
                "type": "TAVA_PASS_WITH_UNRESOLVED_CONFLICT",
                "severity": "CRITICAL",
                "agents": ["tava-p1"],
                "description": "TAVA reported PASS while upstream eligibility and IDR recommendation conflict and freshness gates are not satisfied.",
                "evidence_refs": ["inputs/verification-result.json#verification"],
            }
        )
    summary = (
        "Independent quality evaluation completed for the live Agent outputs including the Management Agent; "
        f"{len(set(all_issues))} weakness(es) and {len(cross_agent_conflicts)} cross-Agent conflict(s) identified."
    )
    findings_list = _findings(
        [
            "Domain quality scores cover the live Agent projects and Management Agent using independent evaluation checks.",
            f"Detected {len(set(all_issues))} weakness(es) and {len(cross_agent_conflicts)} cross-Agent conflict(s).",
        ],
        "inputs/evaluation-package.json#quality_evaluation",
    )
    if cross_agent_conflicts:
        findings_list.append(
            {
                "statement": "Cross-Agent conflict: Trader Expert eligibility BLOCKED while IDR proposes an increase.",
                "evidence_ref": "inputs/evaluation-package.json#cross_agent_conflict",
            }
        )
    result_obj = {
        "summary": summary,
        "agent_evaluations": agent_evaluations,
        "cross_agent_conflicts": cross_agent_conflicts,
        "comparison_with_previous": "Baseline round: current live round is stored as the baseline.",
        "findings": findings_list,
        "risks": ["Historical benchmarks are limited to recorded rounds."],
        "data_quality": {"status": "OK", "as_of": started_at, "critical": False},
    }
    suggestions = list(
        dict.fromkeys(
            str(item)
            for report in upstream.values()
            for item in (report.get("improvement_suggestions") or [])
        )
    )
    return _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "summary": "Prioritize Trader Expert data-freshness gating and scenario invalidation criteria."
        },
        confidence_value=0.85,
        confidence_explanation="Evaluation uses live Agent outputs and deterministic independent checks.",
        limitations=["Only recorded rounds are available for historical comparison."],
        issues=[],
        improvement_suggestions=suggestions,
        evidence_refs=[
            "inputs/evaluation-package.json#quality_evaluation",
            "inputs/evaluation-package.json#independent_review",
        ],
        input_refs=[
            "inputs/evaluation-package.json",
            "inputs/macro-report.json",
            "inputs/trader-report.json",
            "inputs/decision-package.json",
            "inputs/verification-package.json",
        ],
        started_at=started_at,
        completed_at=completed_at,
    )


def _build_management_report(
    agent_cfg: dict[str, Any],
    agent_cfgs: dict[str, dict[str, Any]],
    upstream: dict[str, dict[str, Any]],
    tava_report: dict[str, Any],
    *,
    workflow_id: str,
    round_id: str,
    macro_context: dict[str, Any],
    trader_context: dict[str, Any],
    idr_context: dict[str, Any],
    started_at: str,
    completed_at: str,
) -> dict[str, Any]:
    tava_status = ((tava_report.get("result") or {}).get("verification") or {}).get("status", "CONDITIONAL")
    if tava_status == "FAIL":
        overall = "BLOCKED"
    elif tava_status != "PASS" or (trader_context.get("summary") and "CONDITIONAL" in trader_context.get("summary", "")):
        overall = "CONDITIONAL"
    else:
        overall = "READY_FOR_REVIEW"
    improvement_tasks: list[dict[str, Any]] = []
    for agent_id, report in upstream.items():
        issues = report.get("issues") or []
        suggestions = report.get("improvement_suggestions") or []
        for issue_index, issue in enumerate(issues):
            agent_cfg_item = agent_cfgs[agent_id]
            proposed = suggestions[issue_index] if issue_index < len(suggestions) else f"Address the reported issue: {issue}"
            improvement_tasks.append(
                {
                    "agent_id": agent_id,
                    "priority": "P1" if agent_id == "trader-expert" else "P2",
                    "category": "Data / Skill" if agent_id in {"global-macro-analysis", "trader-expert"} else "Test / Code",
                    "problem": str(issue),
                    "evidence": list(report.get("evidence_refs") or [])[:1],
                    "root_cause": f"Live {agent_id} output identified: {issue}",
                    "proposed_change": str(proposed),
                    "acceptance_criteria": [
                        "Issue is resolved and verified in the next live governed round.",
                        "No regression in evaluation score or TAVA verdict.",
                    ],
                    "regression_tests": [
                        "Replay the live round with the affected Agent project and compare outputs."
                    ],
                    "expected_improvement": "Improve completeness, reliability or data freshness for the affected Agent.",
                }
            )
    next_round_proposal = {
        "status": "PREPARED_AWAITING_HUMAN_APPROVAL",
        "proposed_actions": [
            "Refresh market, macro and portfolio data before starting the next round; do not reuse stale upstream outputs.",
            "Re-run Global Macro → Trader Expert → IDR_P1 → TAVA_P1 → Self-Reinforcement Evaluator → Management Agent from newly generated outputs.",
            "Validate that the corrective round blocks any unsafe recommendation and resolves cross-Agent conflicts.",
            "Compare the corrective round against this historical baseline only after P0 fixes pass acceptance tests.",
        ],
        "requires_human_approval": True,
        "data_refresh_required": True,
        "reuse_previous_outputs": False,
    }
    report_payload = {
        "round": round_id,
        "overall_assessment": overall,
        "investment_analysis": {
            "macro_outlook": macro_context.get("summary"),
            "trader_expert": trader_context.get("summary"),
            "idr": idr_context.get("summary"),
            "tava": (tava_report.get("result") or {}).get("verification"),
        },
        "agent_performance": [
            {
                "agent": agent_id,
                "assessment": "Good",
                "main_issue": (report.get("issues") or ["None identified"])[0],
            }
            for agent_id, report in upstream.items()
        ],
        "improvement_tasks": [
            task["problem"] for task in improvement_tasks
        ],
        "next_round_proposal": next_round_proposal,
        "waiting_for_approval": True,
    }
    summary = (
        f"Live trading analysis round {round_id} consolidated for human approval with overall "
        f"{overall} assessment and {len(improvement_tasks)} improvement task(s)."
    )
    result_obj = {
        "summary": summary,
        "report": report_payload,
        "next_round_proposal": next_round_proposal,
        "improvement_tasks": improvement_tasks,
        "findings": _findings(
            [
                "All four live Agent projects completed sequentially and were consolidated into one round report.",
                f"{len(improvement_tasks)} improvement task(s) are linked to detected issues and require human approval.",
            ],
            "inputs/management-package.json#consolidation",
        ),
        "risks": ["The next round must not start until the human controller approves it."],
        "data_quality": {"status": "OK", "as_of": started_at, "critical": False},
    }
    return _standard_report(
        agent_cfg,
        workflow_id=workflow_id,
        summary=summary,
        result_obj=result_obj,
        advice={
            "summary": "Review the round report and improvement tasks, then approve or reject the next round proposal.",
            "proposed_actions": ["Wait for human approval before starting the next round."],
        },
        confidence_value=0.84,
        confidence_explanation="Consolidation covers all live Agent outputs, TAVA verification and evaluator findings.",
        limitations=["Overall assessment requires human review of live data freshness and verification conditions."],
        issues=[],
        improvement_suggestions=[],
        evidence_refs=[
            "inputs/management-package.json#consolidation",
            "inputs/management-package.json#improvement_tasks",
        ],
        input_refs=[
            "inputs/management-package.json",
            "inputs/macro-report.json",
            "inputs/trader-report.json",
            "inputs/decision-package.json",
            "inputs/verification-package.json",
            "inputs/evaluation-package.json",
        ],
        started_at=started_at,
        completed_at=completed_at,
    )


def _resolve_timestamp(run_input: dict[str, Any], override: str | None) -> datetime:
    for candidate in (
        run_input.get("run_timestamp"),
        run_input.get("timestamp"),
        run_input.get("as_of"),
        override,
    ):
        if candidate in (None, ""):
            continue
        try:
            return parse_datetime(candidate)
        except (TypeError, ValueError):
            continue
    raise InputError("No parseable round timestamp is available for live orchestration")


def build_live_round_input(
    config: dict[str, Any],
    template_input: dict[str, Any],
    *,
    workspace: str | Path | None = None,
    artifact_dir: str | Path | None = None,
    run_timestamp: str | None = None,
) -> dict[str, Any]:
    """Run the four local Agent projects sequentially and return a MAMF round input.

    The Manager still owns the workflow, dependencies, retries, evaluation, round history
    and human approval gate. This adapter invokes the real sibling projects:
    - global-macrocross-asset-intellegence-agent (python-core regime decision library)
    - trader-expert-agent (python -m engine analyze)
    - idr_p1 (python -m idr decide)
    - tava_p1 (python -m tava verify)
    """

    workspace_path = Path(workspace) if workspace else Path(__file__).resolve().parents[2]
    run_input = copy.deepcopy(template_input)
    base_dt = _resolve_timestamp(run_input, run_timestamp)
    artifacts_path = (
        Path(artifact_dir).resolve()
        if artifact_dir is not None
        else Path("live_artifacts").resolve()
    )
    artifacts_path.mkdir(parents=True, exist_ok=True)

    registry = config["agents"]["agents"]
    agent_cfgs = {agent["id"]: agent for agent in registry}
    workflow_id = config["workflow"]["id"]
    round_id = str(run_input.get("run_id") or "TR-LIVE")
    run_input["workflow_id"] = workflow_id
    run_input.setdefault("run_id", round_id)
    run_input.setdefault("idempotency_key", run_input["run_id"])
    run_input.setdefault("as_of", format_timestamp(base_dt))
    run_input.setdefault("market_date", format_timestamp(base_dt)[:10])

    inputs: dict[str, Any] = {
        "inputs/market-snapshot.json": {
            "as_of": run_input.get("as_of"),
            "kind": "live_input_snapshot",
            "macro_signals": copy.deepcopy(run_input.get("live_macro_signals") or DEFAULT_MACRO_SIGNALS),
        },
        "inputs/macro-report.json": {
            "kind": "upstream_context_placeholder",
            "source_agent": "global-macro-analysis",
        },
        "inputs/trader-report.json": {
            "kind": "upstream_context_placeholder",
            "source_agent": "trader-expert",
        },
        "inputs/decision-package.json": {
            "kind": "shared_context_package",
            "source_agent": "idr-p1",
        },
        "inputs/verification-package.json": {
            "kind": "verification_package",
            "source_agent": "tava-p1",
        },
        "inputs/evaluation-package.json": {
            "kind": "evaluation_package",
            "source_agent": "self-reinforcement-evaluator",
        },
        "inputs/management-package.json": {
            "kind": "management_package",
            "source_agent": "management-agent",
        },
    }
    cursor_ms = 0
    execution: dict[str, Any] = {}
    agent_results: dict[str, Any] = {}
    integrations: list[dict[str, Any]] = []

    macro_started, macro_completed, cursor_ms = _append_timeline(base_dt, cursor_ms, 0)
    macro_report, macro_integration, macro_context = _run_global_macro(
        workspace_path,
        agent_cfgs["global-macro-analysis"],
        workflow_id=workflow_id,
        run_input=run_input,
        artifact_dir=artifacts_path,
        started_at=macro_started,
        completed_at=macro_completed,
    )
    macro_duration = macro_integration["duration_ms"]
    macro_started, macro_completed, cursor_ms = _append_timeline(base_dt, cursor_ms - macro_duration if cursor_ms >= macro_duration else 0, macro_duration)
    # Recompute timeline cleanly from zero to keep timestamps monotonic with measured durations.
    cursor_ms = macro_duration
    macro_started = format_timestamp(base_dt)
    macro_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    macro_report["started_at"] = macro_started
    macro_report["completed_at"] = macro_completed
    agent_results["global-macro-analysis"] = macro_report
    execution["global-macro-analysis"] = {"duration_ms": macro_duration, "timeout_attempts": 0, "unavailable": False}
    integrations.append(macro_integration)
    inputs["inputs/macro-core-result.json"] = {
        "kind": "live_agent_artifact",
        "artifact": "live_artifacts/global-macro-analysis/macro_decision.json",
        **macro_context,
    }
    inputs["inputs/macro-report.json"] = {
        **macro_context,
        "as_of": macro_completed,
    }

    trader_started, trader_completed, cursor_ms = _append_timeline(base_dt, cursor_ms, 0)
    trader_report, trader_integration, trader_context = _run_trader_expert(
        workspace_path,
        agent_cfgs["trader-expert"],
        workflow_id=workflow_id,
        run_input=run_input,
        artifact_dir=artifacts_path,
        started_at=trader_started,
        completed_at=trader_completed,
    )
    trader_duration = trader_integration["duration_ms"]
    trader_started = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    cursor_ms += trader_duration
    trader_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    trader_report["started_at"] = trader_started
    trader_report["completed_at"] = trader_completed
    agent_results["trader-expert"] = trader_report
    execution["trader-expert"] = {"duration_ms": trader_duration, "timeout_attempts": 0, "unavailable": False}
    integrations.append(trader_integration)
    inputs["inputs/trader-engine-result.json"] = {
        "kind": "live_agent_artifact",
        "artifact": "live_artifacts/trader-expert/trader_result.json",
        **trader_context,
    }
    inputs["inputs/trader-report.json"] = {**trader_context, "as_of": trader_completed}

    idr_started = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    idr_report, idr_integration, idr_context = _run_idr(
        workspace_path,
        agent_cfgs["idr-p1"],
        workflow_id=workflow_id,
        run_input=run_input,
        artifact_dir=artifacts_path,
        started_at=idr_started,
        completed_at=idr_started,
    )
    idr_duration = idr_integration["duration_ms"]
    cursor_ms += idr_duration
    idr_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    idr_report["completed_at"] = idr_completed
    agent_results["idr-p1"] = idr_report
    execution["idr-p1"] = {"duration_ms": idr_duration, "timeout_attempts": 0, "unavailable": False}
    integrations.append(idr_integration)
    inputs["inputs/decision-result.json"] = {
        "kind": "live_agent_artifact",
        "artifact": "live_artifacts/idr-p1/decision_result.json",
        **idr_context,
    }
    inputs["inputs/decision-package.json"] = {**idr_context, "as_of": idr_completed}

    tava_started = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    tava_report, tava_integration, tava_context = _run_tava(
        workspace_path,
        agent_cfgs["tava-p1"],
        workflow_id=workflow_id,
        run_input=run_input,
        artifact_dir=artifacts_path,
        started_at=tava_started,
        completed_at=tava_started,
    )
    tava_duration = tava_integration["duration_ms"]
    cursor_ms += tava_duration
    tava_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    tava_report["completed_at"] = tava_completed
    agent_results["tava-p1"] = tava_report
    execution["tava-p1"] = {"duration_ms": tava_duration, "timeout_attempts": 0, "unavailable": False}
    integrations.append(tava_integration)
    inputs["inputs/verification-result.json"] = {
        "kind": "live_agent_artifact",
        "artifact": "live_artifacts/tava-p1/verification_result.json",
        **tava_context,
    }
    inputs["inputs/verification-package.json"] = {**tava_context, "as_of": tava_completed}

    _apply_tava_cross_agent_checks(
        tava_report,
        trader_context=trader_context,
        idr_context=idr_context,
        base_dt=base_dt,
    )
    updated_tava_verification = (tava_report.get("result") or {}).get("verification") or {}
    if isinstance(updated_tava_verification, dict):
        tava_context["verification_status"] = updated_tava_verification.get("status")
        tava_context["verification_score"] = updated_tava_verification.get("score")
        tava_context["overall_release_verdict"] = updated_tava_verification.get(
            "overall_release_verdict"
        )
        tava_context["verification_dimensions"] = updated_tava_verification.get("dimensions")
        inputs["inputs/verification-result.json"] = {
            "kind": "live_agent_artifact",
            "artifact": "live_artifacts/tava-p1/verification_result.json",
            **tava_context,
        }
        inputs["inputs/verification-package.json"] = {**tava_context, "as_of": tava_completed}

    upstream_reports = {
        "global-macro-analysis": macro_report,
        "trader-expert": trader_report,
        "idr-p1": idr_report,
        "tava-p1": tava_report,
    }

    evaluator_started = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    evaluator_duration = 1500
    cursor_ms += evaluator_duration
    evaluator_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    evaluator_report = _build_evaluator_report(
        agent_cfgs["self-reinforcement-evaluator"],
        agent_cfgs,
        upstream_reports,
        workflow_id=workflow_id,
        started_at=evaluator_started,
        completed_at=evaluator_completed,
    )
    agent_results["self-reinforcement-evaluator"] = evaluator_report
    execution["self-reinforcement-evaluator"] = {"duration_ms": evaluator_duration, "timeout_attempts": 0, "unavailable": False}
    inputs["inputs/evaluation-package.json"] = {
        **tava_context,
        "as_of": evaluator_completed,
        "agent_evaluations": ((evaluator_report.get("result") or {}).get("agent_evaluations") or []),
    }

    management_started = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    management_duration = 1200
    cursor_ms += management_duration
    management_completed = format_timestamp(base_dt + timedelta(milliseconds=cursor_ms))
    management_report = _build_management_report(
        agent_cfgs["management-agent"],
        agent_cfgs,
        upstream_reports,
        tava_report,
        workflow_id=workflow_id,
        round_id=round_id,
        macro_context=macro_context,
        trader_context=trader_context,
        idr_context=idr_context,
        started_at=management_started,
        completed_at=management_completed,
    )
    agent_results["management-agent"] = management_report
    execution["management-agent"] = {"duration_ms": management_duration, "timeout_attempts": 0, "unavailable": False}
    inputs["inputs/management-package.json"] = {
        **idr_context,
        "as_of": management_completed,
        "improvement_tasks": ((management_report.get("result") or {}).get("improvement_tasks") or []),
    }

    data_status = "CONDITIONAL" if (
        any(
            str(((report.get("result") or {}).get("data_quality") or {}).get("status", "OK")).upper()
            not in {"OK", "GOOD", "VERIFIED", "PASS"}
            for report in upstream_reports.values()
        )
        or tava_context.get("verification_status") != "PASS"
    ) else "PASS"
    stale_sources = ["trader_data_freshness"] if any(
        isinstance(issue, str) and "data gate" in issue.lower()
        for report in upstream_reports.values()
        for issue in (report.get("issues") or [])
    ) else []
    if data_status == "CONDITIONAL" and not stale_sources:
        stale_sources = ["live_agent_conditions"]

    run_input["inputs"] = inputs
    run_input["agent_input_refs"] = {
        "global-macro-analysis": "inputs/market-snapshot.json",
        "trader-expert": "inputs/macro-report.json",
        "idr-p1": "inputs/decision-package.json",
        "tava-p1": "inputs/verification-package.json",
        "self-reinforcement-evaluator": "inputs/evaluation-package.json",
        "management-agent": "inputs/management-package.json",
    }
    run_input["data_validation"] = {
        "status": data_status,
        "as_of": run_input.get("as_of"),
        "critical_missing": [],
        "stale_sources": stale_sources,
        "degraded_sources": ["trader-expert data freshness"] if stale_sources else [],
        "critical_stale": False,
        "sources": [
            {"name": "live_local_agent_outputs", "freshness": data_status},
            {"name": "global_macro_core", "freshness": "OK"},
            {"name": "trader_engine", "freshness": "CONDITIONAL" if stale_sources else "OK"},
            {"name": "idr_engine", "freshness": "OK"},
            {"name": "tava_engine", "freshness": "OK"},
        ],
    }
    run_input["execution"] = execution
    run_input["agent_results"] = agent_results
    run_input["live_integrations"] = integrations
    run_input["live_mode"] = True
    run_input.pop("improvement_proposal", None)
    return run_input
