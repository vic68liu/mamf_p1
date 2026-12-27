---
name: agent-evaluation
description: Independent six-dimension Agent evaluation with deterministic hard policy gates and scorecards.
version: "1.0.0"
---

# Agent Evaluation

- Evaluator: `mamf/evaluator.py`, `mamf/validator.py`.
- Dimensions: evidence traceability, completeness, reasoning consistency, uncertainty calibration, reproducibility, efficiency.
- Hard policy violations always reject regardless of score.
- Evaluator version and scoring rules are captured with every evaluation and round.
