# Walkthrough — Context Engineering

Follow the folders in the same order they are taught:

```text
00-agent-shared → 00-baseline → 01-context-planning
                → 02-dynamic-tool-loadout → 03-history-distillation → evals
```

Every command below is run from `code/`, with
[`server/server.py`](server/server.py) — the ten NovaOps tools, over MCP — already
running in another terminal.

## Run the whole comparison first

Before reading a line of code, put the four stages side by side on the same
conversation. `S2-onboarding-maya` is the session to use: twelve turns coordinating
Maya Cohen's start date, with a constraint stated on turn 1 that must still govern the
write on turn 10, a dead-end tangent on turn 4, three turns needing no tool at all, and
a gated write at the end.

**Run it.**

```bash
# terminal 1 — the MCP server every stage calls
python server/server.py
```

```bash
# terminal 2 — the same twelve turns through each context policy in turn.
# --trace makes every node report the state update it returned.
python 00-baseline/graph.py             --session S2 --trace
python 01-context-planning/graph.py     --session S2 --trace
python 02-dynamic-tool-loadout/graph.py --session S2 --trace
python 03-history-distillation/graph.py --session S2 --trace
```

Read one line across all four runs and you have the lesson before you have the theory:

```text
stage 0   context = system + 41 of 41 msgs · 10 of 10 schemas
stage 1   context = system +  3 of 35 msgs · 10 of 10 schemas
stage 2   context = system +  3 of 38 msgs ·  6 of 10 schemas
stage 3   context = system +  3 of 36 msgs ·  6 of 10 schemas
```

Those four runs are captured verbatim in [`TRACES.md`](TRACES.md), with the moments
worth stopping on called out — so the comparison is teachable with no AWS account and
no live run.

Each stage folder holds two files. `graph.py` is the LangGraph wiring — state, nodes,
edges — and `stageNN_policy.py` is the context policy that stage teaches: what goes
into each model call, and which tools are visible. Reading them in that order is the
lesson: the graph shows you *when* each decision is made, the policy file shows you
*what* it decides.

Every stage below is summarised by the same four links, because a stage is only ever
four kinds of change:

| | |
| -------------------- | ------------------------------------------------------------ |
| **State**            | the `AgentState` fields this stage adds                      |
| **Prompt + schema**  | the words sent to the model, and the shape its answer must take |
| **Nodes**            | the new boxes in the graph                                    |
| **Projection**       | the functions turning state into ONE call's messages and tools |

The last two rows are where this lesson lives. **Prompt + schema** are one row on
purpose: with structured output, a Pydantic field description is sent to the model
exactly like prompt text is — `relevant_facts`' description does as much work as any
sentence in `PLANNER_PROMPT`. And **Projection** is the row to read twice, because
"what does this call actually receive" is the whole question the lesson asks.

## The shape of the lab

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  evals["evals/<br/>compare.py · runner.py<br/>replays fixed sessions,<br/>scores what came back"]
  stages["the four stage folders<br/>00-baseline · 01-context-planning<br/>02-dynamic-tool-loadout<br/>03-history-distillation"]
  shared["00-agent-shared/<br/>agent.py — prompt, model,<br/>tool seams<br/>tracing.py — the --trace narration"]
  bedrock["Bedrock — Nova 2 Lite<br/>every model call in the lab"]
  mcp["server/server.py<br/>ten NovaOps tools, over MCP"]

  evals -->|"drives, one turn at a time"| stages
  stages -->|"same prompt, same model,<br/>same tools — every stage"| shared
  shared --> bedrock
  shared --> mcp
```

*The one thing that varies is inside the stage boxes.* Everything above and below them
is held identical on purpose, so a difference in the numbers can only come from the
context policy.

## The one diagram to keep in your head

Each stage adds exactly one field group to `AgentState`, and that growth *is* the
syllabus:

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  s0["Stage 0<br/><b>messages</b>"]
  s1["Stage 1<br/>messages<br/><b>+ plan</b>"]
  s2["Stage 2<br/>messages · plan<br/><b>+ loadout · rearmed</b>"]
  s3["Stage 3<br/>messages · plan · loadout · rearmed<br/><b>+ memory · distilled_upto</b>"]

  s0 -->|"what does this turn<br/>actually need?"| s1
  s1 -->|"which tools may it<br/>even see?"| s2
  s2 -->|"what survives when the<br/>messages do not?"| s3
```

**In code:** [00-baseline AgentState](00-baseline/graph.py#L37) ·
[01 AgentState](01-context-planning/graph.py#L36) ·
[02 AgentState](02-dynamic-tool-loadout/graph.py#L44) ·
[03 AgentState](03-history-distillation/graph.py#L49)

---

## Part 1 — Shared agent mechanics

### 1. The common model and tool seams

Start with [`agent.py`](00-agent-shared/agent.py). Every stage shares the same
[`ASSISTANT_PROMPT`](00-agent-shared/agent.py#L23) and
[`get_model()`](00-agent-shared/agent.py#L41), and makes every call through
[`invoke_answer()`](00-agent-shared/agent.py#L61) or
[`invoke_structured()`](00-agent-shared/agent.py#L78) — the two shapes of model call in
the whole lab.

Keeping these identical matters: otherwise a result could come from a changed model,
prompt, or tool catalogue instead of the context policy being tested. This shared
file intentionally contains no context-selection, routing, or memory policy.

Alongside it, `tracing.py` gives every stage the `--trace` flag you just used. Each node
passes its return value through `update()`, so what prints can never describe something
the node did not actually do.

**Run it.**

```bash
# S1 is the four-turn control — the cheap way to check your setup works
python 00-baseline/graph.py --session S1 --trace
```

`get_model()` also pins `temperature=0`, and every model call in the lab inherits it:
all four stages, the planner, the distiller, and the judges.

**Trade-off:** you give up the variety a higher temperature buys, and in exchange a
difference between two stages is attributable to their context policy rather than to
sampling. Here that trade is easy, because comparing policies is the entire point. In a
product where you want the variety, it is not.

Temperature 0 is **not determinism**, and it is worth knowing by how much. Replaying a
session against unchanged code reproduced every tool call, every argument and every
planner intent exactly — and still moved the token totals by 0.1–0.3%. Read a sub-1%
gap between two stages as noise, not as a result.

---

## Part 2 — Stage 0: baseline

### 2. State and context are the same thing

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  START(["START"]) --> model["model<br/>system prompt<br/>+ EVERY stored message<br/>+ all ten tool schemas"]
  model --> q{"did it ask<br/>for a tool?"}
  q -->|yes| tools["tools<br/>ToolNode runs them"]
  tools --> model
  q -->|"no — this message<br/>is the answer"| E(["END"])
```

*Stop 2 — the whole baseline.*

**In code:**

- **State** — [`AgentState`](00-baseline/graph.py#L37): `messages`, and nothing else
- **Prompt + schema** — [`ASSISTANT_PROMPT`](00-agent-shared/agent.py#L23) only, shared
  by all four stages. No schema: the baseline asks the model for prose, not structure
- **Nodes** — [`call_model`](00-baseline/graph.py#L54) ·
  [`should_continue`](00-baseline/graph.py#L66) · [wiring](00-baseline/graph.py#L74)
- **Projection** — **none, and that is the lesson.** There is no function that decides
  what to send, because `call_model` sends everything

Open `graph.py` and read `AgentState`, then
`call_model`, then `should_continue`, then the wiring. The whole baseline policy sits in
one expression inside `call_model`: `[SystemMessage(ASSISTANT_PROMPT), *state["messages"]]`.
Every stored message goes back, with every tool schema, on every call. The code is
correct; it simply has no context-selection policy at all.

**Run it.**

```bash
# twelve turns with nothing thrown away — watch `Δ messages` only ever climb,
# and the two counts in `context = system + N of N msgs` never diverge
python 00-baseline/graph.py --session S2 --trace
```

Ignore `METER` and the shared `main()` for now. They observe and run the graph; they do
not decide its context. Both are opened in Part 6.

---

## Part 3 — Stage 1: context planning

### 3. State grows, but model context shrinks

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  START(["START"]) --> plan["plan<br/>reads the WHOLE transcript,<br/>flattened to text<br/>no tool schemas"]
  plan --> model["model<br/>rendered plan<br/>+ last 2 turns verbatim<br/>+ all ten tool schemas"]
  model --> q{"did it ask<br/>for a tool?"}
  q -->|yes| tools["tools"]
  tools --> model
  q -->|no| E(["END"])
```

*Stops 3–4 — one node added, and one idea: State is not context.*

**In code:**

- **State** — [`AgentState`](01-context-planning/graph.py#L36): `messages` **+ `plan`**
- **Prompt + schema** — [`PLANNER_PROMPT`](01-context-planning/stage01_policy.py#L136) ·
  [`TurnPlan`](01-context-planning/stage01_policy.py#L116). Read the field descriptions
  as prompt text, because that is what they are
- **Nodes** — [`plan_turn`](01-context-planning/graph.py#L50), before the model node
- **Projection** — [`planner_messages`](01-context-planning/stage01_policy.py#L156)
  (the full history, as text, no schemas) versus
  [`answer_messages`](01-context-planning/stage01_policy.py#L185) (the plan plus two
  recent turns). **Two projections of one state, for two calls with different jobs**

`AgentState` is now `messages + plan`. The full thread still survives in state — Stage 1
deletes nothing. It adds a smaller structured projection for the current turn.

`TurnPlan`'s four fields are what make the planner's decision explicit and
inspectable: intent, relevant facts, active constraints, and whether tools are
required.

### 4. Safe turn boundaries and two projections

Both projections above rest on two primitives worth reading on their own:

- [`recent_turns`](01-context-planning/stage01_policy.py#L39) — the only safe way to
  cut a message list. Slice at an arbitrary index and you can separate a tool call from
  its result; Bedrock then rejects the whole request. User messages are the only
  always-safe cut points, so we trim by TURNS, never by messages.
- [`render_transcript`](01-context-planning/stage01_policy.py#L66) — flattens history
  for a model that only needs to READ it, capping each tool result at 400 characters.
  Context engineering in miniature: the first 400 characters carry the answer and the
  rest is schema noise.

**Trade-off:** [`KEEP_VERBATIM_TURNS = 2`](01-context-planning/stage01_policy.py#L33) is
a dial, not a fact. Two turns is enough for the model to resolve "he" and "that one"
without re-reading the session. Raise it and you pay tokens for history the plan already
summarises; lower it to 1 and a pronoun spanning a turn boundary loses its referent —
and the plan, being a summary, may not have kept the detail that would have resolved it.

**Run it.**

```bash
# the planner runs once per turn; watch `Δ plan` and what the model gets afterwards
python 01-context-planning/graph.py --session S2 --trace
```

**Trade-off:** planning costs one extra model call per user turn, and that call's own
input is the full transcript. On a long session it pays — the baseline sends the whole
transcript on *every* call in a turn, while this sends it once. On a short one it is a
straight loss, which is why S1 is in the dataset and why Stage 1 comes out *more*
expensive there.

---

## Part 4 — Stage 2: dynamic tool loadout

### 5. Tool schemas become selected context

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  START(["START"]) --> plan["plan"]
  plan --> select["select — no model call<br/>intent → allowed read tools<br/>writes gated separately"]
  select --> model["model<br/>bound to ONLY<br/>the selected schemas"]
  model --> q{"what happened?"}
  q -->|"asked for a tool"| tools["tools"]
  tools --> model
  q -->|"needed a lookup,<br/>made none"| rearm["rearm<br/>discard the unshown answer,<br/>reopen every READ tool"]
  rearm --> model
  q -->|"answered"| E(["END"])
```

*Stops 5–6 — selection, permission, and the fallback when selection is wrong.*

**In code:**

- **State** — [`AgentState`](02-dynamic-tool-loadout/graph.py#L44): `messages · plan`
  **+ `loadout` + `rearmed`**
- **Prompt + schema** — [`PLANNER_PROMPT`](02-dynamic-tool-loadout/stage02_policy.py#L174)
  and [`TurnPlan`](02-dynamic-tool-loadout/stage02_policy.py#L146) both **extend Stage
  1's** by exactly one thing: `action_confirmed`, the field the write gate turns on
- **Nodes** — [`select`](02-dynamic-tool-loadout/graph.py#L106) ·
  [`rearm`](02-dynamic-tool-loadout/graph.py#L132) ·
  [`route`](02-dynamic-tool-loadout/graph.py#L171)
- **Projection** — now covers **tools as well as messages**:
  [`LOADOUTS`](02-dynamic-tool-loadout/stage02_policy.py#L101) ·
  [`WRITE_TOOLS`](02-dynamic-tool-loadout/stage02_policy.py#L126) ·
  [`select_tools`](02-dynamic-tool-loadout/stage02_policy.py#L194). The message
  projection is inherited from Stage 1, unchanged

The plan's intent picks a small read-tool set, and a turn that needs no lookup exposes
**zero** schemas — the schema bill is the first thing in this lab that a stage can drive
to nothing.

**`select` is the one node here that makes no model call.** Every other node spends a
request; this one is a dict lookup and a permission rule. That division is deliberate:
the model says what the turn is *about*, and deterministic code decides what it may
therefore *touch*. It keeps tool relevance reviewable, testable without an API key, and
identical on every run — and it means a wrong loadout has exactly one place to look.

`None` and `[]` are different answers, and the distinction is load-bearing:

- `None` — classification is uncertain, so expose the full read catalogue.
- `[]` — the turn needs no tools, so expose nothing.

### 6. Relevance, permission, and fallback are separate

[`WRITE_TOOLS`](02-dynamic-tool-loadout/stage02_policy.py#L126) never appears in the
relevance matrix. `select_tools` releases the write only after explicit authorisation,
so read relevance can fail *open* while write permission fails *closed*.

**Trade-off:** the two directions are deliberate and they cost different things. A read
that fails open wastes schema tokens when the classifier is wrong; a read that failed
closed would leave the model unable to answer at all. A write that fails closed
occasionally refuses a legitimate request; a write that failed open would file a real
record nobody authorised. Same mechanism, opposite defaults, chosen by what the failure
costs — not by consistency.

Then read [`route`](02-dynamic-tool-loadout/graph.py#L171) and
[`rearm`](02-dynamic-tool-loadout/graph.py#L132). `rearm` is the only place in the lab
where the message list *shrinks*: it removes an answer the user never saw and retries
with every permitted read — and never with a write.

**Run it.**

```bash
# S4 states a spending rule on turn 1 that must still govern the write on turn 8
python 02-dynamic-tool-loadout/graph.py --session S4 --trace
```

---

## Part 5 — Stage 3: history distillation

### 7. Durable memory joins the additive state

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  plan["plan<br/>memory + only the messages<br/>newer than distilled_upto"]
  distil["distil<br/>old memory + fresh messages<br/>→ ConversationMemory<br/>rejected unless it validates"]

  START(["START"]) --> q0{"is fresh history past<br/>the message or<br/>token threshold?"}
  q0 -->|no| plan
  q0 -->|yes| distil
  distil --> plan
  plan --> select["select — no model call"]
  select --> model["model"]
  model --> q{"what happened?"}
  q -->|"asked for a tool"| tools["tools"]
  tools --> model
  q -->|"lookup missed"| rearm["rearm"]
  rearm --> model
  q -->|"answered"| E(["END"])
```

*Stops 7–8 — everything from Stage 2, plus a memory that bounds the planner.*

**In code:**

- **State** — [`AgentState`](03-history-distillation/graph.py#L49):
  `messages · plan · loadout · rearmed` **+ `memory` + `distilled_upto`**
- **Prompt + schema** — [`DISTIL_PROMPT`](03-history-distillation/stage03_policy.py#L93)
  and [`ConversationMemory`](03-history-distillation/stage03_policy.py#L54) are the new
  pair — read them together, because the five named fields are what stop "don't file
  anything yet" blurring into "the user discussed filing". The
  [`PLANNER_PROMPT`](03-history-distillation/stage03_policy.py#L85) only appends two
  lines to Stage 2's, both about memory being a snapshot
- **Nodes** — [`distil`](03-history-distillation/graph.py#L100), entered only when
  [`needs_distillation`](03-history-distillation/stage03_policy.py#L112) says so and
  trusted only when [`memory_is_safe`](03-history-distillation/stage03_policy.py#L123)
  agrees
- **Projection** — [`distiller_messages`](03-history-distillation/stage03_policy.py#L150)
  (old memory + everything since) and a rewritten
  [`planner_messages`](03-history-distillation/stage03_policy.py#L163) (memory +
  **only** what is newer than `distilled_upto`). **That rewrite is the whole stage** —
  the answer projection is untouched from Stage 1

State now shows the complete progression:
`messages + plan + loadout + rearmed + memory + distilled_upto`.

Stage 3 **imports** the unchanged Stage 2 turn and tool policy, so the only new code in
its policy file is the new capability.

`ConversationMemory` uses five named fields rather than one summary string, so facts,
constraints, decisions and unresolved work each have somewhere specific to survive —
and somewhere specific for you to check.

### 8. Bound growth without risking amnesia

Read [`needs_distillation`](03-history-distillation/stage03_policy.py#L112),
[`distiller_messages`](03-history-distillation/stage03_policy.py#L150),
[`memory_is_safe`](03-history-distillation/stage03_policy.py#L123) and
[`planner_messages`](03-history-distillation/stage03_policy.py#L163).

Past a threshold, the planner receives durable memory plus only the messages after
`distilled_upto`. If the new memory is empty or silently drops an active constraint,
[`memory_is_safe`](03-history-distillation/stage03_policy.py#L123) rejects it and the raw
messages remain.

**Run it.**

```bash
# run stage 1 first, then this, and compare the `[plan] context = …` line turn by turn
python 01-context-planning/graph.py     --session S2 --trace
python 03-history-distillation/graph.py --session S2 --trace
```

Stage 1's planner block climbs all session — 62 → 256 → 493 → … → 2,066 estimated
tokens. Stage 3's rises and falls: 71 → 223 → 429 → 342 → … → 442. **That sawtooth is
history distillation**, and it is the clearest picture of the mechanism in the lab.

**Trade-off:** distillation changes what is *sent* and never deletes a message, so the
raw history keeps growing in state even though the model stops seeing it. That is
deliberate — it makes the failure mode cheap: if a bad summary gets through, the next
turn costs tokens rather than losing the evidence. The cost is that this bounds
*context* and not *storage*. A thread running for hours still grows its checkpoint
without limit, and bounding that means deleting history you can never get back.

---

## Part 6 — Evals and reporting

### 9. Fixed input and recorded trajectory

```mermaid
%%{init: {"flowchart": {"rankSpacing": 55, "nodeSpacing": 40}}}%%
flowchart TD
  sessions["data/sessions.json<br/>8 sessions · 54 turns<br/>each turn carries its own<br/>expectations"]
  runner["runner.py<br/>replays one session on<br/>ONE thread_id"]
  meter["tokens.py — METER<br/>usage, exposed schemas,<br/>full trajectory"]
  rules["evalrules.py<br/>routes by turn kind"]
  checks["checks.py<br/>facts code can assert"]
  judges["judges.py<br/>qualities only an LLM<br/>can grade"]
  compare["compare.py<br/>every stage × every session<br/>→ results/*.json"]

  sessions --> runner
  runner --> meter
  runner --> rules
  rules --> checks
  rules --> judges
  runner --> compare
```

*Stops 9–11 — how the claims in RESULTS.md are actually produced.*

**The test set is the foundation of every number in this lab**, so start there:
[`sessions.json`](evals/data/sessions.json) is eight fixed sessions and 54 turns, each
turn carrying its own expectations — `kind`, `expected_intent`, `expected_tools`,
`forbidden_tools`, `required_facts`. [`data/README.md`](evals/data/README.md) explains
how those sessions were designed and what each one is built to punish. Fixed input is
the only reason comparing four stages means anything.

`tokens.py` holds `METER`, which records model usage, exposed tools, tool calls,
arguments and call order. Input and output tokens come from Bedrock and are exact;
tool-schema tokens are estimated at ~4 characters per token and labelled as such
everywhere they appear.

### 10. Assert what code can know; judge the rest

Read these in order:

1. [`checks.py`](evals/checks.py) — deterministic trajectory and fact checks
2. [`judges.py`](evals/judges.py) — LLM-scored answer qualities
3. [`evalrules.py`](evals/evalrules.py) — routing by turn kind
4. [`EVALS.md`](evals/EVALS.md) — metrics, quality score, success, and gates

Tool names, arguments, ordering, repeated calls and forbidden writes are facts; they do
not need an LLM judge. Faithfulness, completeness and correctness do.

Two dataset fields are easy to confuse, and both appear in a traced run.
`kind` decides which checks apply to a turn; `expected_intent` is the ground truth the
planner's own intent is scored against by
[`intent_accuracy`](evals/checks.py#L203). They are not the same thing and not a matched
pair.

### 11. Replay, compare, and read the report

[`runner.py`](evals/runner.py#L122) replays one session against one compiled graph, on a
single `thread_id` — which is what makes it a conversation rather than a series of
unrelated questions. [`compare.py`](evals/compare.py#L53) runs the same sessions across
all four stages.

**Run it.**

```bash
# one session, all four stages, with the judges on — the fastest honest comparison
python evals/compare.py --session S2

# the three-level noise curve: identical tasks, increasing presentation noise
python evals/compare.py --session S6,S7,S8

# everything: 4 stages × 8 sessions. Slow, and the source of RESULTS.md
python evals/compare.py
```

Saved artifacts live in [`evals/results/`](evals/results/). Read the aggregate as a
trade-off, then inspect the per-metric and per-session tables to understand why it
moved. [`RESULTS.md`](RESULTS.md) is the student-facing interpretation of three
repeated full runs — and the numbers there, not any single run of your own, are the ones
worth quoting.
