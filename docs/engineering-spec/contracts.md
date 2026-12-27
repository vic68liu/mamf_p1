# Engineering Contracts

- `schemas/agent.schema.json` — AgentDefinition
- `schemas/task.schema.json` — TaskEnvelope
- `schemas/result.schema.json` — AgentResult
- `schemas/agent-report.schema.json` — StandardAgentReport (V1.1)
- `schemas/evaluation.schema.json` — EvaluationResult
- `schemas/improvement-proposal.schema.json` — ImprovementProposal
- `schemas/run-input.schema.json` — RunInput
- `schemas/release-manifest.schema.json` — ReleaseManifest

Contract changes require a schema update, matching tests, release manifest version update and a migration when persistence is affected.
