---
name: orchestration
description: Governed MAMF DAG orchestration: dispatch registered Agents in dependency order, enforce the task state machine, idempotency and failure handling.
version: "1.0.0"
---

# Orchestration

- Entry point: `mamf.round` / `mamf round` / `mamf/manager.py`.
- Enforces registry lookup, dependency ordering, retries/timeouts, idempotency and accepted-task reuse.
- Never executes trades or lets an Agent override a hard risk veto or TAVA release gate.
