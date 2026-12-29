# Stage 1 — context planning

Two files, and the split is the point: `graph.py` holds the LangGraph wiring, and
[`stage01_policy.py`](stage01_policy.py) holds the context policy — the plan schema,
the prompts, and the two projections from state into a model call.

## Read the code in this order

1. [`AgentState`](graph.py) — full messages persist; the current plan is added.
2. [`TurnPlan`](stage01_policy.py) — the four fields extracted for one turn.
3. `planner_messages` — the planner reads the full session without tool schemas.
4. `answer_messages` — the answer model gets the plan plus two recent turns.
5. Return to `graph.py` — plan once, then enter the normal model/tool loop.

The important distinction is now isolated in two functions:

```text
persisted AgentState -> planner_messages(state) -> full history
persisted AgentState -> answer_messages(state)  -> projected context
```

## Run

```bash
python graph.py --session S2
```
