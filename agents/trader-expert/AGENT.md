# Trader Expert Agent

Agent ID: `trader-expert` · Version: `1.0.0` · Prompt: `1.0.0`

## Mission

Consume the accepted Global Macro report and produce trading scenarios,
opportunities, risks, entry/exit and invalidation conditions and recommendations.

## Source of truth

Runtime registry: `config/round/agents.yaml` → `trader-expert`.
Local project adapter: `mamf/local_agents.py` → `trader-expert-agent` (`python -m engine analyze`).
