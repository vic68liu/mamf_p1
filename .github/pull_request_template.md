## Summary

<!-- What changed and why? Link requirements, Agent versions and round IDs. -->

## Agent and Version Impact

- [ ] Agent definitions/prompts/Skills updated (`agents/`, `skills/`)
- [ ] Runtime registry updated (`config/` or `config/round/`)
- [ ] Independent Agent version / prompt version updated where behavior changed
- [ ] `release-manifest.yaml`, `VERSION`, `CHANGELOG.md` updated when needed
- [ ] JSON schemas updated for contract changes
- [ ] PostgreSQL migration added for persistence changes

## Verification Evidence

- [ ] `python -m mamf git-audit --gate-exit-code` passes
- [ ] `python -m mamf release check` passes
- [ ] `pytest -q` passes (including regression/acceptance tests)
- [ ] `cd frontend && npm run build` passes when frontend changes
- [ ] Round comparison/benchmark evidence attached when Agent behavior changes

## Safety and Governance

- [ ] Recommendation-only preserved; no broker execution added
- [ ] Risk hard veto / TAVA release gate / human approval gates intact
- [ ] No secrets, API keys, runtime state, reports or large data committed
- [ ] Self-Reinforcement/Improvement Agent changes are proposal-only and require named human approval
- [ ] Rollback plan / previous release ID documented

## Approval

- Named human approver:
- Approval record / link:
