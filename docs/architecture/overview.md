# Architecture Overview

Trading-MAMF is a deterministic, governed multi-Agent platform.

- **Manager** (`mamf/manager.py`, `mamf/orchestrator.py`): registry, DAG scheduling, task state machine, retries, idempotency, risk/TAVA gates.
- **Agents**: independent definitions in `agents/` and runtime registry in `config/` / `config/round/`.
- **Evaluator**: independent six-dimension scorecard and hard policy gates (`mamf/evaluator.py`, `mamf/validator.py`).
- **Improvement**: proposal-only lifecycle, benchmark/regression/shadow/human approval (`mamf/improvement.py`).
- **History & Analytics**: immutable round snapshots, comparison, trends, version benchmarking (`mamf/round_store.py`, `mamf/comparison.py`).
- **Git & Version Governance**: release manifest, independent Agent SemVer, Git SHA tracking, repository audit (`mamf/git_governance.py`, `release-manifest.yaml`).
- **Interfaces**: CLI (`mamf`), FastAPI (`mamf/api.py`), React console (`frontend/`), static dashboard.
- **Infrastructure**: PostgreSQL (`sql/`, `migrations/`), Prometheus/Grafana/OpenTelemetry, Docker Compose.

GitHub stores Agent definitions, prompts, Skills, workflows, code, schemas, tests and release manifests.
PostgreSQL and immutable round snapshots store what Agents actually did during each execution.
