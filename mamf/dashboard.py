from __future__ import annotations

import html
from pathlib import Path
from typing import Any

STATUS_LABELS = {
    "PENDING": "Pending",
    "ASSIGNED": "Assigned",
    "RUNNING": "Running",
    "REVIEWING": "Reviewing",
    "ACCEPTED": "Completed",
    "COMPLETED": "Completed",
    "REJECTED": "Rejected",
    "FAILED": "Failed",
    "TIMED_OUT": "Timed out",
    "BLOCKED": "Blocked",
    "READY_FOR_REVIEW": "System healthy",
    "CONDITIONAL": "Attention required",
    "VETOED": "Risk veto",
    "INCOMPLETE": "Incomplete",
    "APPROVED": "Approved",
    "PASS": "Passed",
    "FAIL": "Failed",
    "PENDING_APPROVAL": "Awaiting approval",
    "DEPLOYED": "Released",
    "PROPOSED": "Proposed",
}

CSS = """
:root {
  --bg: #0b1220; --panel: #111a2b; --panel-2: #17233a; --text: #e6edf7; --muted: #8ea0bd;
  --border: #24334f; --good: #2fb67a; --warn: #e0a72e; --bad: #e05a5a; --accent: #5da9ff;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font-family: Segoe UI, Arial, sans-serif; }
header { padding: 18px 28px; border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; gap: 16px; align-items: center; justify-content: space-between; }
h1 { margin: 0; font-size: 20px; }
h2 { margin: 0 0 12px; font-size: 17px; }
h3 { margin: 0 0 10px; font-size: 15px; }
.muted { color: var(--muted); font-size: 12px; }
.eyebrow { color: var(--accent); font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; }
nav { display: flex; gap: 8px; flex-wrap: wrap; padding: 12px 28px; background: var(--panel); border-bottom: 1px solid var(--border); }
nav button { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 12px; cursor: pointer; }
nav button.active { border-color: var(--accent); color: var(--accent); }
main { padding: 22px 28px 48px; max-width: 1560px; margin: 0 auto; }
.tab { display: none; }
.tab.active { display: block; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 18px; }
.kpi { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.kpi-label { color: var(--muted); font-size: 12px; margin-bottom: 8px; }
.kpi-value { font-size: 20px; font-weight: 600; }
.kpi.good .kpi-value { color: var(--good); }
.kpi.warn .kpi-value { color: var(--warn); }
.kpi.bad .kpi-value { color: var(--bad); }
.panel { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 16px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; vertical-align: top; padding: 8px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; border: 1px solid var(--border); }
.badge.good { color: var(--good); border-color: var(--good); }
.badge.warn { color: var(--warn); border-color: var(--warn); }
.badge.bad { color: var(--bad); border-color: var(--bad); }
.badge.neutral { color: var(--accent); border-color: var(--accent); }
.priority { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; border: 1px solid var(--border); }
.priority.high, .priority.p1 { color: var(--bad); border-color: var(--bad); }
.priority.medium, .priority.p2 { color: var(--warn); border-color: var(--warn); }
.priority.low, .priority.p3 { color: var(--muted); }
.agents { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 12px; }
.agent-card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.agent-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; }
.agent-grid { display: grid; grid-template-columns: 130px 1fr; gap: 4px 8px; font-size: 12px; margin-top: 10px; }
.agent-grid span:nth-child(odd) { color: var(--muted); }
.activity-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); }
.activity-row:last-child { border-bottom: 0; }
.columns { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
.condition { display: inline-block; background: var(--panel-2); border: 1px solid var(--warn); color: var(--warn); border-radius: 999px; padding: 3px 9px; font-size: 12px; margin: 0 6px 6px 0; }
.alert { border-left: 3px solid var(--warn); padding: 8px 12px; margin-bottom: 8px; background: var(--panel-2); border-radius: 4px; }
.alert.critical { border-left-color: var(--bad); }
.toolbar { display: flex; gap: 10px; flex-wrap: wrap; align-items: end; margin-bottom: 12px; }
.toolbar label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
select, input[type=search] { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 7px 9px; }
.agent-detail { display: none; }
.agent-detail.active { display: block; }
.agent-select-row { display: flex; gap: 10px; align-items: center; margin-bottom: 14px; flex-wrap: wrap; }
.detail-list { margin: 0; padding-left: 18px; }
.detail-list li { margin-bottom: 4px; }
.card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 12px; }
.card-head { display: flex; justify-content: space-between; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
.record-grid { display: grid; grid-template-columns: 180px 1fr; gap: 4px 10px; font-size: 12px; }
.record-grid span:nth-child(odd) { color: var(--muted); }
.pipeline { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px; }
.kv { display: grid; grid-template-columns: 210px 1fr; gap: 5px 10px; font-size: 13px; }
.kv span:nth-child(odd) { color: var(--muted); }
.footer { color: var(--muted); padding: 0 28px 28px; max-width: 1560px; margin: 0 auto; font-size: 12px; }
code { color: var(--accent); }
.hidden { display: none; }
"""

SCRIPT = """
const buttons = document.querySelectorAll('nav button');
const tabs = document.querySelectorAll('.tab');
buttons.forEach(button => button.addEventListener('click', () => {
  buttons.forEach(item => item.classList.remove('active'));
  tabs.forEach(tab => tab.classList.remove('active'));
  button.classList.add('active');
  const target = document.getElementById(button.dataset.tab);
  if (target) target.classList.add('active');
}));

const agentSelect = document.getElementById('agent-select');
if (agentSelect) {
  const showAgent = (value) => {
    document.querySelectorAll('.agent-detail').forEach(panel => {
      panel.classList.toggle('active', panel.dataset.agentDetail === value);
    });
  };
  agentSelect.addEventListener('change', () => showAgent(agentSelect.value));
  showAgent(agentSelect.value);
}

const filterIds = ['filter-agent', 'filter-status', 'filter-priority', 'filter-search'];
const applyFilters = () => {
  const agent = (document.getElementById('filter-agent') || {}).value || '';
  const status = (document.getElementById('filter-status') || {}).value || '';
  const priority = (document.getElementById('filter-priority') || {}).value || '';
  const search = ((document.getElementById('filter-search') || {}).value || '').toLowerCase();
  document.querySelectorAll('#task-table tbody tr').forEach(row => {
    const matchesAgent = !agent || row.dataset.agent === agent;
    const matchesStatus = !status || row.dataset.status === status;
    const matchesPriority = !priority || row.dataset.priority === priority;
    const matchesSearch = !search || (row.dataset.search || '').includes(search);
    row.classList.toggle('hidden', !(matchesAgent && matchesStatus && matchesPriority && matchesSearch));
  });
};
filterIds.forEach(id => {
  const element = document.getElementById(id);
  if (element) element.addEventListener('input', applyFilters);
  if (element) element.addEventListener('change', applyFilters);
});
"""


def _e(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        if not value:
            return "none"
        return ", ".join(_e(item) for item in value)
    return html.escape(str(value))


def _rate(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    return f"{float(value) * 100:.1f}%"


def _score(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    return f"{float(value):.1f}"


def _label(status: Any) -> str:
    text = str(status or "UNKNOWN")
    return STATUS_LABELS.get(text, text.replace("_", " ").title())


def _badge(status: Any) -> str:
    text = str(status or "UNKNOWN")
    lowered = text.lower()
    tone = "neutral"
    if any(token in lowered for token in ("ready", "accepted", "pass", "approved", "deployed", "completed")):
        tone = "good"
    elif any(token in lowered for token in ("conditional", "pending", "review", "retry", "stale", "awaiting")):
        tone = "warn"
    elif any(token in lowered for token in ("blocked", "veto", "fail", "rejected", "invalid", "timeout", "unavailable", "error", "incomplete")):
        tone = "bad"
    return f'<span class="badge {tone}">{_e(_label(text))}</span>'


def _kpi(label: str, value: Any, tone: str = "neutral") -> str:
    return (
        f'<div class="kpi {tone}"><div class="kpi-label">{_e(label)}</div>'
        f'<div class="kpi-value">{_e(value)}</div></div>'
    )


def _status_tone(status: Any) -> str:
    text = str(status or "").lower()
    if any(token in text for token in ("ready", "accepted", "pass", "approved", "deployed", "completed")):
        return "good"
    if any(token in text for token in ("conditional", "pending", "review", "awaiting", "proposed")):
        return "warn"
    if any(token in text for token in ("blocked", "veto", "fail", "rejected", "invalid", "timeout", "unavailable", "incomplete")):
        return "bad"
    return "neutral"


def _details_list(items: list[str], empty: str = "None recorded.") -> str:
    if not items:
        return f'<p class="muted">{_e(empty)}</p>'
    return '<ul class="detail-list">' + "".join(f"<li>{_e(item)}</li>" for item in items) + "</ul>"


def _kv_rows(rows: list[tuple[str, Any]]) -> str:
    return "".join(f"<span>{_e(key)}</span><span>{_e(value)}</span>" for key, value in rows)


def render_dashboard(result: dict[str, Any]) -> str:
    metadata = result.get("metadata") or {}
    tasks = result.get("tasks") or []
    findings = result.get("findings") or []
    conditions = result.get("conditions") or []
    metrics = result.get("metrics") or {}
    risk_gate = result.get("risk_gate") or {}
    verification = result.get("verification") or {}
    decision = result.get("decision")
    research_report = result.get("research_report")
    data_validation = result.get("data_validation") or {}
    improvement = result.get("improvement")
    improvement_center = result.get("improvement_center") or {}
    human_approval = result.get("human_approval") or {}
    governance = result.get("governance") or {}
    round_info = result.get("round_info") or {}
    round_history = result.get("round_history") or {}
    round_issues = result.get("issues") or []
    round_improvement_tasks = result.get("improvement_tasks") or []
    next_round_proposal = result.get("next_round_proposal")
    target_data = result.get("target_instruments") or {}
    target_results = list(target_data.get("results") or [])
    conflicts = result.get("conflicts") or []
    quality_scorecards = result.get("quality_scorecards") or {}
    publication_block_reasons = result.get("publication_block_reasons") or []
    review_allowed = result.get("review_allowed")
    release_status = result.get("release_status")
    run_status = result.get("status")
    run_id = result.get("run_id")
    run_timestamp = result.get("run_timestamp")

    tasks_by_agent = {task.get("agent_id"): task for task in tasks}
    accepted_tasks = [task for task in tasks if task.get("accepted")]
    completed_tasks = [task for task in tasks if task.get("status") == "ACCEPTED"]
    pending_tasks = [
        task
        for task in tasks
        if task.get("status") in {"PENDING", "ASSIGNED", "RUNNING", "REVIEWING"}
    ]
    attention_tasks = [
        task
        for task in tasks
        if task.get("status") in {"BLOCKED", "FAILED", "REJECTED", "TIMED_OUT"}
    ]
    issues_to_review = [
        finding
        for finding in findings
        if str(finding.get("severity", "")).upper() in {"CRITICAL", "MAJOR"}
    ]
    improvement_records = list(improvement_center.get("records") or [])
    if not improvement_records and isinstance(improvement, dict):
        improvement_records = [improvement]
    improvement_open = list(improvement_center.get("open_items") or [])
    if not improvement_center:
        open_statuses = {
            "PROPOSED",
            "DETECTED",
            "DIAGNOSED",
            "BENCHMARKED",
            "SHADOWED",
            "PENDING_APPROVAL",
            "AWAITING_HUMAN_APPROVAL",
        }
        improvement_open = [
            record for record in improvement_records if record.get("status") in open_statuses
        ]
    pipeline = improvement_center.get("pipeline") or {
        "identified": sum(
            1
            for record in improvement_records
            if record.get("status") in {"PROPOSED", "DETECTED", "DIAGNOSED"}
        ),
        "under_testing": sum(
            1
            for record in improvement_records
            if record.get("status") in {"BENCHMARKED", "SHADOWED", "TESTING"}
        ),
        "awaiting_approval": sum(
            1 for record in improvement_records if record.get("status") == "PENDING_APPROVAL"
        ),
        "released": sum(
            1 for record in improvement_records if record.get("status") == "DEPLOYED"
        ),
        "rejected_or_blocked": sum(
            1
            for record in improvement_records
            if record.get("status") in {"REJECTED", "BLOCKED"}
        ),
    }

    # ---------------------------------------------------------------- Overview
    overview_kpis = "".join(
        [
            _kpi("Active Agents", f"{len(accepted_tasks)}/{len(tasks)}", "good" if len(accepted_tasks) == len(tasks) and tasks else "warn"),
            _kpi("Tasks Completed", len(completed_tasks), "good" if completed_tasks else "neutral"),
            _kpi("Tasks Pending", len(pending_tasks), "warn" if pending_tasks else "neutral"),
            _kpi("Issues to Review", len(issues_to_review), "bad" if issues_to_review else "good"),
            _kpi("Risk Gate", risk_gate.get("status"), _status_tone(risk_gate.get("status"))),
            _kpi("TAVA Verification", verification.get("status"), _status_tone(verification.get("status"))),
            _kpi("Publication Allowed", result.get("publication_allowed"), "good" if result.get("publication_allowed") else "bad"),
            _kpi("Review Allowed", review_allowed, "good" if review_allowed else "bad"),
            _kpi("Release Status", release_status, "good" if release_status == "RELEASE_AUTHORIZED" else "warn" if release_status == "INTERNAL_REVIEW_ONLY" else "bad"),
            _kpi("Human Approval", "Approved" if human_approval.get("approved") else "Required", "good" if human_approval.get("approved") else "warn"),
            _kpi("Cross-Agent Conflicts", len(conflicts), "bad" if any(str(c.get("severity")).upper() == "CRITICAL" for c in conflicts) else "neutral"),
        ]
    )

    activity_html = "".join(
        (
            '<div class="activity-row">'
            f'<div><strong>{_e(task.get("agent_name"))}</strong> '
            f'<span class="muted">{_e(task.get("agent_id"))} · {_e(task.get("role"))}</span>'
            + (
                f'<div class="muted">{_e(task.get("error"))}</div>'
                if task.get("error")
                else ""
            )
            + "</div>"
            f"{_badge(task.get('status'))}"
            "</div>"
        )
        for task in tasks
    ) or '<p class="muted">No Agent activity recorded.</p>'

    alert_items: list[str] = []
    for finding in findings:
        severity = str(finding.get("severity", "")).upper()
        tone = "critical" if severity == "CRITICAL" else ""
        alert_items.append(
            f'<div class="alert {tone}"><strong>{_e(finding.get("finding_id"))} · '
            f'{_e(finding.get("severity"))} · {_e(finding.get("code"))}</strong>'
            f'<div>{_e(finding.get("description"))}</div>'
            f'<div class="muted">{_e(finding.get("agent_id") or finding.get("source"))}: '
            f'{_e(finding.get("recommendation"))}</div></div>'
        )
    for condition in conditions:
        alert_items.append(
            f'<div class="alert"><strong>Condition</strong><div>{_e(condition)}</div></div>'
        )
    if isinstance(improvement, dict) and improvement.get("status") == "PENDING_APPROVAL":
        alert_items.append(
            f'<div class="alert"><strong>Improvement awaiting human approval</strong>'
            f'<div>{_e(improvement.get("proposal_id"))} — {_e(improvement.get("problem"))}</div></div>'
        )
    alerts_html = "".join(alert_items) or '<p class="muted">No active manager alerts.</p>'

    overview_conditions = (
        "".join(f'<span class="condition">{_e(item)}</span>' for item in conditions)
        or '<span class="muted">No conditions</span>'
    )

    # --------------------------------------------------------------- Agent Center
    agent_options = "".join(
        f'<option value="{_e(task.get("agent_id"))}">{_e(task.get("agent_name"))} ({_e(task.get("agent_id"))})</option>'
        for task in tasks
    ) or '<option value="">No agents</option>'

    agent_panels: list[str] = []
    for index, task in enumerate(tasks):
        agent_id = task.get("agent_id")
        agent_result = task.get("agent_result") if isinstance(task.get("agent_result"), dict) else {}
        evaluation = task.get("evaluation") if isinstance(task.get("evaluation"), dict) else {}
        agent_metrics = (metrics.get("agents") or {}).get(agent_id) or {}
        agent_name = task.get("agent_name") or agent_id
        task_findings = [
            finding
            for finding in findings
            if finding.get("agent_id") == agent_id
        ]
        agent_improvements = [
            record for record in improvement_records if record.get("agent_id") == agent_id
        ]
        done_items = list(task.get("responsibility") or task.get("skills") or [])
        result_findings = agent_result.get("findings") if isinstance(agent_result, dict) else []
        if isinstance(result_findings, list):
            for item in result_findings:
                if isinstance(item, dict) and item.get("statement"):
                    done_items.append(item["statement"])
        if isinstance(agent_result, dict) and agent_result.get("summary"):
            done_items.insert(0, agent_result["summary"])

        needs_items: list[str] = []
        if task.get("status") in {"PENDING", "ASSIGNED", "RUNNING", "REVIEWING"}:
            needs_items.append("Awaiting execution in the governed daily workflow.")
        if task.get("status") in {"BLOCKED", "FAILED", "REJECTED", "TIMED_OUT"}:
            needs_items.append(
                f"Resolve {_label(task.get('status'))} state: {task.get('error') or 'see findings'}."
            )
        if task.get("dependencies"):
            dep_states = []
            for dependency in task.get("dependencies") or []:
                dep_task = tasks_by_agent.get(dependency) or {}
                dep_states.append(
                    f"{dependency} ({_label(dep_task.get('status') or 'unknown')})"
                )
            needs_items.append("Upstream dependencies: " + ", ".join(dep_states) + ".")
        downstream = [
            other.get("agent_id")
            for other in tasks
            if agent_id in (other.get("dependencies") or [])
        ]
        if downstream:
            needs_items.append("Downstream consumers: " + ", ".join(downstream) + ".")
        if task.get("status") == "ACCEPTED" and not needs_items:
            needs_items.append("No pending work for this run.")
        if task.get("status") == "ACCEPTED" and not task.get("error"):
            needs_items.append("Monitor new market data and re-evaluate on the next scheduled run.")

        improve_items: list[str] = []
        for finding in task_findings:
            improve_items.append(
                f"[{finding.get('severity')}] {finding.get('code')}: {finding.get('recommendation')}"
            )
        for record in agent_improvements:
            improve_items.append(
                f"Improvement {record.get('proposal_id')} ({record.get('status')}): "
                f"{record.get('problem') or record.get('summary') or ''}"
            )
        if not improve_items:
            improve_items.append("No open improvement items recorded for this Agent.")

        error_history: list[str] = []
        if task.get("error"):
            error_history.append(f"Latest error: {task.get('error')}")
        for finding in task_findings:
            error_history.append(f"{finding.get('code')} ({finding.get('severity')})")
        if not error_history:
            error_history.append("No errors or findings recorded.")

        executed_skills = [
            str(item.get("skill_id"))
            for item in (task.get("skill_executions") or [])
            if isinstance(item, dict)
            and str(item.get("invocation_status", "")).upper() == "EXECUTED"
        ]
        technical_rows = [
            ("Agent ID", agent_id),
            ("Version", task.get("agent_version")),
            ("Prompt version", task.get("prompt_version")),
            ("Model config", task.get("model_config_ref")),
            ("Execution status", task.get("execution_status")),
            ("Output schema", task.get("output_schema")),
            ("Skills available", task.get("skills")),
            ("Skills executed", executed_skills),
            ("Tool permissions", task.get("allowed_tools")),
            ("Input artifact", task.get("input_ref")),
            ("Input references", task.get("input_refs")),
            ("Output artifact", task.get("output_ref")),
            ("Evidence refs", agent_result.get("evidence_refs") if isinstance(agent_result, dict) else None),
            ("Owner", task.get("owner")),
            ("Deadline (s)", task.get("deadline_seconds")),
            ("Attempts", task.get("attempts")),
            ("Error history", error_history),
        ]

        active_class = " active" if index == 0 else ""
        agent_panels.append(
            f'<div class="agent-detail{active_class}" data-agent-detail="{_e(agent_id)}">'
            f'<div class="panel"><div class="card-head"><div>'
            f'<div class="eyebrow">Agent Detail</div>'
            f'<h2>{_e(agent_name)} {_badge(task.get("status"))}</h2>'
            f'<div class="muted">{_e(agent_id)} · v{_e(task.get("agent_version"))} · {_e(task.get("role"))}</div>'
            f'</div><div class="muted">Verdict: {_e(task.get("evaluation_verdict"))} · Score: {_score(task.get("score"))}</div></div>'
            f'<div class="kpis">'
            f'{_kpi("Acceptance", _rate(agent_metrics.get("acceptance_rate")), "good" if (agent_metrics.get("acceptance_rate") or 0) >= 0.85 else "warn")}'
            f'{_kpi("Reliability", _rate(agent_metrics.get("success_rate")))}'
            f'{_kpi("Avg duration (ms)", task.get("duration_ms"))}'
            f'{_kpi("Tokens", task.get("token_usage"))}'
            f'{_kpi("Tasks (this run)", agent_metrics.get("tasks"))}'
            f'</div>'
            f'<div class="columns">'
            f'<div><h3>What has it done?</h3>{_details_list(done_items)}</div>'
            f'<div><h3>What does it need to do?</h3>{_details_list(needs_items)}</div>'
            f'<div><h3>What should be improved?</h3>{_details_list(improve_items)}</div>'
            f'</div></div>'
            f'<div class="panel"><h3>Agent Definition, Permissions and Artifacts</h3>'
            f'<div class="kv">{_kv_rows(technical_rows)}</div></div>'
            f'</div>'
        )
    agent_panels_html = "".join(agent_panels) or '<div class="panel">No Agents in this run.</div>'

    # ------------------------------------------------------------ Task Management
    statuses = sorted({str(task.get("status")) for task in tasks})
    priorities = sorted({str(task.get("priority") or "medium") for task in tasks})
    agent_filter_options = "".join(
        f'<option value="{_e(task.get("agent_id"))}">{_e(task.get("agent_id"))}</option>'
        for task in tasks
    )
    status_filter_options = "".join(
        f'<option value="{_e(status)}">{_e(_label(status))} ({_e(status)})</option>'
        for status in statuses
    )
    priority_filter_options = "".join(
        f'<option value="{_e(priority)}">{_e(priority.title())}</option>'
        for priority in priorities
    )

    task_rows_html: list[str] = []
    for task in tasks:
        agent_id = task.get("agent_id")
        deps = []
        for dependency in task.get("dependencies") or []:
            dep_task = tasks_by_agent.get(dependency) or {}
            deps.append(f"{dependency} ({_label(dep_task.get('status') or 'unknown')})")
        search_text = " ".join(
            str(value or "")
            for value in (
                task.get("task_id"),
                task.get("agent_id"),
                task.get("agent_name"),
                task.get("task_type"),
                task.get("status"),
                task.get("error"),
                task.get("output_ref"),
            )
        ).lower()
        task_rows_html.append(
            f'<tr data-agent="{_e(agent_id)}" data-status="{_e(task.get("status"))}" '
            f'data-priority="{_e(task.get("priority") or "medium")}" data-search="{_e(search_text)}">'
            f'<td><span class="priority {_e(task.get("priority") or "medium")}">{_e(str(task.get("priority") or "medium").title())}</span></td>'
            f'<td><strong>{_e(task.get("task_id"))}</strong><div class="muted">{_e(task.get("task_type"))}</div></td>'
            f'<td>{_e(task.get("agent_name"))}<div class="muted">{_e(agent_id)} · v{_e(task.get("agent_version"))}</div></td>'
            f'<td>{_badge(task.get("status"))}</td>'
            f'<td>{_e(task.get("evaluation_verdict"))} · {_score(task.get("score"))}</td>'
            f'<td>{_e(deps) if deps else "none"}</td>'
            f'<td>{_e(task.get("attempts"))} attempts / {_e(task.get("deadline_seconds"))}s deadline</td>'
            f'<td>{_e(task.get("duration_ms"))} ms<br><span class="muted">{_e(task.get("token_usage"))} tokens</span></td>'
            f'<td>{_e(task.get("error"))}</td>'
            f'<td><code>{_e(task.get("input_ref"))}</code><br><code>{_e(task.get("output_ref"))}</code></td>'
            f'</tr>'
        )
    task_rows = "".join(task_rows_html) or '<tr><td colspan="10">No tasks recorded.</td></tr>'

    # --------------------------------------------------------------- Performance
    performance_rows: list[str] = []
    for task in tasks:
        agent_id = task.get("agent_id")
        agent_metrics = (metrics.get("agents") or {}).get(agent_id) or {}
        evaluation = task.get("evaluation") if isinstance(task.get("evaluation"), dict) else {}
        scorecard = quality_scorecards.get(agent_id) if isinstance(quality_scorecards, dict) else {}
        acceptance_score = task.get("execution_acceptance_score", evaluation.get("score", task.get("score")))
        domain_score = (scorecard or {}).get("domain_quality_score", task.get("domain_quality_score"))
        governance_verdict = (scorecard or {}).get("governance_verdict", task.get("governance_verdict"))
        performance_rows.append(
            "<tr>"
            f"<td>{_e(task.get('agent_name'))}<div class=\"muted\">{_e(agent_id)} · v{_e(task.get('agent_version'))}</div></td>"
            f"<td>{_score(acceptance_score)}<div class=\"muted\">execution/contract</div></td>"
            f"<td>{_score(domain_score)}<div class=\"muted\">{_e((scorecard or {}).get('domain_quality_assessment'))}</div></td>"
            f"<td>{_badge(governance_verdict)}</td>"
            f"<td>{_rate(agent_metrics.get('acceptance_rate'))}</td>"
            f"<td>{_rate(agent_metrics.get('success_rate'))}</td>"
            f"<td>{_e(task.get('duration_ms'))} ms</td>"
            f"<td>{_e(agent_metrics.get('p95_execution_time_ms'))} ms</td>"
            f"<td>{_e(task.get('token_usage'))}{' · incomplete' if task.get('efficiency_incomplete') else ''}</td>"
            f"<td>{_rate(agent_metrics.get('regression_rate'))}</td>"
            f"<td>{_rate(agent_metrics.get('evidence_coverage'))}</td>"
            f"<td>{_e(task.get('prompt_version'))}</td>"
            "</tr>"
        )
    performance_rows_html = "".join(performance_rows) or '<tr><td colspan="12">No per-Agent performance data.</td></tr>'

    version_rows: list[str] = []
    for task in tasks:
        evaluation = task.get("evaluation") if isinstance(task.get("evaluation"), dict) else {}
        version_rows.append(
            "<tr>"
            f"<td>{_e(task.get('agent_id'))}</td>"
            f"<td>v{_e(task.get('agent_version'))}</td>"
            f"<td>{_e(task.get('prompt_version'))}</td>"
            f"<td>{_e(task.get('model_config_ref'))}</td>"
            f"<td>{_score(evaluation.get('score', task.get('score')))}</td>"
            f"<td>{_rate(((metrics.get('agents') or {}).get(task.get('agent_id')) or {}).get('acceptance_rate'))}</td>"
            "</tr>"
        )
    version_rows_html = "".join(version_rows) or '<tr><td colspan="6">No version records.</td></tr>'

    # ------------------------------------------------------------ Improvement Center
    pipeline_cards = "".join(
        [
            _kpi("Identified", pipeline.get("identified", 0)),
            _kpi("Under testing", pipeline.get("under_testing", 0)),
            _kpi("Awaiting approval", pipeline.get("awaiting_approval", 0), "warn" if pipeline.get("awaiting_approval") else "neutral"),
            _kpi("Released", pipeline.get("released", 0), "good" if pipeline.get("released") else "neutral"),
            _kpi("Rejected / blocked", pipeline.get("rejected_or_blocked", 0), "bad" if pipeline.get("rejected_or_blocked") else "neutral"),
        ]
    )
    improvement_cards: list[str] = []
    for record in improvement_records:
        benchmark = record.get("benchmark_results") or {}
        shadow = record.get("shadow_results") or {}
        approval_record = record.get("human_approval_record") or {}
        deployment_history = record.get("deployment_history") or []
        improvement_cards.append(
            f'<div class="card">'
            f'<div class="card-head"><div><strong>{_e(record.get("proposal_id"))}</strong> · {_e(record.get("agent_id"))} '
            f'<span class="muted">({_e(record.get("from_version"))} → {_e(record.get("to_version"))})</span></div>'
            f'<div><span class="priority {_e(str(record.get("priority") or "medium").lower())}">{_e(str(record.get("priority") or "medium").title())}</span> '
            f'{_badge(record.get("status"))}</div></div>'
            f'<div class="record-grid">'
            f'{_kv_rows([("Problem", record.get("problem") or record.get("summary")), ("Evidence", record.get("evidence")), ("Root cause", record.get("root_cause")), ("Affected Agent", record.get("agent_id")), ("Affected version", record.get("from_version")), ("Proposed solution", record.get("proposed_solution") or record.get("summary")), ("Expected improvement", record.get("expected_improvement")), ("Category", record.get("category") or record.get("target")), ("Benchmark before", benchmark.get("baseline_score")), ("Benchmark after", benchmark.get("candidate_score")), ("Regression tests", (benchmark.get("regression_tests") or {}).get("passed") if isinstance(benchmark.get("regression_tests"), dict) else None), ("Shadow comparison", f"{_e(shadow.get('baseline_score'))} → {_e(shadow.get('candidate_score'))}" if shadow else None), ("Human approval", f"{_e(approval_record.get('approved'))} by {_e(approval_record.get('approved_by'))}" if approval_record else None), ("Deployed", record.get("deployed")), ("Deployment authorized", record.get("deployment_authorized")), ("Production change applied", record.get("production_change_applied")), ("Deployment history", deployment_history), ("Rollback to", record.get("rollback_to")), ("Reasons", record.get("reasons")), ("Violations", record.get("violations")), ("Lifecycle", record.get("lifecycle"))])}'
            f'</div></div>'
        )
    improvement_cards_html = "".join(improvement_cards) or (
        '<div class="panel">No improvement records are recorded for this state.</div>'
    )

    # ------------------------------------------------------------ Audit & Governance
    decision_task = None
    if isinstance(decision, dict):
        decision_task = tasks_by_agent.get(decision.get("agent_id"))
    if decision_task is None:
        decision_task = tasks_by_agent.get("investment-decision")
    risk_task = tasks_by_agent.get(risk_gate.get("agent_id") or "risk-analysis")
    tava_task = tasks_by_agent.get(verification.get("agent_id") or "tava-auditor")
    report_task = tasks_by_agent.get((research_report or {}).get("agent_id") or "research-report")

    decision_provenance_rows = [
        ("Generated by", decision.get("agent_id") if isinstance(decision, dict) else None),
        ("Agent version", decision_task.get("agent_version") if decision_task else None),
        ("Prompt version", decision_task.get("prompt_version") if decision_task else None),
        ("Model config", decision_task.get("model_config_ref") if decision_task else None),
        ("Task", decision.get("task_id") if isinstance(decision, dict) else None),
        ("Input artifact", decision_task.get("input_ref") if decision_task else None),
        ("Output artifact", decision_task.get("output_ref") if decision_task else None),
        ("Evidence refs", decision.get("evidence_refs") if isinstance(decision, dict) else None),
        ("Action", decision.get("action") if isinstance(decision, dict) else None),
        ("Accepted", decision.get("accepted") if isinstance(decision, dict) else None),
        ("Summary", decision.get("summary") if isinstance(decision, dict) else None),
    ]
    risk_rows = [
        ("Status", risk_gate.get("status")),
        ("Approve / veto", "VETO" if risk_gate.get("veto") else "APPROVE"),
        ("Hard breach", risk_gate.get("hard_breach")),
        ("Agent / task", f"{_e(risk_gate.get('agent_id'))} / {_e(risk_gate.get('task_id'))}"),
        ("Model / prompt", f"{_e(risk_task.get('model_config_ref') if risk_task else None)} / {_e(risk_task.get('prompt_version') if risk_task else None)}"),
        ("Summary", risk_gate.get("summary")),
        ("Evidence refs", risk_gate.get("evidence_refs")),
    ]
    verification_rows = [
        ("Status", verification.get("status")),
        ("Score", verification.get("score")),
        ("Verified", verification.get("verified")),
        ("Human review required", verification.get("human_review_required")),
        ("Agent / task", f"{_e(verification.get('agent_id'))} / {_e(verification.get('task_id'))}"),
        ("Model / prompt", f"{_e(tava_task.get('model_config_ref') if tava_task else None)} / {_e(tava_task.get('prompt_version') if tava_task else None)}"),
        ("Report ref", verification.get("report_ref")),
    ]
    approval_rows = [
        ("Required", human_approval.get("required", result.get("human_approval_required"))),
        ("Approved", human_approval.get("approved")),
        ("Approver", human_approval.get("approver")),
        ("Timestamp", human_approval.get("timestamp")),
        ("Note", human_approval.get("note")),
    ]
    production_change_count = sum(
        1
        for record in improvement_records
        if record.get("production_change_applied") is True
    )
    production_rows = [
        ("Execution mode", governance.get("execution_mode", result.get("execution_mode"))),
        ("Broker execution enabled", governance.get("broker_execution_enabled", False)),
        ("Current improvement production change", (improvement or {}).get("production_change_applied") if isinstance(improvement, dict) else None),
        ("Recorded production changes", production_change_count),
        ("Run human approval recorded", human_approval.get("approved")),
    ]
    audit_rows = [
        ("Round", f"#{_e(round_info.get('round_number'))} · {_e(run_id)}"),
        ("Workflow version", round_info.get("workflow_version")),
        ("Release", f"{_e(metadata.get('release_id'))} v{_e(metadata.get('release_version'))} · manifest_valid={_e(metadata.get('release_manifest_valid'))}"),
        ("Release manifest hash", metadata.get("release_manifest_hash")),
        ("Git commit / branch", f"{_e(metadata.get('git_short_sha') or metadata.get('git_commit_sha'))} · {_e(metadata.get('git_branch'))} · dirty={_e(metadata.get('git_dirty'))}"),
        ("Registry hash", metadata.get("registry_hash")),
        ("Config versions", metadata.get("config_versions")),
        ("Event log", f"{_e(metadata.get('event_log_ref'))} (hash-chained JSONL)"),
        ("State store", metadata.get("state_ref")),
        ("Round history", "round_history/rounds.jsonl + immutable snapshots"),
        ("Result invariants valid", metadata.get("invariants_valid")),
        ("Deterministic", metadata.get("deterministic")),
        ("Manager / evaluator", f"{_e(metadata.get('manager_version'))} / {_e(metadata.get('evaluator_version'))}"),
        ("Adapter", metadata.get("adapter")),
        ("Data validation", data_validation.get("status")),
    ]

    provenance_rows_html: list[str] = []
    for task in tasks:
        agent_result = task.get("agent_result") if isinstance(task.get("agent_result"), dict) else {}
        provenance_rows_html.append(
            "<tr>"
            f"<td>{_e(task.get('agent_id'))}</td>"
            f"<td>v{_e(task.get('agent_version'))}</td>"
            f"<td>{_e(task.get('prompt_version'))}</td>"
            f"<td>{_e(task.get('model_config_ref'))}</td>"
            f"<td><code>{_e(task.get('input_ref'))}</code></td>"
            f"<td><code>{_e(task.get('output_ref'))}</code></td>"
            f"<td>{_e(agent_result.get('evidence_refs') if isinstance(agent_result, dict) else None)}</td>"
            f"<td>{_e(task.get('allowed_tools'))}</td>"
            "</tr>"
        )
    provenance_table = "".join(provenance_rows_html) or '<tr><td colspan="8">No Agent provenance recorded.</td></tr>'

    findings_rows = "".join(
        (
            "<tr>"
            f"<td>{_e(f.get('finding_id'))}</td>"
            f"<td>{_badge(f.get('severity'))}</td>"
            f"<td>{_e(f.get('code'))}</td>"
            f"<td>{_e(f.get('agent_id'))} / {_e(f.get('task_id'))}</td>"
            f"<td>{_e(f.get('description'))}</td>"
            f"<td>{_e(f.get('recommendation'))}</td>"
            "</tr>"
        )
        for f in findings
    ) or '<tr><td colspan="6">No findings reported.</td></tr>'

    immutable_rules = governance.get("immutable_rules") or []
    forbidden_ops = governance.get("forbidden_operations") or []

    research_html = "N/A"
    if isinstance(research_report, dict):
        report = research_report.get("report") or {}
        sections = report.get("sections") if isinstance(report, dict) else None
        section_items = ""
        if isinstance(sections, list):
            section_items = "".join(
                (
                    f"<li><strong>{_e(section.get('heading'))}</strong>: {_e(section.get('content'))}</li>"
                    if isinstance(section, dict)
                    else f"<li>{_e(section)}</li>"
                )
                for section in sections
            )
        research_html = (
            f"<p><strong>{_e(report.get('title') if isinstance(report, dict) else '')}</strong></p>"
            f"<p>{_e(research_report.get('summary'))}</p>"
            f"<ul>{section_items}</ul>"
        )

    # ------------------------------------------------------------ Round History / Extension
    round_summaries = list(round_history.get("rounds") or [])
    previous_comparison = round_history.get("comparison_with_previous")
    trends_data = round_history.get("trends") or {}

    round_cards: list[str] = []
    for item in round_summaries:
        current_badge = ' <span class="badge neutral">Current</span>' if item.get("is_current") else ""
        round_cards.append(
            f'<div class="card"><div class="card-head"><div><strong>{_e(item.get("round_id"))}</strong>{current_badge}'
            f'<div class="muted">Round {_e(item.get("round_number"))} · {_e(item.get("market_date"))} · {_e(item.get("workflow_id"))} v{_e(item.get("workflow_version"))}</div></div>'
            f'{_badge(item.get("status"))}</div>'
            f'<div class="kv">{_kv_rows([
                ("Agent executions", item.get("agent_execution_count")),
                ("Accepted Agents", item.get("accepted_agent_count")),
                ("Identified issues", item.get("issue_count")),
                ("Improvement tasks", item.get("improvement_task_count")),
                ("Execution acceptance average", item.get("execution_acceptance_average", item.get("quality_average"))),
                ("Domain quality average", item.get("domain_quality_average")),
                ("Governance pass rate", item.get("governance_pass_rate")),
                ("TAVA status", item.get("tava_status")),
                ("Waiting for approval", item.get("waiting_for_approval")),
            ])}</div></div>'
        )
    round_cards_html = "".join(round_cards) or '<p class="muted">No historical rounds recorded.</p>'

    round_detail_rows = []
    for task in tasks:
        executed_skills = [
            str(item.get("skill_id"))
            for item in (task.get("skill_executions") or [])
            if isinstance(item, dict)
            and str(item.get("invocation_status", "")).upper() == "EXECUTED"
        ]
        round_detail_rows.append(
            "<tr>"
            f"<td>{_e(task.get('task_id'))}</td>"
            f"<td>{_e(task.get('agent_id'))}<div class=\"muted\">v{_e(task.get('agent_version'))} · prompt {_e(task.get('prompt_version'))}</div></td>"
            f"<td>{_badge(task.get('status'))}<div class=\"muted\">{_e(task.get('execution_status'))}</div></td>"
            f"<td>{_e(task.get('model'))}</td>"
            f"<td>{_e(executed_skills)}</td>"
            f"<td>{_e(task.get('duration_ms'))} ms<br><span class=\"muted\">{_e(task.get('token_usage'))} tokens</span></td>"
            f"<td><code>{_e(task.get('input_ref'))}</code><br><code>{_e(task.get('output_ref'))}</code></td>"
            f"<td>{_e(task.get('score'))} · {_e(task.get('evaluation_verdict'))}</td>"
            "</tr>"
        )
    round_detail_rows_html = "".join(round_detail_rows) or '<tr><td colspan="8">No round detail.</td></tr>'

    comparison_html = '<p class="muted">No previous round is available for comparison. This round is recorded as the baseline.</p>'
    if isinstance(previous_comparison, dict):
        operational = previous_comparison.get("operational_comparison") or {}
        base_counts = operational.get("base") or {}
        target_counts = operational.get("target") or {}
        delta = operational.get("delta") or {}
        controlled = previous_comparison.get("controlled_quality_comparison") or {}
        comparison_metric_rows = [
            ("Status", base_counts.get("status"), target_counts.get("status")),
            ("Accepted Agents", base_counts.get("accepted_agents"), target_counts.get("accepted_agents")),
            ("Findings", base_counts.get("findings"), target_counts.get("findings")),
            ("Issues", base_counts.get("issues"), target_counts.get("issues")),
            ("Improvement tasks", base_counts.get("improvement_tasks"), target_counts.get("improvement_tasks")),
            ("Total duration (ms)", base_counts.get("total_duration_ms"), target_counts.get("total_duration_ms")),
            ("Total tokens", base_counts.get("total_tokens"), target_counts.get("total_tokens")),
            ("TAVA status", base_counts.get("tava_status"), target_counts.get("tava_status")),
            ("Data validation", base_counts.get("data_validation_status"), target_counts.get("data_validation_status")),
        ]
        comparison_rows_html = "".join(
            f"<tr><td>{_e(label)}</td><td>{_e(base)}</td><td>{_e(target)}</td></tr>"
            for label, base, target in comparison_metric_rows
        )
        agent_compare_rows = "".join(
            f"<tr><td>{_e(row.get('agent_id'))}</td>"
            f"<td>v{_e((row.get('base') or {}).get('agent_version'))} · {_e((row.get('base') or {}).get('quality_score'))}</td>"
            f"<td>v{_e((row.get('target') or {}).get('agent_version'))} · {_e((row.get('target') or {}).get('quality_score'))}</td>"
            f"<td>{_e((row.get('delta') or {}).get('quality_score'))}</td>"
            f"<td>{_e((row.get('delta') or {}).get('duration_ms'))} ms / {_e((row.get('delta') or {}).get('token_usage'))} tokens</td>"
            f"<td>{_e((row.get('target') or {}).get('skills_executed'))}</td></tr>"
            for row in previous_comparison.get("agent_comparison") or []
        ) or '<tr><td colspan="6">No Agent comparison.</td></tr>'
        issue_tracking = previous_comparison.get("issue_tracking") or {}
        improvement_tracking = previous_comparison.get("improvement_tracking") or {}
        checks = controlled.get("checks") or {}
        checks_html = _kv_rows([(key, value) for key, value in checks.items()])
        comparison_html = f"""
          <div class="kv">{_kv_rows([
            ("Baseline round", previous_comparison.get("base_round_id")),
            ("Comparison round", previous_comparison.get("target_round_id")),
            ("Controlled comparison eligible", controlled.get("eligible")),
            ("Interpretation", controlled.get("interpretation")),
            ("Caveats", controlled.get("reasons")),
          ])}</div>
          <h3>Operational Comparison</h3>
          <table><thead><tr><th>Metric</th><th>Baseline</th><th>Comparison</th></tr></thead><tbody>{comparison_rows_html}</tbody></table>
          <h3>Controlled Quality Comparison Checks</h3>
          <div class="kv">{checks_html}</div>
          <h3>Agent Comparison</h3>
          <table><thead><tr><th>Agent</th><th>Baseline</th><th>Comparison</th><th>Quality delta</th><th>Cost delta</th><th>Skills executed</th></tr></thead><tbody>{agent_compare_rows}</tbody></table>
          <h3>Issue Tracking</h3>
          <div class="kv">{_kv_rows([
            ("New issues", len(issue_tracking.get("new") or [])),
            ("Resolved issues", len(issue_tracking.get("resolved") or [])),
            ("Persisting issues", len(issue_tracking.get("persisting") or [])),
          ])}</div>
          <h3>Improvement Tracking</h3>
          <div class="kv">{_kv_rows([
            ("New improvement tasks", len(improvement_tracking.get("new_tasks") or [])),
            ("Persisting improvement tasks", len(improvement_tracking.get("persisting_tasks") or [])),
            ("Resolved improvement tasks", len(improvement_tracking.get("resolved_tasks") or [])),
            ("Linked issue IDs", improvement_tracking.get("linked_issues")),
          ])}</div>
        """

    trend_rows: list[str] = []
    for agent_id, entry in (trends_data.get("agents") or {}).items():
        for point in entry.get("trend") or []:
            trend_rows.append(
                "<tr>"
                f"<td>{_e(agent_id)}</td>"
                f"<td>{_e(point.get('round_number'))} · {_e(point.get('round_id'))}</td>"
                f"<td>v{_e(point.get('agent_version'))} / prompt {_e(point.get('prompt_version'))}</td>"
                f"<td>{_score(point.get('quality_score'))}</td>"
                f"<td>{_rate(point.get('acceptance_rate'))}</td>"
                f"<td>{_e(point.get('duration_ms'))} ms</td>"
                f"<td>{_e(point.get('token_usage'))}</td>"
                f"<td>{_e(point.get('findings_count'))}</td>"
                "</tr>"
            )
    trend_rows_html = "".join(trend_rows) or '<tr><td colspan="8">No trend data.</td></tr>'

    history_version_rows = "".join(
        "<tr>"
        f"<td>{_e(row.get('agent_id'))}</td>"
        f"<td>v{_e(row.get('agent_version'))}</td>"
        f"<td>{_e(row.get('prompt_version'))}</td>"
        f"<td>{_e(row.get('model'))}</td>"
        f"<td>{_score(row.get('quality_score'))}</td>"
        f"<td>{_rate(row.get('acceptance_rate'))}</td>"
        "</tr>"
        for row in (round_history.get("version_comparison") or [])
    ) or '<tr><td colspan="6">No version comparison data.</td></tr>'

    round_improvement_rows = "".join(
        "<tr>"
        f"<td><strong>{_e(item.get('task_id'))}</strong><div class=\"muted\">{_e(item.get('issue_id'))}</div></td>"
        f"<td>{_e(item.get('agent_id'))} v{_e(item.get('agent_version'))}</td>"
        f"<td><span class=\"priority {_e(str(item.get('priority') or 'P2').lower())}\">{_e(item.get('priority'))}</span></td>"
        f"<td>{_e(item.get('problem'))}<div class=\"muted\">{_e(item.get('proposed_change'))}</div></td>"
        f"<td>{_e(item.get('root_cause'))}</td>"
        f"<td>{_e(item.get('acceptance_criteria'))}</td>"
        f"<td>{_e(item.get('regression_tests'))}</td>"
        f"<td>{_e(item.get('approval_status'))} · {_e(item.get('status'))}</td>"
        "</tr>"
        for item in round_improvement_tasks
        if isinstance(item, dict)
    ) or '<tr><td colspan="8">No round improvement tasks recorded.</td></tr>'

    round_issue_rows = "".join(
        "<tr>"
        f"<td>{_e(issue.get('issue_id'))}</td>"
        f"<td>{_e(issue.get('agent_id'))} v{_e(issue.get('agent_version'))}</td>"
        f"<td>{_e(issue.get('code'))}</td>"
        f"<td>{_badge(issue.get('severity'))}</td>"
        f"<td>{_e(issue.get('priority'))}</td>"
        f"<td>{_e(issue.get('description'))}</td>"
        f"<td>{_e(issue.get('evidence'))}</td>"
        f"<td>{_e(issue.get('status'))}</td>"
        "</tr>"
        for issue in round_issues
        if isinstance(issue, dict)
    ) or '<tr><td colspan="8">No issues recorded.</td></tr>'

    next_round_actions = []
    if isinstance(next_round_proposal, dict):
        for action in next_round_proposal.get("proposed_actions") or []:
            next_round_actions.append(f"<li>{_e(action)}</li>")
        next_round_html = (
            f'<div class="kv">{_kv_rows([
                ("Status", next_round_proposal.get("status")),
                ("Human approval required", next_round_proposal.get("requires_human_approval", True)),
                ("Waiting for approval", result.get("waiting_for_approval")),
            ])}</div><ul class="detail-list">{"".join(next_round_actions)}</ul>'
        )
    else:
        next_round_html = '<p class="muted">No next-round proposal recorded in this run.</p>'

    # ------------------------------------------------------- Target Instruments
    target_rows: list[str] = []
    for item in target_results:
        reports = item.get("reports") or {}
        links = item.get("report_links") or {}
        issue_text = "; ".join(str(issue) for issue in (item.get("critical_issues") or [])) or "none"
        gates = item.get("gates") or {}
        gates_text = (
            ", ".join(f"{key}={value}" for key, value in gates.items() if value is not None)
            if isinstance(gates, dict)
            else str(gates)
        )
        price = item.get("latest_price")
        price_text = f"{_e(price)} ({_e(item.get('price_date'))})" if price is not None else "N/A"
        html_href = (links.get("html") if isinstance(links, dict) else None) or (
            reports.get("html") if isinstance(reports, dict) else None
        )
        json_href = (links.get("json") if isinstance(links, dict) else None) or (
            reports.get("json") if isinstance(reports, dict) else None
        )
        ticker_html = (
            f'<a href="{_e(html_href)}" target="_blank" rel="noopener"><strong>{_e(item.get("ticker"))}</strong></a>'
            if html_href
            else f"<strong>{_e(item.get('ticker'))}</strong>"
        )
        name_html = (
            f'<a href="{_e(html_href)}" target="_blank" rel="noopener">{_e(item.get("name"))}</a>'
            if html_href and item.get("name")
            else _e(item.get("name"))
        )
        link_parts = []
        if html_href:
            link_parts.append(
                f'<a href="{_e(html_href)}" target="_blank" rel="noopener">HTML Report</a>'
            )
        if json_href:
            link_parts.append(
                f'<a href="{_e(json_href)}" target="_blank" rel="noopener">JSON</a>'
            )
        target_rows.append(
            "<tr>"
            f"<td>{ticker_html}</td>"
            f"<td>{name_html}<div class=\"muted\">{_e(item.get('instrument_type'))} · {_e(item.get('mode'))}</div></td>"
            f"<td>{price_text}<br><span class=\"muted\">identity={_e(item.get('identity_status'))}</span></td>"
            f"<td>{_badge(item.get('status'))}<div class=\"muted\">signal={_e(item.get('signal'))} · score={_score(item.get('score'))}</div></td>"
            f"<td>{_e(gates_text)}</td>"
            f"<td>{_e(issue_text)}</td>"
            f"<td>{' · '.join(link_parts) if link_parts else 'N/A'}</td>"
            "</tr>"
        )
    target_rows_html = "".join(target_rows) or '<tr><td colspan="7">No target instrument results attached. Run `mamf targets run --list target_instrument_list.txt`.</td></tr>'
    target_kpis = "".join(
        [
            _kpi("Target instruments", target_data.get("target_count", 0)),
            _kpi(
                "Completed",
                target_data.get("completed_count", 0),
                "good" if target_data.get("completed_count") else "neutral",
            ),
            _kpi(
                "Failed",
                target_data.get("failed_count", 0),
                "bad" if target_data.get("failed_count") else "good",
            ),
            _kpi(
                "Status counts",
                ", ".join(
                    f"{key}={value}"
                    for key, value in (target_data.get("status_counts") or {}).items()
                )
                or "N/A",
                "warn",
            ),
        ]
    )

    publication_reasons_html = (
        "".join(f'<span class="condition">{_e(item)}</span>' for item in publication_block_reasons)
        or '<span class="muted">No publication blockers</span>'
    )
    conflict_rows_html = "".join(
        "<tr>"
        f"<td>{_e(item.get('conflict_id'))}</td>"
        f"<td>{_badge(item.get('severity'))}</td>"
        f"<td>{_e(item.get('type'))}</td>"
        f"<td>{_e(item.get('agents'))}</td>"
        f"<td>{_e(item.get('description'))}</td>"
        f"<td>{_e(item.get('evidence_refs'))}</td>"
        "</tr>"
        for item in conflicts
        if isinstance(item, dict)
    ) or '<tr><td colspan="6">No cross-Agent conflicts detected.</td></tr>'

    round_header = f"Round {_e(round_info.get('round_number'))} · {_e(run_id)}"
    round_tab_class = "tab"
    if not round_summaries:
        # Ensure the current round is still visible in the console.
        round_cards_html = (
            round_cards_html
            + '<p class="muted">Current round snapshot metadata is recorded when the round completes.</p>'
        )

    system_health = (
        "System healthy"
        if run_status == "READY_FOR_REVIEW"
        else "System requires attention"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trading-MAMF Agent Operations Center — {_e(run_id)}</title>
<style>{CSS}</style>
</head>
<body>
<header>
  <div>
    <div class="eyebrow">Trading-MAMF / Agent Operations Center</div>
    <h1>{_e(system_health)}</h1>
    <div class="muted">Daily operations · {round_header} · workflow {_e(result.get('workflow_id'))} · {_e(run_timestamp)}</div>
  </div>
  <div>{_badge(run_status)} <span class="muted">publication_allowed={_e(result.get('publication_allowed'))}</span></div>
</header>
<nav>
  <button class="active" data-tab="overview">Overview</button>
  <button data-tab="round-history">Round History</button>
  <button data-tab="target-instruments">Target Instruments</button>
  <button data-tab="agents">Agent Center</button>
  <button data-tab="tasks">Task Management</button>
  <button data-tab="performance">Performance</button>
  <button data-tab="improvement">Improvement Center</button>
  <button data-tab="audit">Audit &amp; Governance</button>
</nav>
<main>
  <section id="overview" class="tab active">
    <h2>Overview</h2>
    <div class="kpis">{overview_kpis}</div>
    <div class="columns">
      <div class="panel">
        <h3>Conditions</h3>
        {overview_conditions}
      </div>
      <div class="panel">
        <h3>Publication Gate <span class="muted">· {_e(release_status)}</span></h3>
        <p class="muted">Release as an approved investment recommendation requires overall PASS/READY status, TAVA PASS, no hard blockers or critical conflicts, and recorded named human approval.</p>
        {publication_reasons_html}
      </div>
    </div>
    <div class="panel">
      <h3>Cross-Agent Conflicts ({len(conflicts)})</h3>
      <table>
        <thead><tr><th>Conflict</th><th>Severity</th><th>Type</th><th>Agents</th><th>Description</th><th>Evidence</th></tr></thead>
        <tbody>{conflict_rows_html}</tbody>
      </table>
    </div>
    <div class="columns">
      <div class="panel">
        <h3>Agent Activity</h3>
        {activity_html}
      </div>
      <div class="panel">
        <h3>Manager Alerts</h3>
        {alerts_html}
      </div>
    </div>
    <div class="panel">
      <h3>Next Round Proposal</h3>
      {next_round_html}
    </div>
    <div class="panel">
      <h3>System Metrics</h3>
      <div class="kv">{_kv_rows([
        ("Success rate", _rate(metrics.get("success_rate"))),
        ("Acceptance rate", _rate(metrics.get("acceptance_rate"))),
        ("p95 execution time", f"{_e(metrics.get('p95_execution_time_ms'))} ms"),
        ("Timeout rate", _rate(metrics.get("timeout_rate"))),
        ("Schema failure rate", _rate(metrics.get("schema_failure_rate"))),
        ("Evidence coverage", _rate(metrics.get("evidence_coverage"))),
        ("Token usage", metrics.get("token_usage")),
        ("Regression rate", _rate(metrics.get("regression_rate"))),
      ])}</div>
    </div>
  </section>

  <section id="round-history" class="{round_tab_class}">
    <h2>Round History <span class="muted">· immutable analysis rounds, comparison, trends and improvement tracking</span></h2>
    <div class="kpis">
      {_kpi("Total recorded rounds", round_history.get("total_rounds", len(round_summaries)))}
      {_kpi("Current round", round_info.get("round_number"))}
      {_kpi("Previous round", round_history.get("previous_round_id"))}
      {_kpi("Waiting for approval", result.get("waiting_for_approval"), "warn")}
    </div>
    <div class="panel">
      <h3>Round History</h3>
      {round_cards_html}
    </div>
    <div class="panel">
      <h3>Round Detail <span class="muted">· every Agent execution, inputs, outputs and Skills</span></h3>
      <table>
        <thead><tr><th>Task</th><th>Agent</th><th>Status / Execution</th><th>Model</th><th>Skills executed</th><th>Duration / Cost</th><th>Artifacts</th><th>Evaluation</th></tr></thead>
        <tbody>{round_detail_rows_html}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Round Comparison <span class="muted">· side-by-side differences with controlled-quality caveats</span></h3>
      {comparison_html}
    </div>
    <div class="panel">
      <h3>Agent Performance Trends</h3>
      <table>
        <thead><tr><th>Agent</th><th>Round</th><th>Version / Prompt</th><th>Quality score</th><th>Acceptance</th><th>Duration</th><th>Tokens</th><th>Findings</th></tr></thead>
        <tbody>{trend_rows_html}</tbody>
      </table>
    </div>
    <div class="columns">
      <div class="panel">
        <h3>Version Comparison</h3>
        <p class="muted">Controlled quality comparison requires identical market data snapshots, workflow version, evaluator version and scoring rules; operational comparison is always available with caveats.</p>
        <table>
          <thead><tr><th>Agent</th><th>Agent version</th><th>Prompt version</th><th>Model</th><th>Quality score</th><th>Acceptance</th></tr></thead>
          <tbody>{history_version_rows}</tbody>
        </table>
      </div>
      <div class="panel">
        <h3>Improvement Tracking</h3>
        <p class="muted">Round improvement tasks link back to the issues that generated them and require human approval before the next round.</p>
        <div class="kv">{_kv_rows([
          ("Current round issues", len(round_issues)),
          ("Current round improvement tasks", len(round_improvement_tasks)),
          ("Next round approval required", True),
        ])}</div>
      </div>
    </div>
  </section>

  <section id="target-instruments" class="tab">
    <h2>Target Instruments <span class="muted">· Trader Expert Agent runs for {_e(target_data.get('source_list') or 'target_instrument_list.txt')}</span></h2>
    <div class="kpis">{target_kpis}</div>
    <div class="panel">
      <h3>Target Instrument Analysis Results</h3>
      <p class="muted">These are direct Trader Expert Agent runs triggered from the target instrument list. Exchange ETFs use exchange price history; QDII/open-end funds use Eastmoney NAV history converted to OHLCV CSV. Results are research-only and require human review; a signal of INSUFFICIENT_DATA means data/portfolio/identity gates were not satisfied (see critical issues and report links).</p>
      <table>
        <thead><tr><th>Ticker</th><th>Instrument</th><th>Latest price / NAV</th><th>Decision status / signal</th><th>Gates</th><th>Critical issues</th><th>Reports</th></tr></thead>
        <tbody>{target_rows_html}</tbody>
      </table>
    </div>
  </section>

  <section id="agents" class="tab">
    <h2>Agent Center <span class="muted">· Agent Details and working history</span></h2>
    <div class="agent-select-row">
      <label class="muted" for="agent-select">Select Agent</label>
      <select id="agent-select">{agent_options}</select>
    </div>
    {agent_panels_html}
  </section>

  <section id="tasks" class="tab">
    <h2>Task Management <span class="muted">· Execution History and task queue · daily run {_e(run_id)}</span></h2>
    <div class="kpis">
      {_kpi("Completed", len(completed_tasks), "good" if completed_tasks else "neutral")}
      {_kpi("Pending / in progress", len(pending_tasks), "warn" if pending_tasks else "neutral")}
      {_kpi("Blocked / failed", len(attention_tasks), "bad" if attention_tasks else "good")}
      {_kpi("Conditions", len(conditions), "warn" if conditions else "good")}
    </div>
    <div class="panel">
      <div class="toolbar">
        <label>Agent<select id="filter-agent"><option value="">All Agents</option>{agent_filter_options}</select></label>
        <label>Status<select id="filter-status"><option value="">All Statuses</option>{status_filter_options}</select></label>
        <label>Priority<select id="filter-priority"><option value="">All Priorities</option>{priority_filter_options}</select></label>
        <label>Search<input id="filter-search" type="search" placeholder="task, agent, error, artifact"></label>
      </div>
      <table id="task-table">
        <thead>
          <tr><th>Priority</th><th>Task</th><th>Agent</th><th>Status</th><th>Verdict / Score</th><th>Dependencies</th><th>Attempts / Deadline</th><th>Duration / Tokens</th><th>Error</th><th>Artifacts</th></tr>
        </thead>
        <tbody>{task_rows}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Data Validation</h3>
      <div class="kv">{_kv_rows([
        ("Status", data_validation.get("status")),
        ("Reported status", data_validation.get("reported_status")),
        ("As of", data_validation.get("as_of")),
        ("Critical missing", data_validation.get("critical_missing")),
        ("Stale sources", data_validation.get("stale_sources")),
        ("Degraded sources", data_validation.get("degraded_sources")),
        ("Critical stale", data_validation.get("critical_stale")),
      ])}</div>
    </div>
  </section>

  <section id="performance" class="tab">
    <h2>Performance <span class="muted">· quality, reliability, execution time, cost and version comparison</span></h2>
    <div class="kpis">
      {_kpi("System quality (evidence)", _rate(metrics.get("evidence_coverage")))}
      {_kpi("Output acceptance", _rate(metrics.get("acceptance_rate")))}
      {_kpi("Reliability", _rate(metrics.get("success_rate")))}
      {_kpi("p95 execution", f"{_e(metrics.get('p95_execution_time_ms'))} ms")}
      {_kpi("Cost (tokens)", metrics.get("token_usage"))}
      {_kpi("Regression rate", _rate(metrics.get("regression_rate")))}
      {_kpi("Execution acceptance avg", _score(metrics.get("execution_acceptance_average")))}
      {_kpi("Domain quality avg", _score(metrics.get("domain_quality_average")))}
      {_kpi("Governance pass rate", _rate(metrics.get("governance_pass_rate")))}
    </div>
    <div class="panel">
      <h3>Agent Performance</h3>
      <p class="muted">Scores are reported separately: execution/contract acceptance, independent domain quality, and governance eligibility are never collapsed into one score. Missing token usage marks efficiency incomplete.</p>
      <table>
        <thead>
          <tr><th>Agent</th><th>Execution acceptance</th><th>Domain quality</th><th>Governance verdict</th><th>Acceptance rate</th><th>Reliability</th><th>Avg duration</th><th>p95 duration</th><th>Cost (tokens)</th><th>Regression rate</th><th>Evidence coverage</th><th>Prompt version</th></tr>
        </thead>
        <tbody>{performance_rows_html}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Version Comparison</h3>
      <p class="muted">Recorded executions use the versions below. Comparing Agent versions requires replaying identical historical test cases on each version; this fixture run records one version per Agent.</p>
      <table>
        <thead>
          <tr><th>Agent</th><th>Agent version</th><th>Prompt version</th><th>Model config</th><th>Execution acceptance</th><th>Acceptance rate</th></tr>
        </thead>
        <tbody>{version_rows_html}</tbody>
      </table>
    </div>
  </section>

  <section id="improvement" class="tab">
    <h2>Improvement Center <span class="muted">· what should be improved?</span></h2>
    <div class="kpis">
      {_kpi("Open improvement items", len(improvement_open) or improvement_center.get("open_count", 0), "warn" if improvement_open else "neutral")}
      {_kpi("Total records", len(improvement_records))}
    </div>
    <div class="pipeline">{pipeline_cards}</div>
    <div class="panel">
      <h3>Open Improvement Items and Pipeline</h3>
      {improvement_cards_html}
      <p class="muted">Each improvement record tracks problem, evidence, root cause, affected Agent/version, proposed solution, expected improvement, benchmark before/after, named human approval, deployment and rollback history. Agents may propose improvements but production changes require governed human approval.</p>
    </div>
    <div class="panel">
      <h3>Round Improvement Tasks ({len(round_improvement_tasks)})</h3>
      <table>
        <thead><tr><th>Task / Linked issue</th><th>Affected Agent</th><th>Priority</th><th>Problem and proposed change</th><th>Root cause</th><th>Acceptance criteria</th><th>Regression tests</th><th>Approval / Status</th></tr></thead>
        <tbody>{round_improvement_rows}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Detected Issues ({len(round_issues)})</h3>
      <table>
        <thead><tr><th>Issue</th><th>Agent</th><th>Code</th><th>Severity</th><th>Priority</th><th>Description</th><th>Evidence</th><th>Status</th></tr></thead>
        <tbody>{round_issue_rows}</tbody>
      </table>
    </div>
  </section>

  <section id="audit" class="tab">
    <h2>Audit &amp; Governance <span class="muted">· Decision Audit and trust verification</span></h2>
    <div class="columns">
      <div class="panel">
        <h3>Recommendation Provenance</h3>
        <div class="kv">{_kv_rows(decision_provenance_rows)}</div>
      </div>
      <div class="panel">
        <h3>Risk Gate</h3>
        <div class="kv">{_kv_rows(risk_rows)}</div>
      </div>
    </div>
    <div class="columns">
      <div class="panel">
        <h3>TAVA Independent Verification</h3>
        <div class="kv">{_kv_rows(verification_rows)}</div>
      </div>
      <div class="panel">
        <h3>Human Approval</h3>
        <div class="kv">{_kv_rows(approval_rows)}</div>
      </div>
    </div>
    <div class="columns">
      <div class="panel">
        <h3>Production Changes and Execution Mode</h3>
        <div class="kv">{_kv_rows(production_rows)}</div>
      </div>
      <div class="panel">
        <h3>Audit Trail</h3>
        <div class="kv">{_kv_rows(audit_rows)}</div>
      </div>
    </div>
    <div class="panel">
      <h3>Research Report</h3>
      {research_html}
    </div>
    <div class="panel">
      <h3>Publication Gate and Release Authorization</h3>
      <div class="kv">{_kv_rows([
        ("Publication allowed", result.get("publication_allowed")),
        ("Review allowed (internal)", review_allowed),
        ("Release status", release_status),
        ("Human approval approved", human_approval.get("approved")),
        ("Human approval approver", human_approval.get("approver")),
        ("TAVA overall release verdict", verification.get("overall_release_verdict")),
        ("Block reasons", publication_block_reasons),
      ])}</div>
    </div>
    <div class="panel">
      <h3>Cross-Agent Conflicts</h3>
      <table>
        <thead><tr><th>Conflict</th><th>Severity</th><th>Type</th><th>Agents</th><th>Description</th><th>Evidence</th></tr></thead>
        <tbody>{conflict_rows_html}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Agent Provenance (model, prompt version, artifacts, permissions)</h3>
      <table>
        <thead>
          <tr><th>Agent</th><th>Version</th><th>Prompt version</th><th>Model config</th><th>Input artifact</th><th>Output artifact</th><th>Evidence refs</th><th>Allowed tools</th></tr>
        </thead>
        <tbody>{provenance_table}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Findings ({len(findings)})</h3>
      <table>
        <thead><tr><th>ID</th><th>Severity</th><th>Code</th><th>Agent / Task</th><th>Description</th><th>Recommendation</th></tr></thead>
        <tbody>{findings_rows}</tbody>
      </table>
    </div>
    <div class="panel">
      <h3>Governance Controls</h3>
      <ul class="detail-list">
        <li>Execution mode: <strong>{_e(governance.get("execution_mode", result.get("execution_mode")))}</strong>; broker execution enabled: <strong>{_e(governance.get("broker_execution_enabled", False))}</strong>.</li>
        <li>Immutable rules: {_e(immutable_rules)}.</li>
        <li>Forbidden operations: {_e(forbidden_ops)}.</li>
        <li>Risk hard veto and TAVA release gates cannot be overridden by Agent scores.</li>
        <li>Every release requires named human approval; the UI is driven by persisted execution records, not LLM self-summary.</li>
      </ul>
    </div>
  </section>
</main>
<div class="footer">
  Trading-MAMF Operations Dashboard · Agent Operations Center · Trading-MAMF {_e(metadata.get("framework_version"))} (phase {_e(metadata.get("phase"))}) · deterministic={_e(metadata.get("deterministic"))} · recommendation-only decision support; named human approval required. No live OpenClaw or broker connection.
</div>
<script>{SCRIPT}</script>
</body>
</html>
"""


def write_dashboard(result: dict[str, Any], out_path: str | Path) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(result), encoding="utf-8")
    return path
