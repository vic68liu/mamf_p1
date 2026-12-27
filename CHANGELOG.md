# Changelog

All notable changes to Trading-MAMF are documented here.
The project uses independent Agent Semantic Versioning plus the release manifest
(`release-manifest.yaml`) and overall release version (`VERSION`).

## [Unreleased]

### Fixed (Improvement Advice V1 / cross-Agent governance)
- Upstream eligibility blocker propagation into IDR validation (`UPSTREAM_BLOCKER_IGNORED`).
- Trader hard data-freshness gate, confidence cap and eligibility block for stale data.
- TAVA separate verification dimensions and overall release verdict; stale/conflict cannot be overall PASS.
- Publication authorization requires overall READY/PASS, TAVA PASS, no critical conflicts/blockers and recorded human approval; CONDITIONAL is internal review only.
- Cross-Agent conflict detection (SYS-001, SYS-001B, SYS-002, SYS-004), macro country coverage audit, Improvement Center synchronization, separated execution/domain/governance quality scores, configured vs executed Skills distinction, efficiency-incomplete flag, corrective next-round data refresh, stale stored output rejection.
- Added AT-001–AT-010 acceptance tests.

## [1.1.0] — 2026-12-27

### Added
- Trading-MAMF V1.1 orchestrated trading analysis round: Global Macro → Trader Expert →
  IDR_P1 → TAVA_P1 → Self-Reinforcement Evaluator → Management Agent (strict sequential).
- Standard Agent Report contract, Skill execution ledger, issues, linked improvement tasks,
  next-round proposal waiting for named human approval.
- Immutable round history, reconstruction, operational/controlled comparison, trends,
  version benchmarking, issue/improvement tracking, JSONL export/import, zip backup/restore.
- Live local Agent project invocation (`--live`) for the four sibling projects.
- FastAPI backend with API-key RBAC, approvals, overview, comparisons, improvements and metrics.
- React + TypeScript console; PostgreSQL persistence and migrations; scheduler daemon;
  hierarchical multi-manager coordinator; Prometheus metrics, OpenTelemetry hooks and Grafana dashboard.
- Git & Version Governance V1.0: release manifest, independent Agent SemVer validation,
  Git commit SHA tracking in rounds/snapshots/PostgreSQL, repository audit CLI, GitHub Actions CI,
  PR template and release governance documentation.

## [1.0.0] — 2026-12-26

### Added
- Deterministic Trading-MAMF P1: nine-Agent registry, DAG orchestration, task state machine,
  contracts, evaluator scorecard, hard policy gates, risk veto, TAVA gate, hash-chained event log,
  audit, controlled improvement workflow, metrics, CLI, reports and Agent Management Console.
