# Contributing to Trading-MAMF

1. Branch from `main`: `git switch -c feature/<agent>-<change>`.
2. Keep changes scoped to one Agent/task; update Agent definitions/prompts/Skills, config, tests, `release-manifest.yaml`, `VERSION` and `CHANGELOG.md` as needed.
3. Run local gates:
   - `python -m mamf git-audit --gate-exit-code`
   - `python -m mamf release check`
   - `pytest -q`
   - `cd frontend && npm run build`
4. Commit using Conventional Commits, e.g. `feat(trader-expert): add scenario invalidation criteria`.
5. Push and open a Pull Request; include test evidence, release impact and rollback plan.
6. Do not commit secrets, runtime state, execution logs, generated reports, node_modules or dist.
7. Self-Reinforcement/Improvement Agents are proposal-only and must never merge or deploy without named human approval.
