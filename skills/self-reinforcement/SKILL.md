---
name: self-reinforcement
description: Controlled improvement lifecycle: detect, diagnose, propose, benchmark, shadow, human approve, deploy, monitor and rollback.
version: "1.0.0"
---

# Self-Reinforcement

- Proposal-only: Agents may propose improvements but cannot modify production definitions or approve their own changes.
- Required gates: benchmark, regression tests, shadow non-regression, named human approval.
- Improvement tasks link back to source issues with acceptance criteria, regression tests and approval status.
- Immutable safety rules: risk hard veto, TAVA release gate, recommendation-only, human approval.
