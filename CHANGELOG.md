# Changelog

All notable changes to Trading-MAMF are documented here.
The project uses independent Agent Semantic Versioning plus the release manifest
(`release-manifest.yaml`) and overall release version (`VERSION`).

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
