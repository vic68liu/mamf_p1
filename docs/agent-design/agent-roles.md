# Agent Roles and Definitions

Canonical Agent definition directories:

| Agent | Definition | Runtime ID |
| --- | --- | --- |
| Manager | `agents/manager-agent/` | `management-agent` |
| Global Macro Cross-Asset | `agents/global-macro-cross-asset/` | `global-macro-analysis` |
| Trader Expert | `agents/trader-expert/` | `trader-expert` |
| IDR_P1 | `agents/idr-p1/` | `idr-p1` |
| TAVA_P1 | `agents/tava-p1/` | `tava-p1` |
| Self-Reinforcement Evaluator | `agents/self-reinforcement-evaluator/` | `self-reinforcement-evaluator` |

Runtime roles/dependencies/execution policies live in `config/agents.yaml` and `config/round/agents.yaml`.
Versions, prompt versions and Skill versions are declared independently in `release-manifest.yaml`.
