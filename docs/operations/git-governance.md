# Git & Version Governance

GitHub is the single source of truth for Agent definitions, prompts, Skills, workflows, source code, schemas, tests and release manifests. PostgreSQL and immutable round snapshots record what happened at runtime.

## What is versioned in Git

- Agent definitions, prompts, Skills, workflows, JSON schemas, Python source, YAML templates, tests, evaluation rules, release manifests.
- Not versioned: execution logs, runtime state, large market snapshots, secrets, caches, generated reports, node_modules/dist.

## Independent Agent versioning

Each Agent has its own Semantic Version (`MAJOR.MINOR.PATCH`), prompt version and Skill versions in `release-manifest.yaml`:

- `MAJOR`: incompatible contract or behavior change.
- `MINOR`: new capability or Skill.
- `PATCH`: bug fix or small improvement.

Every round captures the release manifest, manifest hash, Git commit SHA, branch and dirty state in result metadata, round snapshot metadata and PostgreSQL `analysis_round` (`release_id`, `git_commit_sha`, `git_branch`, `git_dirty`, `release_manifest`).

## Git workflow

1. Create a working branch (`git switch -c feature/<agent>-<change>`).
2. Update Agent definition/prompts/Skills/config/tests.
3. Update `release-manifest.yaml`, `VERSION` and `CHANGELOG.md` when behavior changes.
4. Run `python -m mamf git-audit --gate-exit-code`, `pytest -q`, and `cd frontend && npm run build`.
5. Commit with Conventional Commits, push branch and open a Pull Request.
6. Merge only after CI passes and required reviewers approve; Self-Reinforcement Agent never commits directly to `main`.
7. Tag releases with the release version in `release-manifest.yaml`.

## Release governance

- `.github/workflows/ci.yml` runs Git audit, tests, PostgreSQL integration, schema checks and frontend build on pushes/PRs.
- `.github/workflows/release.yml` validates the release manifest and tests on version tags, generates release notes artifact.
- `.github/pull_request_template.md` and `.github/CODEOWNERS` define review/approval expectations.
- `mamf release check` validates manifest consistency against daily and round registries.
- `MAMF_ENFORCE_RELEASE_MANIFEST=1` (or `policies.framework_rules.require_release_manifest: true`) blocks rounds when manifest versions do not match the runtime registry.

## Governance audit

`python -m mamf git-audit` reports:

- Git branch, commit SHA, dirty/untracked files and remotes.
- Tracked status of expected Agent definitions, prompts, Skills, workflows, schemas, tests and release manifests.
- Release manifest/version consistency for all registries.
- Regression test presence and schema JSON validity.
- Overall governance pass/fail (use `--gate-exit-code` in CI).
