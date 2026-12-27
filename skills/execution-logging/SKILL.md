---
name: execution-logging
description: Record hash-chained execution events, task states, Skill executions, input/output hashes and immutable round snapshots.
version: "1.0.0"
---

# Execution Logging

- Event log: `<state-dir>/events.jsonl` (append-only, SHA-256 chained).
- Round history: `<state-dir>/round_history/rounds.jsonl` + immutable snapshots.
- Records every Agent execution including failures, retries, Skills actually invoked, artifacts and human approvals.
- Only actually invoked Skills are recorded as `EXECUTED`.
