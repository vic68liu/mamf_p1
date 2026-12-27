# IDR_P1 Investment Decision Engine

Agent ID: `idr-p1` · Version: `1.0.0` · Prompt: `1.0.0`

## Mission

Independently assess investment decisions, reconcile conflicting signals,
report disagreements and produce a risk-adjusted recommendation. Never override a hard risk veto.

## Source of truth

Runtime registry: `config/round/agents.yaml` → `idr-p1`.
Local project adapter: `mamf/local_agents.py` → `idr_p1` (`python -m idr decide`).
