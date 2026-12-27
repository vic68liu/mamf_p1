from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(_fmt(item) for item in value) if value else "none"
    return str(value)


def _safe_cell(value: Any) -> str:
    return _fmt(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(result: dict[str, Any]) -> str:
    metadata = result.get("metadata") or {}
    risk_gate = result.get("risk_gate") or {}
    verification = result.get("verification") or {}
    decision = result.get("decision")
    research_report = result.get("research_report")
    data_validation = result.get("data_validation") or {}
    tasks = result.get("tasks") or []
    findings = result.get("findings") or []
    conditions = result.get("conditions") or []
    metrics = result.get("metrics") or {}
    improvement = result.get("improvement")
    improvement_center = result.get("improvement_center") or {}
    human_approval = result.get("human_approval") or {}
    governance = result.get("governance") or {}
    round_info = result.get("round_info") or {}
    round_history = result.get("round_history") or {}
    round_issues = result.get("issues") or []
    round_improvement_tasks = result.get("improvement_tasks") or []
    next_round_proposal = result.get("next_round_proposal")

    lines: list[str] = [
        "# Trading Multi-Agent Management Framework (MAMF) — Run Report",
        "",
        "## Executive Summary",
        "",
        f"- **Run ID:** {result.get('run_id')}",
        f"- **Workflow:** {result.get('workflow_id')}",
        f"- **Run timestamp:** {result.get('run_timestamp')}",
        f"- **Framework:** {result.get('framework', {}).get('name')} v{result.get('framework', {}).get('version')} (phase {result.get('framework', {}).get('phase')})",
        f"- **Round:** #{_fmt(round_info.get('round_number'))} · {result.get('run_id')} (workflow v{_fmt(round_info.get('workflow_version'))})",
        f"- **Run status:** {result.get('status')}",
        f"- **Publication allowed:** {_fmt(result.get('publication_allowed'))}",
        f"- **Review allowed (internal):** {_fmt(result.get('review_allowed'))}",
        f"- **Release status:** {_fmt(result.get('release_status'))}",
        f"- **Publication block reasons:** {_fmt(result.get('publication_block_reasons'))}",
        f"- **Cross-Agent conflicts:** {len(result.get('conflicts') or [])}",
        f"- **Waiting for human approval:** {_fmt(result.get('waiting_for_approval'))}",
        f"- **Human approval required:** {_fmt(result.get('human_approval_required'))}",
        f"- **Human approval recorded:** {_fmt(human_approval.get('approved'))} (approver: {_fmt(human_approval.get('approver'))})",
        f"- **Execution mode:** {result.get('execution_mode')}",
        f"- **Broker execution enabled:** {_fmt(governance.get('broker_execution_enabled'))}",
        f"- **Release:** {_fmt(metadata.get('release_id'))} v{_fmt(metadata.get('release_version'))} (manifest_valid={_fmt(metadata.get('release_manifest_valid'))})",
        f"- **Git commit:** {_fmt(metadata.get('git_commit_sha'))} (branch={_fmt(metadata.get('git_branch'))}, dirty={_fmt(metadata.get('git_dirty'))})",
        f"- **Risk gate:** {risk_gate.get('status', 'N/A')} (veto={_fmt(risk_gate.get('veto'))}, hard_breach={_fmt(risk_gate.get('hard_breach'))})",
        f"- **TAVA verification:** {verification.get('status', 'N/A')} (score={_fmt(verification.get('score'))}, verified={_fmt(verification.get('verified'))})",
        f"- **Conditions:** {_fmt(conditions)}",
        f"- **Findings:** {len(findings)}",
        "",
        "> This framework is decision support and governance only. It is recommendation-only: no trades are executed. Every release requires named human approval.",
        "",
        "## Data Validation",
        "",
        f"- **Status:** {data_validation.get('status', 'N/A')}",
        f"- **Reported status:** {data_validation.get('reported_status', 'N/A')}",
        f"- **As of:** {_fmt(data_validation.get('as_of'))}",
        f"- **Critical missing:** {_fmt(data_validation.get('critical_missing'))}",
        f"- **Stale sources:** {_fmt(data_validation.get('stale_sources'))}",
        f"- **Degraded sources:** {_fmt(data_validation.get('degraded_sources'))}",
        f"- **Critical stale:** {_fmt(data_validation.get('critical_stale'))}",
        "",
    ]
    sources = data_validation.get("sources") or []
    if sources:
        lines.extend(["### Validation Sources", ""])
        for source in sources:
            if isinstance(source, dict):
                lines.append(
                    f"- **{source.get('name', 'source')}:** "
                    + ", ".join(f"{key}={_fmt(value)}" for key, value in source.items() if key != "name")
                )
            else:
                lines.append(f"- {_fmt(source)}")
        lines.append("")

    lines.extend(
        [
            "## Workflow Tasks and Execution History",
            "",
            f"- **Registry hash:** `{metadata.get('registry_hash')}`",
            f"- **Agents:** {metadata.get('agent_count')} registered, {metadata.get('enabled_agent_count')} enabled",
            f"- **Event log reference:** `{metadata.get('event_log_ref')}` (local JSONL hash-chained store)",
            "",
            "| Task | Agent | Role | Status | Verdict | Score | Attempts | Duration (ms) | Tokens | Error |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for task in tasks:
        lines.append(
            "| {task_id} | {agent_id} | {role} | {status} | {verdict} | {score} | {attempts} | {duration} | {tokens} | {error} |".format(
                task_id=_safe_cell(task.get("task_id")),
                agent_id=_safe_cell(task.get("agent_id")),
                role=_safe_cell(task.get("role")),
                status=_safe_cell(task.get("status")),
                verdict=_safe_cell(task.get("evaluation_verdict")),
                score=_safe_cell(task.get("score")),
                attempts=_safe_cell(task.get("attempts")),
                duration=_safe_cell(task.get("duration_ms")),
                tokens=_safe_cell(task.get("token_usage")),
                error=_safe_cell(task.get("error")),
            )
        )
    lines.append("")

    lines.extend(
        [
            "## Risk Gate",
            "",
            f"- **Status:** {risk_gate.get('status', 'N/A')}",
            f"- **Veto:** {_fmt(risk_gate.get('veto'))}",
            f"- **Hard breach:** {_fmt(risk_gate.get('hard_breach'))}",
            f"- **Agent:** {risk_gate.get('agent_id', 'N/A')}",
            f"- **Summary:** {_fmt(risk_gate.get('summary'))}",
            f"- **Evidence refs:** {_fmt(risk_gate.get('evidence_refs'))}",
            "",
            "## Independent Verification (TAVA)",
            "",
            f"- **Status:** {verification.get('status', 'N/A')}",
            f"- **Score:** {_fmt(verification.get('score'))}",
            f"- **Verified:** {_fmt(verification.get('verified'))}",
            f"- **Human review required:** {_fmt(verification.get('human_review_required'))}",
            f"- **Report ref:** {_fmt(verification.get('report_ref'))}",
            "",
            "## Decision Audit",
            "",
        ]
    )
    if isinstance(decision, dict):
        lines.extend(
            [
                f"- **Action:** {decision.get('action')}",
                f"- **Accepted:** {_fmt(decision.get('accepted'))}",
                f"- **Summary:** {_fmt(decision.get('summary'))}",
                f"- **Confidence:** {_fmt(decision.get('confidence'))}",
                f"- **Evidence refs:** {_fmt(decision.get('evidence_refs'))}",
            ]
        )
        if not decision.get("accepted", True):
            lines.append(f"- **Rejection reasons:** {_fmt(decision.get('rejection_reasons'))}")
        lines.append("")
        disagreements = decision.get("disagreements") or []
        if disagreements:
            lines.append("### Disagreements and Reconciliation")
            lines.append("")
            for index, item in enumerate(disagreements, start=1):
                if isinstance(item, dict):
                    agents = item.get("agents") or []
                    explanation = item.get("explanation") or item.get("reason") or "N/A"
                    lines.append(f"{index}. **Agents:** {_fmt(agents)} — **Explanation:** {explanation}")
                else:
                    lines.append(f"{index}. {_fmt(item)}")
            lines.append("")
        else:
            lines.extend(["No decision disagreements were reported.", ""])
    else:
        lines.extend(["No final investment decision is available.", ""])

    if isinstance(research_report, dict):
        report = research_report.get("report") or {}
        lines.extend(
            [
                "### Research Report",
                "",
                f"- **Title:** {_fmt(report.get('title'))}",
                f"- **Summary:** {_fmt(research_report.get('summary'))}",
                f"- **Accepted:** {_fmt(research_report.get('accepted'))}",
                "",
            ]
        )
        sections = report.get("sections") if isinstance(report, dict) else None
        if isinstance(sections, list):
            for section in sections:
                if isinstance(section, dict):
                    lines.append(
                        f"- **{section.get('heading', 'Section')}:** {section.get('content', '')}"
                    )
                else:
                    lines.append(f"- {section}")
            lines.append("")
    else:
        lines.extend(["No research report is available.", ""])

    lines.extend(
        [
            "### Human Approval",
            "",
            f"- **Required:** {_fmt(human_approval.get('required', result.get('human_approval_required')))}",
            f"- **Approved:** {_fmt(human_approval.get('approved'))}",
            f"- **Approver:** {_fmt(human_approval.get('approver'))}",
            f"- **Timestamp:** {_fmt(human_approval.get('timestamp'))}",
            f"- **Note:** {_fmt(human_approval.get('note'))}",
            "",
            "### Production Changes",
            "",
            f"- **Execution mode:** {_fmt(governance.get('execution_mode', result.get('execution_mode')))}",
            f"- **Broker execution enabled:** {_fmt(governance.get('broker_execution_enabled', False))}",
            f"- **Current improvement production change:** {_fmt(improvement.get('production_change_applied') if isinstance(improvement, dict) else None)}",
            f"- **Immutable rules:** {_fmt(governance.get('immutable_rules'))}",
            "",
        ]
    )

    lines.extend(
        [
            "## Evaluation Scorecards",
            "",
            "| Agent | Execution acceptance | Domain quality | Governance verdict | Verdict | Score | Evidence | Completeness | Consistency | Calibration | Reproducibility | Efficiency |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    scorecards = result.get("quality_scorecards") or {}
    for task in tasks:
        evaluation = task.get("evaluation")
        if not isinstance(evaluation, dict):
            continue
        dimensions = evaluation.get("dimensions") or {}
        scorecard = scorecards.get(task.get("agent_id")) or {}
        lines.append(
            "| {agent} | {acceptance} | {domain} | {governance} | {verdict} | {score} | {ev} | {comp} | {cons} | {cal} | {rep} | {eff} |".format(
                agent=_safe_cell(task.get("agent_id")),
                acceptance=_safe_cell(task.get("execution_acceptance_score", evaluation.get("score"))),
                domain=_safe_cell(scorecard.get("domain_quality_score", task.get("domain_quality_score"))),
                governance=_safe_cell(scorecard.get("governance_verdict", task.get("governance_verdict"))),
                verdict=_safe_cell(evaluation.get("verdict")),
                score=_safe_cell(evaluation.get("score")),
                ev=_safe_cell(dimensions.get("evidence_traceability")),
                comp=_safe_cell(dimensions.get("completeness")),
                cons=_safe_cell(dimensions.get("reasoning_consistency")),
                cal=_safe_cell(dimensions.get("uncertainty_calibration")),
                rep=_safe_cell(dimensions.get("reproducibility")),
                eff=_safe_cell(dimensions.get("efficiency")),
            )
        )
    lines.append("")

    lines.extend(["## Findings", ""])
    if findings:
        for finding in findings:
            lines.extend(
                [
                    f"### {finding.get('finding_id')} — [{finding.get('severity')}] {finding.get('code')}",
                    "",
                    f"- **Source:** {finding.get('source', 'N/A')}",
                    f"- **Agent / task:** {_fmt(finding.get('agent_id'))} / {_fmt(finding.get('task_id'))}",
                    f"- **Category:** {finding.get('category')}",
                    f"- **Description:** {finding.get('description')}",
                    f"- **Evidence:** {finding.get('evidence')}",
                    f"- **Impact:** {finding.get('impact')}",
                    f"- **Recommendation:** {finding.get('recommendation')}",
                    f"- **Human approval required:** {_fmt(finding.get('human_approval_required'))}",
                    "",
                ]
            )
    else:
        lines.extend(["No findings were reported.", ""])

    lines.extend(["## Conditions", ""])
    if conditions:
        for condition in conditions:
            lines.append(f"- {condition}")
        lines.append("")
    else:
        lines.extend(["No conditional states.", ""])

    lines.extend(["## Recommendations", ""])
    for recommendation in result.get("recommendations") or []:
        lines.append(f"- {recommendation}")
    lines.append("")

    lines.extend(["## Metrics", ""])
    lines.append(
        f"- **Success rate:** {_fmt(metrics.get('success_rate'))}"
    )
    lines.append(
        f"- **Acceptance rate:** {_fmt(metrics.get('acceptance_rate'))}"
    )
    lines.append(
        f"- **p95 execution time (ms):** {_fmt(metrics.get('p95_execution_time_ms'))}"
    )
    lines.append(f"- **Timeout rate:** {_fmt(metrics.get('timeout_rate'))}")
    lines.append(
        f"- **Schema failure rate:** {_fmt(metrics.get('schema_failure_rate'))}"
    )
    lines.append(
        f"- **Evidence coverage:** {_fmt(metrics.get('evidence_coverage'))}"
    )
    lines.append(f"- **Token usage total:** {_fmt(metrics.get('token_usage'))}")
    lines.append(f"- **Regression rate:** {_fmt(metrics.get('regression_rate'))}")
    lines.append("")

    agent_metrics = metrics.get("agents") or {}
    if agent_metrics:
        lines.extend(
            [
                "| Agent | Tasks | Executed | Accepted | Success | Acceptance | p95 ms | Timeout | Schema fail | Evidence | Tokens |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for agent_id, values in agent_metrics.items():
            lines.append(
                "| {agent} | {tasks} | {executed} | {accepted} | {success} | {acceptance} | {p95} | {timeout} | {schema} | {evidence} | {tokens} |".format(
                    agent=_safe_cell(agent_id),
                    tasks=_safe_cell(values.get("tasks")),
                    executed=_safe_cell(values.get("executed")),
                    accepted=_safe_cell(values.get("accepted")),
                    success=_safe_cell(values.get("success_rate")),
                    acceptance=_safe_cell(values.get("acceptance_rate")),
                    p95=_safe_cell(values.get("p95_execution_time_ms")),
                    timeout=_safe_cell(values.get("timeout_rate")),
                    schema=_safe_cell(values.get("schema_failure_rate")),
                    evidence=_safe_cell(values.get("evidence_coverage")),
                    tokens=_safe_cell(values.get("token_usage")),
                )
            )
        lines.append("")

    lines.extend(["## Improvement Center", ""])
    if isinstance(improvement, dict):
        lines.extend(
            [
                f"- **Proposal:** {_fmt(improvement.get('proposal_id'))}",
                f"- **Agent:** {_fmt(improvement.get('agent_id'))} ({_fmt(improvement.get('from_version'))} → {_fmt(improvement.get('to_version'))})",
                f"- **Status:** {_fmt(improvement.get('status'))}",
                f"- **Deployed:** {_fmt(improvement.get('deployed'))}",
                f"- **Production change applied:** {_fmt(improvement.get('production_change_applied'))}",
                f"- **Benchmark passed:** {_fmt(improvement.get('benchmark_passed'))}",
                f"- **Shadow passed:** {_fmt(improvement.get('shadow_passed'))}",
                f"- **Human approved:** {_fmt(improvement.get('human_approved'))}",
                f"- **Approved by:** {_fmt(improvement.get('approved_by'))}",
                f"- **Reasons:** {_fmt(improvement.get('reasons'))}",
                f"- **Violations:** {_fmt(improvement.get('violations'))}",
                f"- **Lifecycle:** {_fmt(improvement.get('lifecycle'))}",
                f"- **Rollback to:** {_fmt(improvement.get('rollback_to'))}",
                "",
            ]
        )
    else:
        lines.extend(["No improvement proposal was evaluated in this run.", ""])

    pipeline = improvement_center.get("pipeline") or {}
    records = improvement_center.get("records") or []
    lines.extend(
        [
            "### Improvement Pipeline",
            "",
            f"- **Open improvement items:** {_fmt(improvement_center.get('open_count', 0))}",
            f"- **Identified:** {_fmt(pipeline.get('identified', 0))}",
            f"- **Under testing:** {_fmt(pipeline.get('under_testing', 0))}",
            f"- **Awaiting approval:** {_fmt(pipeline.get('awaiting_approval', 0))}",
            f"- **Released:** {_fmt(pipeline.get('released', 0))}",
            f"- **Rejected / blocked:** {_fmt(pipeline.get('rejected_or_blocked', 0))}",
            "",
        ]
    )
    if records:
        lines.extend(
            [
                "### Improvement Records",
                "",
                "| Proposal | Agent | Priority | Category | Status | Deployed | Human approved | Rollback |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for record in records:
            lines.append(
                "| {proposal} | {agent} | {priority} | {category} | {status} | {deployed} | {approved} | {rollback} |".format(
                    proposal=_safe_cell(record.get("proposal_id")),
                    agent=_safe_cell(record.get("agent_id")),
                    priority=_safe_cell(record.get("priority")),
                    category=_safe_cell(record.get("category") or record.get("target")),
                    status=_safe_cell(record.get("status")),
                    deployed=_safe_cell(record.get("deployed")),
                    approved=_safe_cell(record.get("approved_by")),
                    rollback=_safe_cell(record.get("rollback_to")),
                )
            )
        lines.append("")

    lines.extend(
        [
            "## Round History and Next Round",
            "",
            f"- **Round number:** {_fmt(round_info.get('round_number'))}",
            f"- **Recorded rounds:** {_fmt(round_history.get('total_rounds', 0))}",
            f"- **Previous round:** {_fmt(round_history.get('previous_round_id'))}",
            f"- **Detected issues:** {len(round_issues)}",
            f"- **Round improvement tasks:** {len(round_improvement_tasks)}",
            f"- **Next round proposed:** {_fmt(isinstance(next_round_proposal, dict))}",
            f"- **Next round approval required:** {_fmt(result.get('next_round_approval_required'))}",
            "",
        ]
    )
    if round_issues:
        lines.extend(
            [
                "### Detected Issues",
                "",
                "| Issue | Agent | Severity | Priority | Description | Status |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for issue in round_issues:
            lines.append(
                "| {issue} | {agent} | {severity} | {priority} | {description} | {status} |".format(
                    issue=_safe_cell(issue.get("issue_id")),
                    agent=_safe_cell(issue.get("agent_id")),
                    severity=_safe_cell(issue.get("severity")),
                    priority=_safe_cell(issue.get("priority")),
                    description=_safe_cell(issue.get("description")),
                    status=_safe_cell(issue.get("status")),
                )
            )
        lines.append("")
    if round_improvement_tasks:
        lines.extend(
            [
                "### Round Improvement Tasks",
                "",
                "| Task | Linked issue | Agent | Priority | Problem | Proposed change | Approval |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for task in round_improvement_tasks:
            lines.append(
                "| {task} | {issue} | {agent} | {priority} | {problem} | {change} | {approval} |".format(
                    task=_safe_cell(task.get("task_id")),
                    issue=_safe_cell(task.get("issue_id")),
                    agent=_safe_cell(task.get("agent_id")),
                    priority=_safe_cell(task.get("priority")),
                    problem=_safe_cell(task.get("problem")),
                    change=_safe_cell(task.get("proposed_change")),
                    approval=_safe_cell(task.get("approval_status")),
                )
            )
        lines.append("")
    if isinstance(next_round_proposal, dict):
        lines.extend(
            [
                "### Next Round Proposal",
                "",
                f"- **Status:** {_fmt(next_round_proposal.get('status'))}",
                f"- **Requires human approval:** {_fmt(next_round_proposal.get('requires_human_approval', True))}",
            ]
        )
        for action in next_round_proposal.get("proposed_actions") or []:
            lines.append(f"- {_fmt(action)}")
        lines.append("")

    lines.extend(
        [
            "## Approval Requirements",
            "",
            "- Named human approval is required before any release or action.",
            "- The framework is recommendation-only and never executes trades.",
            "- Risk hard veto and TAVA release gates cannot be overridden by Agent scores.",
            "- The next analysis round is not triggered until the human controller approves it.",
            "",
        ]
    )
    return "\n".join(lines)


def write_reports(
    result: dict[str, Any],
    output_dir: str | Path,
    *,
    events_path: str | Path | None = None,
) -> dict[str, Any]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "mamf_result.json"
    markdown_path = directory / "mamf_report.md"
    json_path.write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(render_markdown(result), encoding="utf-8")

    artifact_paths: list[Path] = []
    for task in result.get("tasks") or []:
        output_ref = task.get("output_ref")
        agent_result = task.get("agent_result")
        if not output_ref or agent_result is None:
            continue
        artifact_path = directory / str(output_ref)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(
            json.dumps(
                {
                    "task": {
                        "task_id": task.get("task_id"),
                        "agent_id": task.get("agent_id"),
                        "agent_version": task.get("agent_version"),
                        "status": task.get("status"),
                        "evaluation_verdict": task.get("evaluation_verdict"),
                    },
                    "agent_result": agent_result,
                    "evaluation": task.get("evaluation"),
                },
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        artifact_paths.append(artifact_path)

    return {
        "json": json_path,
        "markdown": markdown_path,
        "artifacts": artifact_paths,
    }
