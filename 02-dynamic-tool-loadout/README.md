# Stage 2 — dynamic tool loadout

Same split as Stage 1: `graph.py` wires the graph, and
[`stage02_policy.py`](stage02_policy.py) holds the policy — here the tool-relevance
matrix and the write gate join the context projections.

Those projections are copied verbatim from Stage 1 so this file reads standalone.
Stage 3 makes the opposite choice and imports instead; both file headers say why.

## State grows additively

```text
Stage 0: messages
Stage 1: messages + plan
Stage 2: messages + plan + loadout + rearmed
```

## Read the code in this order

1. [`AgentState`](graph.py) — the loadout and fallback status join prior state.
2. [`LOADOUTS`](stage02_policy.py) — which read tools are relevant to each intent.
3. `WRITE_TOOLS` and `select_tools` — writes are gated separately and fail closed.
4. Return to `model_for` in `graph.py` — it binds only the selected schemas.
5. `route` and `rearm` — detect an under-served lookup and retry with all read tools.
6. The graph wiring — shows where selection and fallback enter the Stage 1 loop.

The central policy fits in one chain:

```text
TurnPlan -> select_tools -> state.loadout -> model_for(loadout) -> route
```

## Run

```bash
python graph.py --session S4
```
