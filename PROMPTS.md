# Sample prompts for the Context Engineering lab

These prompts let you explore and modify this lab using a coding agent. Open the
lab's `code/` folder as the agent's working directory, and keep the MCP server
running in another terminal (`cd server && python server.py`).

## Explore — understand what each stage does

- **"Diff `01-context-planning/graph.py` against `02-dynamic-tool-loadout/graph.py` and tell me exactly which lines implement the tool-loadout policy, ignoring everything that is just carried over."**
  Should surface `LOADOUTS`, `select_tools`, the `select` node, `rearm`/`route`, and
  the `action_confirmed` field. Everything else is stage 01 unchanged — that is the
  build-on-each-other structure made visible.

- **"In `00-baseline/graph.py`, trace what the model receives on turn 12 of session S2. How many times is turn 4's `list_employee_tickets` result sent over the whole session?"**
  The answer is "on every model call from turn 4 onward" — the concrete version of
  "raw tool output never leaves".

- **"`evals/tokens.py` reports some numbers as exact and one as an estimate. Explain which is which and why the schema figure can't be measured exactly through the Bedrock Converse API."**
  Gets at the difference between what the provider reports and what you model.

- **"Explain why `01-context-planning/stage01_policy.py:conversation_window` keeps the current turn verbatim but strips tool calls from older turns. What error would I get if it didn't?"**
  The tool_call/ToolMessage pairing rule, which is the thing that breaks first when
  people trim message lists by hand.

- **"In `02-dynamic-tool-loadout/graph.py`, why does `select_tools` check `action_confirmed` before the `requires_tools` early return? Construct a conversation where removing that check makes the agent silently stop filing requests."**
  The two-fields-disagreeing failure, which is invisible without a test.

- **"Read `03-history-distillation/graph.py` and explain what happens when `memory_is_safe` returns False. Specifically: does the conversation lose information, and does the next turn cost more or less?"**
  Should conclude: no information lost, cost degrades toward stage 02.

- **"Compare how stage 01 and stage 03 build the planner's input. Which one grows with session length, and where exactly is the line that bounds it?"**
  `plan_turn` in each file — full transcript vs `memory + messages[distilled_upto:]`.

- **"Look at `evals/results/full-suite-run-3.json` and find every turn where stage 02 passed a check that stage 03 failed. What do those turns have in common?"**
  Points at the retention cost of distillation, from data rather than assertion.

- **"From `evals/results/full-suite-run-3.json`, compute each stage's check pass rate on S1-S4 versus S5 separately, excluding the `intent` check. Explain why the ordering of the stages changes between the two groups."**
  The brittleness finding, re-derived from the raw data instead of taken on trust.

- **"Read session S5 turn 1 in `evals/data/sessions.json` and count how many of its ~180 words the assistant actually needs. Then find what each stage classified that turn as in `evals/results/full-suite-run-3.json`."**
  Signal-to-noise made concrete, and the classifications that follow from it.

## Modify — change the code to see a concept in action

- **"In `01-context-planning/graph.py`, set `KEEP_VERBATIM_TURNS` to 0, run `python graph.py --session S2`, and report which turns lost points compared to the default, and on which metrics. Then explain which `TurnPlan` field would have had to carry the missing information."**
  Forces the point that the plan *is* the memory once you stop sending history.

- **"Remove `check_software_subscription` from every row of `LOADOUTS` in `02-dynamic-tool-loadout/graph.py` and run session S4. Report how many turns fired the `rearm` fallback, which tool the model substituted when it couldn't reach the right one, and what that did to `tool_selection` versus `faithfulness`."**
  Over-filtering fails silently — the model picks a plausible wrong tool rather than
  complaining. Seeing that once changes how you write a loadout table.

- **"Add a `risk_level` field to `TurnPlan` in `02-dynamic-tool-loadout/graph.py` and use it to require an extra confirmation before `create_access_request` is exposed. Keep the change minimal and re-run session S2 to show the write still happens on turn 10."**
  Extends the write gate without rewriting the stage.

- **"In `03-history-distillation/graph.py`, lower `DISTIL_AFTER_MESSAGES` to 4 and run session S2. Show me the overhead tokens before and after, and tell me whether distillation still pays for itself."**
  There is a floor; the point is to find it by measurement.

- **"Take the memory-staleness problem in `03-history-distillation/graph.py` — the planner answering 'what's still open on her checklist?' from memory instead of re-reading the database. Fix it in code rather than in the prompt, and prove it worked with `python graph.py --session S2`."**
  A real open weakness in the lab, with a real fix (state-bearing intents should
  force `requires_tools`).

- **"Add a session to `evals/data/sessions.json` in which the user withdraws a constraint halfway through, then run `python evals/compare.py --session S9`. Which stages notice the withdrawal?"**
  Constraints have a lifecycle, not just a birth — the dataset currently only tests
  the birth.

- **"Tool utilization in `evals/compare.py` counts distinct tools called against tools exposed. Change it to weight by each tool's schema token cost instead, so exposing a large unused schema is penalised more than a small one. Re-run and tell me whether the ranking of the stages changes."**
  The metric you pick decides which optimisation looks good; this one is worth
  arguing about before you trust it.
