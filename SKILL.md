---
name: mamf-agent-management
description: Run and govern the Trading Multi-Agent Management Framework (MAMF) — validate the Agent registry/DAG, execute workflows, verify contracts and evaluations, enforce risk/TAVA gates, audit hash-chained events, evaluate improvement proposals, and render the operations dashboard.
version: "1.0"
---

# Trading-MAMF — Multi-Agent Management Framework (Skill)

## When to use

Use this skill when asked to manage multiple trading Agents as a governed system: validate or inspect the Agent registry, run a daily multi-Agent workflow, track task state and failures, enforce risk veto or TAVA gates, review Agent scorecards and metrics, audit execution events, evaluate Agent improvement proposals, or produce a research/operations report or dashboard.

## Commands

```bash
python -m mamf run <run_input.json> --output-dir reports --state-dir .mamf_state [--dashboard]
python -m mamf round <round_input.json> --output-dir reports/rounds --state-dir .mamf_state [--dashboard]
python -m mamf round <round_input.json> --live [--workspace ..] --output-dir reports/live_round --state-dir reports/.live_state [--dashboard]
python -m mamf history list|show|compare|trends|benchmark|export|import|backup|restore|sync-postgres ... --state-dir .mamf_state
python -m mamf serve --port 8000 --config-dir config/round --state-dir .mamf_state
python -m mamf schedule <round_input.json> --iterations N --interval SECONDS [--live] --state-dir .mamf_state
python -m mamf hierarchy list|run|pipeline|history --config config/hierarchy.yaml
python -m mamf release check|notes [--manifest release-manifest.yaml] [--out FILE]
python -m mamf git-audit [--repo .] [--gate-exit-code]
python -m mamf targets run|sync [--list ../target_instrument_list.txt] [--output-dir reports]
python -m mamf dashboard --result reports/mamf_result.json --out reports/dashboard.html
python -m mamf improve <improvement_proposal.json> [--output outcome.json]
python -m mamf audit --state-dir .mamf_state [--result reports/mamf_result.json]
python -m mamf registry [--config-dir config]
```

## Inputs

- Run input matching `schemas/run-input.schema.json`; daily sample: `examples/sample_run.json`; V1.1 round sample: `examples/sample_round.json` (uses `config/round` and `schemas/agent-report.schema.json`). Optional `human_approval` records `approved`, named `approver`, `timestamp` and `note`; `approved=true` requires a named approver.
- Agent results matching `schemas/result.schema.json`.
- Improvement proposals matching `schemas/improvement-proposal.schema.json`; examples in `examples/improvement_*.json`.
- Registry and policies in `config/agents.yaml` and `config/policies.yaml`.

## Outputs

- `mamf_result.json` — deterministic run result: status, publication gate, risk gate, TAVA verification, decision, research report, human approval record, governance summary, tasks/evaluations with priority and provenance (prompt version, model, tools, artifacts), findings, conditions, metrics, improvement outcome/center and metadata.
- `mamf_report.md` — human-readable operations report.
- `artifacts/<run_id>/<task_id>-<agent_id>.json` — per-task Agent result and evaluation.
- `events.jsonl` and `state.json` in the state directory — hash-chained audit log and accepted-task/idempotency store.
- `dashboard.html` — self-contained Agent Management Console driven by persisted execution records: Overview, Round History (round list/detail/comparison/trends/version comparison/improvement tracking), Agent Center, Task Management (filters by Agent/status/priority/search), Performance (quality, acceptance, reliability, execution time, cost, regression, version comparison), Improvement Center (open items, pipeline, full records, round improvement tasks linked to issues) and Audit & Governance (provenance, risk/TAVA gates, human approval, production changes, audit trail).
- V1.1 round results also include `round_info`, `issues`, `improvement_tasks`, `next_round_proposal`, `waiting_for_approval`, `round_history`; round history snapshots persist under `<state-dir>/round_history/` (immutable index + snapshot files).
- `--live` invokes the four real sibling Agent projects sequentially (Global Macro python-core library, Trader Expert `python -m engine analyze`, IDR `python -m idr decide`, TAVA `python -m tava verify`), stores outputs in `<output-dir>/live_artifacts/`, and records `metadata.live_mode` + `metadata.live_integrations`. `history export/backup` create portable JSONL/zip archives; `history import/restore` restore them; `history show --reconstruct` verifies content-hash integrity.
- PostgreSQL production schema: `sql/postgresql_schema.sql` (writer `mamf/postgres_store.py`; sync with `mamf history sync-postgres --dsn ...`); local JSON/JSONL round history remains deterministic default.
- FastAPI backend: `mamf serve` or `uvicorn mamf.api:app`; API-key RBAC roles viewer/operator/approver/admin (`MAMF_API_KEYS` JSON); endpoints cover overview, rounds/result/dashboard, compare, trends, improvements, approvals, registry/agents and `/metrics`.
- React console: `frontend/` (`npm install && npm run build`), served by the API at `/`; interactive Agent Management Console with start round, history/comparison, approvals and all console views.
- Observability/production stack: Prometheus `/metrics`, Grafana provisioning/dashboard, optional OpenTelemetry OTLP export (`OTEL_EXPORTER_OTLP_ENDPOINT`), Docker Compose services postgres/api/frontend/prometheus/grafana.
- Scheduler daemon (`mamf schedule`) and hierarchical multi-manager coordinator (`mamf hierarchy`, `config/hierarchy.yaml`) are implemented.
- Git & version governance: `release-manifest.yaml` + `VERSION` + independent Agent SemVer, Git commit SHA/release metadata in results/snapshots/PostgreSQL (`release_id`, `git_commit_sha`, `release_manifest`), `mamf release check|notes`, `mamf git-audit`, standardized `agents/`, `skills/`, `migrations/`, `docs/`, `.github/workflows/ci.yml` and `release.yml`, PR template/CODEOWNERS. `MAMF_ENFORCE_RELEASE_MANIFEST=1` blocks unapproved version drift.

## Behaviour

1. Never modify the input run package or Agent results.
2. Never fabricate missing inputs; missing data is reported explicitly, never treated as zero.
3. Never execute trades or imply execution; output is recommendation-only.
4. Never let an attractiveness/decision/evaluation score override a Risk veto or TAVA release gate.
5. Never accept an output with a hard policy violation (schema/identity/evidence/broker/self-modification/critical data/risk-veto ignored) regardless of score.
6. Reuse accepted outputs via idempotency keys; resume interrupted workflows with the same state directory.
7. Keep event history append-only and hash-chained; audit detects modification or deletion.
8. Require named human approval before improvement deployment; block direct production edits and self-modification.

## Interpretation

Run status:

- `READY_FOR_REVIEW`: all tasks accepted, risk approved, TAVA PASS, no conditions; internal status ready for human approval. `publication_allowed` is true only when TAVA overall release verdict is PASS, no blockers/conflicts exist and `human_approval.approved` is recorded; otherwise `release_status=INTERNAL_REVIEW_ONLY`.
- `CONDITIONAL`: accepted with conditions; internal review only (`review_allowed=true`), publication as an approved recommendation is not permitted (`release_status=INTERNAL_REVIEW_ONLY`, `publication_allowed=false`).
- `BLOCKED`: critical data, invalid/rejected/failed task, TAVA FAIL/unavailable, missing final decision or governance violation; publication blocked.
- `VETOED`: Risk veto or hard breach wins; publication blocked.
- `INCOMPLETE`: stopped for restart simulation; rerun to resume.

Task status: `PENDING`, `ASSIGNED`, `RUNNING`, `REVIEWING` (transient), then `ACCEPTED`, `REJECTED`, `FAILED`, `TIMED_OUT`, `BLOCKED`.

Evaluation verdict: `ACCEPTED` (>= 85, no conditions), `CONDITIONAL` (>= 70 or conditions), `REJECTED` (< 70 or hard violation).

Cross-Agent governance outputs: `conflicts` (e.g., `UPSTREAM_BLOCKER_IGNORED`, `TAVA_FAIL_WITH_ACTIONABLE_DECISION`, `TAVA_PASS_WITH_STALE_OR_CONDITIONAL_EVALUATION`), `publication_allowed`/`review_allowed`/`release_status`/`publication_block_reasons`, `quality_scorecards` separating `execution_acceptance_score`, `domain_quality_score` and `governance_verdict`, and TAVA verification `dimensions` + `overall_release_verdict`.

Improvement outcome: `DEPLOYED` (named human approval + passing benchmark/regression/shadow), `PENDING_APPROVAL`, `REJECTED` (regression/shadow/benchmark), `BLOCKED` (governance violation).
