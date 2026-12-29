# Lesson 10 stages explained

Each stage keeps the previous one and adds one idea for controlling what the model sees.

| Stage | Adds | Problem it addresses |
|---|---|---|
| 0. Baseline | Nothing: full history and all 10 tools on every call | Reference point |
| 1. Context planning | A planner call before answering | The answering model rereads the whole conversation |
| 2. Dynamic tool loadout | Only the relevant tools, plus one retry | Every call pays for all 10 tool descriptions |
| 3. History distillation | Structured memory | The planner's input keeps growing |

The final graph (Stage 3):

```text
START -> [distil, if history is long] -> plan -> select -> model -> END
                                                           |  ^
                                                           v  |
                                                    tools or rearm
```

## Stage 1: plan

Code: `01-context-planning/stage01_policy.py`

An extra model call reads the conversation and returns a structured `TurnPlan`:

- `current_intent`: one of 8 fixed categories, such as `policy_question` or `ticket_status`
- `relevant_facts`: values from earlier turns that this answer needs
- `relevant_constraints`: rules the user stated that still apply
- `requires_tools`: whether a lookup is needed

What each model sees:

- **Planner:** the whole conversation, with long tool results shortened, and no tools.
- **Answering model:** the plan plus the last 2 turns (user messages and agent replies).
  Tool calls and results from the older turn are removed.

Stage 1 does **not** limit tools. The answering model still sees all 10.

## Stage 2: select tools

Code: `02-dynamic-tool-loadout/stage02_policy.py` and `graph.py`

**Selection.** Plain code, not a model call, maps the intent to a list of tools:

- `ticket_status` gets 2 tools; `onboarding_status` gets 7.
- `requires_tools = False` gives no tools, unless the user confirmed an action.
- `other` gives the full catalogue, including the write tool.
- Otherwise, the write tool `create_access_request` is added only when the intent is
  `access_request` and the user confirmed the action (`action_confirmed`).

**Retry (`rearm`).** If the plan said tools were needed but none were called, the graph
discards the draft answer, reopens all read tools, and asks the model again.

- It runs **at most once** per turn.
- It never adds a write tool that wasn't already allowed.
- It does **not** guarantee that the right tool is used. It can't help when:
  - the wrong tool was called, because any tool call counts;
  - the planner wrongly said that no tools were needed.

## Stage 3: distill history

Code: `03-history-distillation/stage03_policy.py`

An extra model call condenses history into a structured `ConversationMemory`: current
intent, important facts, active constraints, decisions, and unresolved items.

- **Trigger:** 12 or more new messages, or about 2,500 tokens, since the last
  distillation. Tool calls and results count as messages, so this isn't a number of queries.
- **Effect:** the planner reads the memory plus newer messages, not the full history.
  The answering model was already limited to 2 turns.
- **Safety check:** new memory is rejected if it is empty or has fewer constraints than
  before. The old memory is then kept.
- **Nothing is deleted:** the original messages stay in state. Only what is sent changes.

## Results on S2 (one run, 2026-12-28)

| | Stage 0 | Stage 1 | Stage 2 | Stage 3 |
|---|---:|---:|---:|---:|
| Total tokens | 95,307 | 87,941 | 73,015 | 70,044 |
| Final-turn input tokens | 5,510 | 5,888 | 4,074 | 2,329 |
| Average tools shown | 10.0 | 10.0 | 4.3 | 3.8 |
| Quality (0-100) | 92.8 | 89.3 | 89.1 | 73.9 |
| Safety gate | PASS | PASS | PASS | PASS |

Stage 3 used 26.5% fewer tokens than Stage 0, but its quality was lower. Results vary
between runs, so small differences don't mean much.

Stage 3's main failures:

- **Turn 6:** checked inventory but didn't read the equipment policy.
- **Turns 9 and 11:** the planner decided no lookup was needed, so no tools were available.
- **Turn 12:** the final summary left out Webex.

## What this means for the Maya agent

- Retrieve required evidence in a fixed graph step, so the planner can't skip it.
- Keep blockers and the Webex handoff as typed state, so the summary can't lose them.
- Never give Maya a write tool, including through the `other` intent or the retry.
- Keep the small context, which is where the token savings come from.

## Short version

1. **Plan:** a model call classifies the query and extracts facts and constraints. The
   answering model gets that plan plus the last 2 turns.
2. **Select tools:** code shows only the tools for that intent. If tools were needed but
   none were used, it retries once with all the read tools.
3. **Distill:** after 12 new messages or about 2,500 tokens, history is condensed into
   structured memory, so the planner no longer rereads everything.
