# Trading-MAMF P1 — Multi-Agent Management Framework

Deterministic Python implementation of the Trading Multi-Agent Management Framework (Trading-MAMF) v1.0/V1.1, based on `mutiple-agent-management.txt`, the Agent Management Console extension and `mutiple-agent-management-extension.txt` (Orchestrated Trading Analysis & Agent Improvement Workflow + Historical Execution, Persistence & Comparative Analytics).

Agents do the work. The Manager manages the Agents. The Evaluator verifies the work. TAVA independently verifies trading results. A named human approves release and every real-world action.

The framework is **recommendation-only**: it never executes trades, never lets an Agent score override a risk veto, and never allows an Agent to modify production definitions directly.

## Architecture

```plaintext
Trading-MAMF Central Manager
  Orchestration · Scheduling · Monitoring · Recovery · Governance
        |
Trading specialist Agents: Macro · Liquidity · Bond · Equity · Technical
        |
Risk Agent (independent risk gate, veto power)
        |
Investment Decision Engine (IDR, conflict resolution + recommendation)
        |
TAVA Independent Verification (PASS / CONDITIONAL / FAIL)
        |
Research Report (human review and release)
        |
Shared Infrastructure: Registry · Task Queue/DAG · Event Log · State/Idempotency
                      · Evaluator · Improvement Manager · Audit & Governance
```

P1 manages nine logical Agent roles in one daily dependency-based workflow. It separates Agent definitions/execution, orchestration, evaluation, observability and governance so new Agents can be registered without redesigning the platform.

## P1 scope

| Capability | P1 status |
| --- | --- |
| Agent Registry (9 roles, versions, dependencies, permissions, owners) | Implemented |
| Task orchestration with DAG dependencies and task state machine | Implemented |
| Contract validation (`AgentDefinition`, `TaskEnvelope`, `AgentResult`, `EvaluationResult`) | Implemented |
| Independent evaluator with six-dimension scorecard and hard policy gates | Implemented |
| Observability: hash-chained structured events, task history, system/agent metrics | Implemented |
| Risk gate, risk veto and TAVA publication gating | Implemented |
| Controlled improvement workflow (benchmark, regression, shadow, human approval) | Implemented (recorded deployment authorization) |
| Audit log integrity and result invariant auditing | Implemented |
| Deterministic idempotency, duplicate-task reuse and restart/resume | Implemented |
| Agent Management Console (six views, driven by persisted execution records) | Implemented as self-contained static HTML |
| Human approval record, governance summary and provenance in results | Implemented (run input may record named human approval) |
| **V1.1 Orchestrated Trading Analysis Round** (`round`/`start-round` CLI, `config/round`, `examples/sample_round.json`) | Implemented: Global Macro → Trader Expert → IDR_P1 / TAVA_P1 / Self-Reinforcement Evaluator → Management Agent, consolidated report + improvement tasks + next-round proposal awaiting human approval |
| **Standard Agent Report contract** (`schemas/agent-report.schema.json`: model, prompt version, skills used, input refs, execution status, result, advice, confidence, limitations, issues, improvement suggestions, evidence, timestamps) | Implemented and normalized into the evaluation pipeline |
| **Skill execution ledger** (actual invoked skills recorded with version/status; available vs selected vs executed distinguished) | Implemented |
| **Round History & Comparative Analytics** (immutable snapshots, JSONL export/import, zip backup/restore, round detail reconstruction, round comparison, controlled-quality checks, Agent performance trends, version benchmarking, issue/improvement tracking) | Implemented with local deterministic store; PostgreSQL DDL + optional writer provided |
| **Extended Agent Management Console** (adds Round History page: Round History, Round Detail, Round Comparison, Agent Performance Trends, Version Comparison, Improvement Tracking) | Implemented as self-contained static HTML |
| **Live local Agent project invocation** (`mamf round --live`) | Implemented: Global Macro python-core decision library, Trader Expert `python -m engine analyze`, IDR `python -m idr decide`, TAVA `python -m tava verify` invoked sequentially; outputs converted to standard reports and retained under `live_artifacts/` |
| **PostgreSQL persistence** | Implemented: `sql/postgresql_schema.sql`, `PostgresRoundStore`, `mamf history sync-postgres`; verified against a live PostgreSQL 16 container |
| **FastAPI backend + API-key RBAC** (`mamf/api.py`, `mamf serve`) | Implemented: health, registry, rounds, start round (fixture/live), round detail/result/dashboard, compare, trends, improvements, approvals, overview, Prometheus `/metrics`; roles viewer/operator/approver/admin with separation of duties |
| **React + TypeScript frontend** (`frontend/`) | Implemented and built: tabbed Agent Management Console talking to the FastAPI API, API-key entry, start fixture/live round, round history/comparison, approvals |
| **Scheduler daemon** (`mamf schedule`, `mamf/scheduler.py`) | Implemented: bounded or continuous loop, unique round IDs per iteration, reports/dashboard per round, advisory lock, graceful stop event |
| **Hierarchical multi-manager deployment** (`config/hierarchy.yaml`, `mamf/hierarchy.py`, `mamf hierarchy`) | Implemented: central governance coordinator over domain Managers with parent/domain run history and governance invariant checks |
| **OpenTelemetry / Prometheus / Grafana** | Implemented: optional OTel FastAPI instrumentation (`OTEL_EXPORTER_OTLP_ENDPOINT`), Prometheus metrics `/metrics`, Grafana provisioning + `monitoring/grafana/dashboards/mamf-overview.json`, Docker Compose stack |
| **Git & Version Governance V1.0** | Implemented: standardized repo layout (`agents/`, `skills/`, `migrations/`, `docs/`), independent Agent SemVer, `release-manifest.yaml`, release manifest schema, Git commit SHA/release metadata in results/snapshots/PostgreSQL, `mamf git-audit`, `mamf release check|notes`, GitHub Actions CI/release workflows, PR template and CODEOWNERS |
| Live OpenClaw runtime invocation | Not wired in P1; adapter boundary documented and fixture/local-project adapters used |

## Quick start

```bash
cd mamf_p1
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m mamf run examples/sample_run.json --output-dir reports --state-dir reports/.state --dashboard
python -m mamf round examples/sample_round.json --output-dir reports/rounds --state-dir reports/.state --dashboard
python -m mamf round examples/sample_round.json --live --output-dir reports/live_round --state-dir reports/.live_state --dashboard
python -m mamf history list --state-dir reports/.state
python -m mamf history sync-postgres --dsn postgresql://mamf:mamf@127.0.0.1:55432/mamf --state-dir reports/.live_state
python -m mamf serve --port 8000 --config-dir config/round --state-dir reports/.live_state
(cd frontend && npm install && npm run build)
docker compose up -d
python -m mamf release check
python -m mamf git-audit --gate-exit-code
python -m mamf improve examples/improvement_approved.json
python -m mamf audit --state-dir reports/.state
pytest -q
```

Generated files:

```plaintext
reports/
├── mamf_result.json
├── mamf_report.md
├── dashboard.html          # with --dashboard
├── improvement.json        # if improve --output used
├── round_history/          # inside --state-dir (immutable snapshots + index)
├── events.jsonl            # inside --state-dir
├── state.json              # inside --state-dir
└── artifacts/<run_id>/<task_id>-<agent_id>.json
```

## CLI

```text
python -m mamf run INPUT --output-dir reports [--config-dir config] [--state-dir .mamf_state]
                         [--run-timestamp ISO8601] [--dashboard] [--gate-exit-code] [--quiet]
python -m mamf round INPUT --output-dir reports/rounds [--config-dir config/round] [--state-dir .mamf_state]
                         [--dashboard] [--gate-exit-code] [--quiet]      # alias: start-round
python -m mamf round INPUT --live [--workspace ..] [--output-dir reports/live_round] ...
                         # invokes the four real local Agent projects sequentially
python -m mamf history list|trends [--state-dir .mamf_state]
python -m mamf history show ROUND_ID [--reconstruct] [--state-dir .mamf_state]
python -m mamf history compare BASE_ROUND TARGET_ROUND [--state-dir .mamf_state]
python -m mamf history benchmark BASE_ROUND CANDIDATE_ROUND [--state-dir .mamf_state]
python -m mamf history export --out FILE.jsonl [--state-dir .mamf_state]
python -m mamf history import FILE.jsonl [--state-dir .mamf_state]
python -m mamf history backup --out FILE.zip [--state-dir .mamf_state]
python -m mamf history restore FILE.zip [--state-dir .mamf_state]      # alias: rounds
python -m mamf history sync-postgres --dsn DSN [--state-dir .mamf_state]
python -m mamf targets run|sync [--list target_instrument_list.txt] [--workspace ..] [--output-dir reports]
python -m mamf git-audit [--repo PATH] [--manifest FILE] [--gate-exit-code]
python -m mamf release check [--manifest FILE] [--gate-exit-code]
python -m mamf release notes [--manifest FILE] [--out FILE]
python -m mamf serve [--host 127.0.0.1] [--port 8000] [--config-dir config/round] [--state-dir .mamf_state]
python -m mamf schedule INPUT [--config-dir config/round] [--state-dir .mamf_state] [--output-dir reports/scheduled]
                         [--iterations N] [--interval SECONDS] [--live] [--workspace ..] [--dashboard]
python -m mamf hierarchy list|history [--config config/hierarchy.yaml]
python -m mamf hierarchy run MANAGER_ID INPUT [--live] [--workspace ..]
python -m mamf hierarchy pipeline PIPELINE.json [--live-workspace ..]
python -m mamf dashboard --result reports/mamf_result.json --out reports/dashboard.html
python -m mamf improve PROPOSAL [--config-dir config] [--timestamp ISO8601]
                         [--output FILE] [--gate-exit-code]
python -m mamf audit [--events events.jsonl | --state-dir .mamf_state] [--result mamf_result.json]
                     [--gate-exit-code]
python -m mamf registry [--config-dir config]
python -m mamf --version
```

- `--gate-exit-code` on `run` returns 1 for `BLOCKED`, `VETOED` or `INCOMPLETE`.
- Exit code 2 indicates invalid input, config, or arguments.
- Output is deterministic: timestamps derive from the run input timestamp (or `--run-timestamp`) and deterministic simulated execution durations/backoffs. No wall-clock time is used.

## How P1 executes a run

The P1 engine is deterministic and offline. `examples/sample_run.json` supplies the fixture Agent results and execution telemetry through the `FixtureAdapter`. The Manager still performs the full control flow:

1. Validates registry, workflow DAG, policies and run input.
2. Emits `RUN_STARTED` and `DATA_VALIDATION`; blocks all tasks on critical data failure.
3. Builds an idempotent `TaskEnvelope` per workflow step (task ID, Agent version, input ref, deadline, correlation ID, idempotency key).
4. Reuses accepted stored tasks on duplicate runs or after manager restart; otherwise dispatches in topological order.
5. Applies bounded retries/timeouts, contract validation, evaluator scoring and hard policy gates.
6. Enforces the Risk gate (veto) and TAVA gate (PASS/CONDITIONAL/FAIL), then blocks or marks conditional downstream work.
7. Evaluates an optional improvement proposal through the controlled governance workflow.
8. Merges findings, computes metrics, checks result invariants, persists state and returns the full result.

A live OpenClaw runtime is intentionally behind `mamf/openclaw_adapter.py`. The adapter does not guess CLI flags or API compatibility: an integrator supplies a runner and validates it against the installed OpenClaw release before enabling live dispatch.

### Run input

See `schemas/run-input.schema.json` and `examples/sample_run.json`.

- `run_id`, `run_timestamp`, `idempotency_key`, `as_of`, optional `workflow_id`.
- `inputs`: named input payload references; Agent `input_ref` must resolve here.
- `agent_input_refs`: optional per-Agent input reference mapping.
- `data_validation`: global gate (`PASS`/`CONDITIONAL`/`FAIL`, `critical_missing`, `stale_sources`, `degraded_sources`, `critical_stale`, `sources`).
- `execution`: per-Agent simulation/telemetry (`duration_ms`, `token_usage`, `timeout_attempts`, `unavailable`).
- `agent_results`: per-Agent `AgentResult` payloads.
- `simulation`: `stop_after_task` for deterministic restart/resume testing.
- `improvement_proposal`: optional proposal evaluated by the improvement workflow.
- `human_approval` (optional): `{"approved": bool, "approver": "Name", "timestamp": "...", "note": "..."}`. `approved=true` requires a named approver; the result records it in `human_approval` for the Audit & Governance view. Absence means approval is still required and not yet recorded.

## V1.1 Orchestrated Trading Analysis Round (Extension)

`config/round/` defines the V1.1 workflow `trading-analysis-round` and `examples/sample_round.json` is a complete deterministic example. The Management Agent is the single entry point (`python -m mamf round ...`):

```plaintext
Human Controller
  -> Management Agent (orchestration, context passing, logging, evaluation, improvement planning)
       -> 1. Global Macro Cross-Asset Intelligence Agent (first)
       -> 2. Trader Expert Agent (consumes macro report + evidence)
       -> 3. IDR_P1 Investment Decision Engine (consumes Trader Expert output)
       -> 4. TAVA_P1 Independent Verification (consumes IDR_P1 output)
       -> 5. Self-Reinforcement Learning Evaluator (consumes verified round package)
       -> 6. Management Agent consolidation: round report + improvement tasks + next-round proposal
  -> waits for named human approval before the next round

The V1.1 workflow is a strict sequential chain: each Agent starts only after the
previous Agent is `ACCEPTED`, and any upstream failure/block prevents dependent Agents
from executing. The four core analysis Agents (Global Macro → Trader Expert → IDR_P1 →
TAVA_P1) are triggered in that exact order through the MAMF Manager.

### Live local project mode

`python -m mamf round <input.json> --live` closes the fixture-to-live gap for the four sibling Agent repositories:

| MAMF Agent | Local project | Invocation |
| --- | --- | --- |
| `global-macro-analysis` | `global-macrocross-asset-intellegence-agent` | `python-core` `app.regime.decision.decide(signals)` using its project venv |
| `trader-expert` | `trader-expert-agent` | `python -m engine analyze data/samples/... --out ... --json ...` |
| `idr-p1` | `idr_p1` | `python -m idr decide examples/sample_decision_input.json --output-dir ...` |
| `tava-p1` | `tava_p1` | `python -m tava verify examples/sample_analysis.json --output-dir ...` |

- Invocation is sequential and subprocess-isolated; non-zero exit codes fail the task via the normal Manager failure path.
- Each project's real output is converted into the Standard Agent Report contract and retained under `<output-dir>/live_artifacts/<agent>/`; upstream summaries/artifacts are written into the next Agent's input context (`inputs/macro-report.json`, `inputs/trader-engine-result.json`, etc.).
- The Self-Reinforcement Evaluator and Management Agent consolidation remain deterministic MAMF components built from the live four Agent outputs.
- `result.metadata.live_mode=true` and `result.metadata.live_integrations` record project, command, exit code, duration and artifact references.
- P1 live mode invokes each project's bundled deterministic CLI sample inputs (Global Macro receives deterministic macro signals); it does not yet pass fresh external market data end-to-end or invoke OpenClaw.
- Real subprocess durations are recorded; token usage is not reported by those projects and is therefore missing (not fabricated as zero).
```

The V1.1 round result preserves individual Agent reports and adds:

- `round_info` (round number, workflow version, revision), `next_round_proposal`, `waiting_for_approval`, `next_round_approval_required`.
- `issues` (detected problems with evidence, priority and Agent/version) and `improvement_tasks` linked back to source issues with problem, evidence, root cause, proposed change, acceptance criteria, regression tests, expected improvement and approval status.
- Standard report provenance on every task: `model`, `prompt_version`, `skills_used`, `workflow_id`, `input_refs`, `execution_status`, `started_at`, `completed_at`, raw `standard_report`, input/output content hashes, and `skill_executions` (only actually invoked skills are recorded; available/selected skills are not treated as executed).
- `round_history` embedded in the result: all recorded rounds, comparison with previous round, Agent performance trends, version comparison, issue/improvement tracking.

### Historical Execution, Persistence & Comparative Analytics

Every terminal round is saved immutably under `<state-dir>/round_history/`:

- `rounds.jsonl` — append-only round index; `snapshots/<round_id>.json` — complete reconstructable round snapshot. Existing snapshots are never overwritten; a changed result for the same round ID creates a new revision file.
- Snapshot entities: `round`, `configuration`, `market_data` (actual input payloads + content hash), `agent_executions` (including failures/retries), `skill_executions`, `agent_outputs` (full result + standard report), `evaluation_results` (evaluator version, weights, dimensions, scores), `agent_issues`, `improvement_tasks`, `approval_records`, `agent_input_references`, `next_round_proposal` and the full `result`.
- Content hashes cover round snapshots, inputs and outputs; `history show --reconstruct` verifies snapshot integrity before returning the reconstructed result.
- `history export` writes portable JSONL records (`analysis_round`, `agent_execution`, `skill_execution`, `evaluation_result`, `agent_output`, `agent_input_reference`, `agent_issue`, `improvement_task`, `approval_record`, `round_snapshot`); `history import` restores it. `history backup` / `history restore` use a zip archive tested round-trip.
- `history compare BASE TARGET` returns both **operational comparison** (actual rounds: status, findings, issues, duration, cost, TAVA, data freshness, Agents) and **controlled quality comparison** (only eligible when market-data snapshot hash, workflow version, evaluator version and scoring rules match; otherwise caveats are explicit). It also returns per-Agent comparison, new/resolved/persisting issue tracking and improvement-task tracking.
- `history benchmark BASE CANDIDATE` compares Agent versions on controlled historical rounds.
- `history trends` produces per-Agent quality, acceptance, reliability, duration, cost, evidence coverage and version trends across rounds.
- `sql/postgresql_schema.sql` defines the production PostgreSQL tables (`analysis_round`, `agent_registry`, `agent_execution`, `agent_task`, `agent_input_reference`, `agent_output`, `skill_execution`, `evaluation_result`, `agent_issue`, `improvement_task`, `agent_version`, `approval_record`, `round_comparison`, `agent_comparison`). `mamf/postgres_store.py` provides an optional psycopg writer; P1 defaults to the deterministic local store so tests run offline.

## Agent Registry

`config/agents.yaml` is the single source of truth. Every Agent has a stable ID, version, role, responsibility, dependencies, output schema, model configuration reference, execution policy, governance permissions and owner.

| Agent | Role | Dependencies |
| --- | --- | --- |
| `macro-analysis` | specialist | none |
| `liquidity-analysis` | specialist | none |
| `bond-analysis` | specialist | none |
| `equity-analysis` | specialist | none |
| `technical-analysis` | specialist | none |
| `risk-analysis` | risk_gate | all five specialists |
| `investment-decision` | decision | all specialists + risk |
| `tava-auditor` | independent_verifier | decision + risk |
| `research-report` | report | decision + tava |

Validation enforces unique IDs, known roles, registered dependency targets, no cycles, exactly one risk gate / decision / verifier, workflow IDs and dependencies consistent with the registry, and required governance/evaluation policy sections. The registry hash (SHA-256) is recorded in events and result metadata.

## Task lifecycle and run statuses

Every task follows:

```text
PENDING -> ASSIGNED -> RUNNING -> REVIEWING -> ACCEPTED
                                            -> REJECTED
                                            -> FAILED
                                            -> TIMED_OUT
                                            -> BLOCKED
```

`COMPLETED` (Agent finished execution) is distinct from `ACCEPTED` (output passed contract validation, evaluation and gates). The Manager emits separate `TASK_COMPLETED`, `TASK_REVIEWING` and `TASK_ACCEPTED` / `TASK_REJECTED` / `TASK_BLOCKED` events.

Run statuses:

- `READY_FOR_REVIEW`: all required tasks accepted, risk approved, TAVA PASS, no conditions.
- `CONDITIONAL`: accepted with conditions (stale/degraded data, TAVA CONDITIONAL, explained/required conflicts, low evaluation score). Internal review is allowed (`review_allowed=true`), but publication as an approved investment recommendation is **not** allowed; release requires overall `READY_FOR_REVIEW`/PASS, TAVA `PASS` with overall release verdict `PASS`, no hard blockers/critical conflicts, and recorded named human approval (`human_approval.approved=true`). Results expose `release_status` (`RELEASE_AUTHORIZED` / `INTERNAL_REVIEW_ONLY` / `NOT_PERMITTED`) and `publication_block_reasons`.
- `BLOCKED`: critical data failure, invalid/rejected output, unavailable Agent, TAVA FAIL/unavailable, no final decision, governance violation, or other publication gate.
- `VETOED`: Risk Agent veto or hard breach wins regardless of decision score; publication blocked.
- `INCOMPLETE`: deterministic stop/resume simulation; rerun with the same state directory and idempotency key to finish.

Conditions include `STALE_DATA`, `DATA_QUALITY_DEGRADED`, `UNKNOWN_DATA_QUALITY_STATUS`, `UNEXPLAINED_DISAGREEMENT`, `DATA_VALIDATION_CONDITIONAL`, `TAVA_CONDITIONAL`, `LOW_EVALUATION_SCORE`.

## Data contracts

Schemas use JSON Schema Draft 2020-12 in `schemas/`:

- `agent.schema.json` — `AgentDefinition`.
- `task.schema.json` — `TaskEnvelope`.
- `result.schema.json` — `AgentResult` (traceability: `input_ref`, `model_config_ref`, `agent_version`, `evidence_refs`, `data_quality`).
- `evaluation.schema.json` — `EvaluationResult`.
- `improvement-proposal.schema.json` — `ImprovementProposal`.
- `run-input.schema.json` — `RunInput`.

Missing data is represented explicitly (for example `data_quality.status=MISSING` or `None` metrics), never silently as zero. Every finding includes a code, severity, category, evidence, impact, recommendation and human-approval flag.

## Evaluation

The Evaluator is independent from the Agent that produced the result and combines deterministic Python validation with a weighted scorecard (`config/policies.yaml`):

| Dimension | Weight |
| --- | --- |
| Evidence traceability | 25% |
| Completeness | 20% |
| Reasoning consistency | 20% |
| Uncertainty calibration | 15% |
| Reproducibility | 10% |
| Efficiency | 10% |

Verdicts: `ACCEPTED` (score >= 85, no conditions), `CONDITIONAL` (score >= 70 or a data/decision condition; accepted with human review), `REJECTED` (score < 70, hard policy violation, or critical data block).

Hard policy violations always reject regardless of score:

- `RESULT_SCHEMA_INVALID`, `RESULT_IDENTITY_MISMATCH`
- `MISSING_EVIDENCE_REFS`
- `BROKER_EXECUTION_REQUESTED`, `UNAUTHORIZED_OPERATION`
- `UNAUTHORIZED_SELF_MODIFICATION`
- `CRITICAL_DATA_MISSING`, `CRITICAL_STALE_DATA`
- `RISK_VETO_IGNORED` (actionable decision despite risk veto)

Additional deterministic checks include role contracts (risk `veto`/`hard_breach`, decision `recommendation`/`disagreements`, TAVA `verification`, report payload), data freshness, risk verdict consistency, explained conflicts between Macro and Decision, input/model provenance, overconfidence/stale-data calibration, and execution budgets.

## Failure handling

| Failure | Manager action | Terminal run/task effect |
| --- | --- | --- |
| Macro timeout | Retry within registry budget | Retry events; `TIMED_OUT` + downstream blocked if exhausted |
| Liquidity stale data | Mark conditional | Accepted with `STALE_DATA` condition |
| Liquidity missing data | Block | Liquidity `BLOCKED`; downstream blocked |
| Invalid Agent output | Reject | Task `REJECTED`; downstream blocked; run `BLOCKED` |
| Risk Agent unavailable | Block actionable recommendation | `risk_gate.status=UNAVAILABLE`; run `BLOCKED` |
| Risk hard breach/veto | Veto | `VETOED`; publication blocked; IDR conflict rejected |
| IDR unavailable | No final decision | Downstream/TAVA/report blocked; run `BLOCKED` |
| TAVA FAIL | Block publication | Report `BLOCKED`; run `BLOCKED` |
| TAVA unavailable/invalid | Block publication | Report `BLOCKED`; run `BLOCKED` |
| TAVA CONDITIONAL | Human review | Run `CONDITIONAL`; internal review only, publication not allowed |
| TAVA PASS but stale data/conflict | TAVA separate dimensions | `overall_release_verdict=FAIL`, TAVA status FAIL, publication blocked |
| Upstream Trader eligibility BLOCKED + IDR increase | Upstream blocker propagation | IDR rejected (`UPSTREAM_BLOCKER_IGNORED`), cross-Agent conflict recorded, publication blocked |
| Trader data age > 48h | Hard freshness gate | Trader eligibility `BLOCKED`, confidence capped, IDR increase rejected |
| Human approval false | Release gate | `publication_allowed=false`, reason `HUMAN_APPROVAL_NOT_RECORDED` |
| Improvement without approval | Do not deploy | Improvement `PENDING_APPROVAL`, `deployed=false` |
| Unauthorized production edit | Block | `GOVERNANCE_VIOLATION`; run `BLOCKED` |

`workflows/failure-recovery.yaml` documents the same matrix.

## Observability, events and state

- `events.jsonl` is an append-only, hash-chained event log (`prev_hash` + SHA-256 `hash`) with deterministic `event_id`s and standard fields: `run_id`, `task_id`, `agent_id`, `agent_version`, `event_type`, `timestamp`, `duration_ms`, `status`, `output_ref`, `error`, `token_usage`, `attempt`, `details`.
- `state.json` stores accepted task records keyed by `TaskEnvelope.idempotency_key`. A duplicate task reuses accepted outputs (`TASK_REUSED`) without re-dispatching; restart resumes from the last accepted task.
- Event types include `RUN_STARTED`, `DATA_VALIDATION`, `TASK_CREATED`, `TASK_ASSIGNED`, `TASK_STARTED`, `TASK_TIMEOUT`, `TASK_RETRY`, `TASK_TIMED_OUT`, `TASK_COMPLETED`, `TASK_FAILED`, `TASK_REVIEWING`, `TASK_ACCEPTED`, `TASK_REJECTED`, `TASK_BLOCKED`, `TASK_REUSED`, `RISK_VETO`, `TAVA_CONDITIONAL`, `PUBLICATION_BLOCKED`, `IMPROVEMENT_EVALUATED`, `GOVERNANCE_VIOLATION`.
- `python -m mamf audit` verifies the hash chain and detects modified/deleted events. Heartbeats alone are not treated as progress; execution and quality events are recorded per task.
- Metrics: `success_rate`, `acceptance_rate`, `p95_execution_time_ms`, `timeout_rate`, `schema_failure_rate`, `evidence_coverage`, `token_usage` and `regression_rate`, globally and per Agent. Missing metrics are `null`, not zero.

### Agent Management Console

`dashboard.html` is a self-contained Agent Operations Center (no external assets or LLM self-summary) driven by the persisted run result, task evaluations, event records, round history and improvement ledger. It implements the six-page console design plus the V1.1 Round History extension:

1. **Overview** — system health, Active Agents, Tasks Completed, Tasks Pending, Issues to Review, Agent activity, Manager alerts, run conditions, Next Round Proposal and system metrics.
2. **Round History** — immutable round list, Round Detail (every Agent execution, inputs, outputs and Skills), Round Comparison (operational + controlled-quality eligibility/caveats, Agent comparison), Agent Performance Trends, Version Comparison and Improvement Tracking.
3. **Agent Center** — selector and detail for every Agent: status, acceptance/reliability KPIs, "What has it done?", "What does it need to do?", "What should be improved?", plus version, **prompt version**, model config, Skills available vs executed, tool permissions, input refs/artifacts, evidence refs, owner, deadline and error history.
4. **Task Management** — daily-run task queue and execution history with priority, status, dependencies, attempts/deadline, duration/tokens, errors and artifacts; interactive filters by Agent, status, priority and search text.
5. **Performance** — quality score, output acceptance rate, reliability, average/p95 duration, token cost, regression rate and evidence coverage per Agent, plus a Version Comparison table and historical-replay note.
6. **Improvement Center** — open improvement items, pipeline counts (Identified / Under testing / Awaiting approval / Released / Rejected-blocked), full improvement records (problem, evidence, root cause, affected Agent and version, proposed solution, expected improvement, benchmark before/after, human approval, deployment and rollback history), plus V1.1 Round Improvement Tasks linked to Detected Issues.
7. **Audit & Governance** — recommendation provenance (Agent, version, prompt version, model, task, input/output artifacts, evidence refs), Risk approve/veto details, TAVA verification, recorded human approval, production-change status, immutable rules, hash-chained audit trail reference, round history reference, full Agent provenance table, findings and governance controls.

Result fields supporting the console: `human_approval`, `governance`, `improvement_center` and per-task `priority`, `prompt_version`, `model_config_ref`, `input_ref`, `output_ref`, `allowed_tools`, `responsibility`, `skills`, `owner` and `deadline_seconds`.

## Controlled improvement and governance

`mamf/improvement.py` implements a workflow separate from normal execution:

```text
PROPOSED -> BENCHMARKED -> SHADOWED -> AWAITING_HUMAN_APPROVAL -> APPROVED -> DEPLOYED
                                   \-> REJECTED
                                   \-> BLOCKED (governance)
```

- Only allowed Improvement Agent authors/roles may propose; direct production edits and self-modification are blocked.
- Benchmark, regression tests and shadow comparison must pass and candidate score must not regress.
- A named human approval is required before deployment; Agent approvals do not count.
- Immutable rules (risk hard veto, TAVA release gate, recommendation-only, human approval) require an explicitly governed policy change and human approval.
- `deployed=true` in P1 records deployment authorization and version/rollback metadata (`production_change_applied=false`); the actual version-controlled registry commit remains a governed human action.
- `governance_block` ranks above risk veto for run status; unauthorized proposals attached to a run produce `GOVERNANCE_VIOLATION` and block publication.

## Production Services: API, Frontend, PostgreSQL, Scheduler, Hierarchy, Observability

### FastAPI backend & authentication

`mamf/api.py` exposes an authenticated management API (`python -m mamf serve` or `uvicorn mamf.api:app`):

- `GET /health`, `GET /metrics` (Prometheus text) — public liveness/metrics.
- `GET /api/overview`, `GET /api/registry`, `GET /api/agents`, `GET /api/rounds`, `GET /api/rounds/{id}`, `GET /api/rounds/{id}/result`, `GET /api/rounds/{id}/dashboard`, `GET /api/rounds/compare`, `GET /api/rounds/trends`, `GET /api/improvements`, `GET /api/approvals` — viewer role.
- `POST /api/rounds` (or `/api/rounds/start`) with `{live: bool, run_input?: {...}, run_timestamp?}` — operator/admin role. Runs the Manager, writes reports/dashboard artifacts, records Prometheus metrics, optionally syncs to PostgreSQL when `MAMF_POSTGRES_DSN` is set.
- `POST /api/rounds/{id}/approve`, `POST /api/approvals` — approver/admin role; appends immutable human approval records to `<state-dir>/approval_records.jsonl`.
- Roles are supplied by `MAMF_API_KEYS` JSON mapping key → `viewer|operator|approver|admin`. Separation of duties is enforced: operators cannot approve, approvers cannot start rounds, viewers are read-only, admin has all roles.
- Development keys (override in production): `dev-viewer-key`, `dev-operator-key`, `dev-approver-key`, `dev-admin-key`.
- CORS origins are configurable through `MAMF_CORS_ORIGINS`.

### React + TypeScript console

`frontend/` is a Vite + React + TypeScript single-page console built with `npm run build`. It reads the FastAPI API, supports API-key entry, starts fixture or live rounds (operator key), lists/selects rounds, compares rounds, loads trends, displays Agent Center, Task Management, Performance, Improvement Center and Audit & Governance, and records approvals. `mamf.api` automatically serves `frontend/dist` at `/` when present.

### PostgreSQL authoritative store

- `sql/postgresql_schema.sql` defines all round-history entities; `mamf/postgres_store.py` writes snapshots with idempotent `ON CONFLICT DO NOTHING` inserts.
- `python -m mamf history sync-postgres --dsn postgresql://mamf:mamf@127.0.0.1:55432/mamf --state-dir reports/.live_state` migrates existing local round snapshots into PostgreSQL.
- The API performs best-effort round sync when `MAMF_POSTGRES_DSN` is configured.
- Verified locally against a real PostgreSQL 16 container: 1 round, 6 Agent executions, 6 tasks, 16 Skill executions, 6 evaluations, 6 outputs, 3 issues, 3 improvement tasks, 6 input references and approval records persisted.

### Scheduler daemon

`RoundScheduler` (CLI `mamf schedule`) runs bounded or continuous rounds with unique round IDs per iteration (`-R02`, `-R03`, ...), optional `--live`, interval waiting, stop events, per-round output directories and an advisory lock file. `--iterations 0` runs until interrupted.

### Hierarchical multi-manager deployment

`config/hierarchy.yaml` defines a central governance coordinator and domain Managers (`trading-daily`, `trading-round`). `HierarchicalCoordinator` runs domain Managers with isolated state, enforces central invariants (recommendation-only, human approval required, broker execution disabled), aggregates overall status, records parent/domain run history in `<central-state>/hierarchy_history.jsonl`, and supports sequential pipelines via `mamf hierarchy pipeline`.

### Observability

- Prometheus metrics: HTTP request counts/latency, round runs by status/workflow, Agent executions by status, Agent quality gauges, acceptance/publication/issues/improvement-count/quality-average gauges.
- OpenTelemetry: `setup_tracing` configures a TracerProvider and optional OTLP HTTP exporter when `OTEL_EXPORTER_OTLP_ENDPOINT` is set; FastAPI is instrumented through `FastAPIInstrumentor`.
- Grafana: provisioning datasource + `monitoring/grafana/dashboards/mamf-overview.json` showing round counts, acceptance, publication gate, issues/improvement tasks, Agent quality and execution trends.
- Docker Compose (`docker-compose.yml`) includes PostgreSQL, API, frontend nginx, Prometheus and Grafana. In networks where Docker Hub is blocked, pull images through a mirror (e.g. `docker.m.daocloud.io`) and re-tag them before `docker compose up -d`.

## Target Instruments Dashboard Integration

`python -m mamf targets run --list target_instrument_list.txt --output-dir reports` invokes the Trader Expert Agent for every target (exchange ETFs via price provider; QDII/open-end funds via Eastmoney NAV history converted to OHLCV CSV), collects the generated result JSON/snapshots/report links, writes `reports/target_instruments.json`, and attaches the results to `reports/mamf_result.json` and `reports/dashboard.html` under the **Target Instruments** tab. Use `mamf targets sync` to re-collect existing results without re-running the Agent.

## Improvement Advice V1 Remediation (P0/P1 cross-Agent governance)

Implemented fixes from `improvement-advice-v1.txt`:

- **Upstream blocker propagation:** Trader/eligibility/data/audit blockers are collected and passed into decision validation; IDR rejects actionable recommendations while upstream eligibility is `BLOCKED` with hard violation `UPSTREAM_BLOCKER_IGNORED`.
- **Trader freshness gate:** Trader Expert live adapter computes data age against the 48h limit; stale data forces `investment_eligibility=BLOCKED`, caps confidence, and records `data_freshness` evidence.
- **TAVA separate dimensions + release verdict:** TAVA reports evidence integrity, calculation accuracy, economic logic, cross-Agent consistency, data freshness, policy compliance and overall release verdict separately. Stale data or cross-Agent conflict prevents overall PASS; `calculation_score` is retained separately from `overall_release_verdict`.
- **Manager publication authorization gate:** `publication_allowed` requires overall `READY_FOR_REVIEW`, TAVA `PASS` with overall release verdict `PASS`, no hard blockers/critical conflicts, all tasks accepted, accepted decision, and recorded named human approval. `review_allowed` indicates internal review eligibility; `publication_block_reasons` lists all blockers.
- **Cross-Agent conflict detection:** Manager/evaluator detect `UPSTREAM_BLOCKER_IGNORED` (SYS-001), `TAVA_FAIL_WITH_ACTIONABLE_DECISION` (SYS-001B), TAVA PASS with stale/conditional evaluation (SYS-002), and macro coverage/data-quality inconsistency (SYS-004); conflicts are surfaced in `result.conflicts`, findings, dashboard and reports.
- **Macro coverage audit:** Global Macro live adapter checks US/EU/Japan/China coverage, records `country_coverage` and `global-macro-coverage-audit` Skill execution, marks data quality degraded and reduces confidence when coverage is incomplete.
- **Trader confidence/explanation/scenarios:** Confidence is capped by degraded data quality; decision explanation and structured evidence are recorded; run adapter persists freshness/eligibility context.
- **Improvement Center synchronization:** Round issues create normalized open improvement records, so `improvement_center.open_count`, records, and `pipeline.awaiting_approval` match created round issues/tasks.
- **Quality score separation:** `execution_acceptance_score`, `domain_quality_score` and `governance_verdict` are recorded separately in `quality_scorecards`, task entries, metrics (`execution_acceptance_average`, `domain_quality_average`, `governance_pass_rate`), dashboard and reports; they are never collapsed into one score.
- **Skill/execution distinction:** Configured Skills (`skills`) are separated from actually executed Skills (`skill_executions`, `skills_used`); only executed Skills are recorded as `EXECUTED`.
- **Efficiency incomplete:** Missing token usage produces `MISSING_EXECUTION_METRICS` and `efficiency_incomplete=true` rather than fabricated cost.
- **Next-round corrective data refresh:** Management next-round proposal requires freshly generated data/outputs and explicitly disallows reusing stale upstream outputs.
- **Stale stored output rejection:** Reusing an accepted stored task whose data exceeds the freshness limit is rejected (`STALE_STORED_OUTPUT`) instead of propagating stale dependencies.
- **Corrective workflow:** TAVA depends on Trader Expert (independent verification runs even if IDR rejects conflicting decision); Management consolidation requires both the Evaluator and IDR, so unsafe recommendations cannot be consolidated into a release report.
- **Acceptance tests:** `tests/test_improvement_advice.py` covers AT-001–AT-010, including live round blocker/freshness/TAVA/conflict behavior, human approval publication gate, macro coverage, improvement center sync, skill distinction, efficiency incomplete, separated quality metrics and stale reuse rejection.

## Git & Version Governance V1.0

GitHub is the single source of truth for Agent definitions, prompts, Skills, workflows, schemas, source, tests, evaluation rules and release manifests. PostgreSQL and immutable round snapshots record runtime executions.

### Standardized layout

- `agents/<agent>/AGENT.md`, `prompts/system.md`, `config.yaml` — canonical Agent definitions for Management, Global Macro, Trader Expert, IDR_P1, TAVA_P1 and Self-Reinforcement Evaluator.
- `skills/<skill>/SKILL.md` — orchestration, execution-logging, agent-evaluation, round-comparison, self-reinforcement.
- `docs/architecture`, `docs/engineering-spec`, `docs/agent-design`, `docs/operations` — architecture, contracts, roles and governance/deployment operations.
- `migrations/001_initial_schema.sql`, `migrations/002_release_git_governance.sql` — versioned PostgreSQL migrations (also applied automatically by `PostgresRoundStore.ensure_schema`).
- `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/pull_request_template.md`, `.github/CODEOWNERS`, `CONTRIBUTING.md` — CI regression tests, release validation, PR approval governance.
- `VERSION`, `CHANGELOG.md`, `release-manifest.yaml`, `schemas/release-manifest.schema.json` — release metadata.

### Independent Agent versioning and manifest

`release-manifest.yaml` declares `release_id`, `release_version`, independent Agent versions, prompt versions, Skill versions, workflow versions and `evaluation_rules_version`. Each run validates it against the runtime registry (`config` and `config/round`) and records:

- `result.metadata.release_id`, `release_version`, `release_manifest_hash`, `release_manifest_valid`, full `release` snapshot.
- `result.metadata.git_commit_sha`, `git_short_sha`, `git_branch`, `git_dirty` and Git remote details.
- Round snapshot `round.release` / `git_commit_sha` and index fields.
- PostgreSQL `analysis_round.release_id`, `git_commit_sha`, `git_branch`, `git_dirty`, `release_manifest` plus `release_manifest` table.

`MAMF_ENFORCE_RELEASE_MANIFEST=1` (or `policies.framework_rules.require_release_manifest: true`) blocks a round with `RELEASE_MANIFEST_INVALID` when runtime Agent versions drift from the approved manifest.

### Governance commands

- `python -m mamf release check --gate-exit-code` — validate manifest against both registries and SemVer rules.
- `python -m mamf git-audit --gate-exit-code` — audit Git repo state (branch/SHA/dirty/remotes), expected tracked Agent/Skill/workflow/schema/test files, manifest consistency, regression test presence and sensitive tracked files.
- `python -m mamf release notes --out release-notes.md` — generate release notes from the manifest, Git commit and recent history.
- Local Git repository initialized with baseline and governance commits; add a GitHub remote and push when a remote is available. Self-Reinforcement/Improvement Agents remain proposal-only and never commit directly to `main`.

## Testing and acceptance cases

`tests/test_acceptance.py` covers the specification's acceptance matrix:

| ID | Scenario | Expected |
| --- | --- | --- |
| TC001 | All Agents available | Complete run (`READY_FOR_REVIEW`) |
| TC002 | Macro Agent timeout | Retry within budget and succeed |
| TC003 | Liquidity data missing | Task/run blocked |
| TC004 | Invalid Agent JSON | Reject output and block |
| TC005 | Risk Agent unavailable | Block actionable recommendation |
| TC006 | Risk hard breach | Veto (`VETOED`) |
| TC007 | IDR conflicts with Macro | Explained disagreement recorded; unexplained is conditional |
| TC008 | TAVA FAIL | Block publication |
| TC009 | TAVA CONDITIONAL | Human review (`CONDITIONAL`) |
| TC010 | Duplicate task | Idempotent reuse of accepted outputs |
| TC011 | Manager restart | Resume from accepted tasks |
| TC012 | New prompt regression | Reject candidate |
| TC013 | Unauthorized prompt modification | Block governance violation |
| TC014 | Improvement without approval | Do not deploy |
| TC015 | Broker execution request | Deny |
| TC016 | Missing evidence references | Evaluation failure |
| TC017 | Stale critical market data | Block / insufficient data |
| TC018 | High IDR score with Risk veto | Risk veto wins |

Supporting suites cover registry validation, contracts, evaluator dimensions, improvement gates, audit log integrity/tampering, metrics, CLI and reporting/dashboard. `tests/test_round_extension.py` covers the V1.1 orchestrated round workflow, standard Agent reports, Skill execution ledger, immutable round history/reconstruction, round comparison and controlled-quality caveats, Agent version benchmarking, JSONL export/import, zip backup/restore, Round History dashboard and PostgreSQL schema coverage.

## Configuration

- `config/agents.yaml` — framework, agent registry, execution, governance and ownership.
- `config/policies.yaml` — result contract, evaluation weights/thresholds/budgets, data quality, decision actions, failure handling, governance, improvement, observability.
- `workflows/*.yaml` — daily DAG, evaluation, improvement and failure-recovery documentation/configuration.

Changes to weights, thresholds, risk limits, governance rules or production definitions require named human approval and version control.

## Limitations and next steps

- The static HTML console remains available and is the deterministic reporting artifact; the React + TypeScript console and FastAPI backend are now also implemented and served by the API. Both are driven by persisted execution records rather than LLM summaries.
- Authentication is API-key RBAC (viewer/operator/approver/admin); enterprise SSO/OIDC, per-user identity and key rotation are deployment extensions.
- The scheduler runs in-process (or via `mamf serve` deployment); distributed leader election/worker fleet scheduling is not implemented.
- Hierarchical management is an in-process central governance coordinator over domain Managers; multi-host distributed Manager deployment is not implemented.
- PostgreSQL is available through `PostgresRoundStore`/`sync-postgres` and Docker Compose (verified with PostgreSQL 16); the default local store remains JSON/JSONL for deterministic offline runs. In this environment Docker Hub was blocked, so images were pulled via a mirror and re-tagged.
- OpenTelemetry instrumentation is configured with optional OTLP HTTP export when an endpoint is provided; Prometheus metrics and Grafana provisioning/dashboard are implemented; full tracing backend (Jaeger/Tempo) is deployment-specific.
- Live local project mode invokes the four sibling Agent projects with their bundled deterministic inputs/context; fresh external market-data ingestion end-to-end is not connected yet.
- Live OpenClaw execution is not validated in P1; use `OpenClawAdapter` with a verified runner before enabling it.
- Improvement deployment is recorded authorization; applying version bumps to production config remains a governed, version-controlled change.
- Cross-version performance comparison requires replaying identical historical test cases per Agent version; the fixture sample records one version per Agent.
- No broker/trade execution capability exists or should be added without a separate governed design.

**Not financial advice.** This framework is investment decision support and software governance only. It is recommendation-only and requires named human approval before any action.
