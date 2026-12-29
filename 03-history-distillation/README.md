# Stage 3 — history distillation

Same split as Stages 1 and 2: `graph.py` wires the graph, and
[`stage03_policy.py`](stage03_policy.py) holds the policy.

Stage 3 is additive in the most literal way available: its unchanged planning, answer
context and tool-selection functions are **imported** from `02-dynamic-tool-loadout`
rather than copied, so this folder contains only the new memory capability.

## State grows additively

```text
Stage 0: messages
Stage 1: messages + plan
Stage 2: messages + plan + loadout + rearmed
Stage 3: messages + plan + loadout + rearmed + memory + distilled_upto
```

## Read the code in this order

1. [`AgentState`](graph.py) — memory and its history boundary join prior state.
2. [`ConversationMemory`](stage03_policy.py) — named durable information, not prose.
3. `needs_distillation` — the message/token thresholds.
4. `distiller_messages` and `memory_is_safe` — what is summarized and validated.
5. `planner_messages` — memory plus only the messages after `distilled_upto`.
6. [`distil`](graph.py) — safe failure and optional destructive pruning.
7. The graph wiring — distillation is a conditional step before the Stage 2 loop.

The bounded-context mechanism is:

```text
old memory + fresh messages -> validated memory
validated memory + post-boundary messages -> planner
```

## Run

```bash
python graph.py --session S2
```
