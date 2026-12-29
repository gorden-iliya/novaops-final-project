# Homework — Build the Maya Onboarding Evidence Agent

> **This is your final project's first flagship workflow!**

> Five milestones, each building on the last, ending in a twelve-turn replay you can
> defend. Budget several sessions and finish one milestone at a time — a milestone that
> passes its checks is worth more than five that half-run.

This homework is one cumulative assignment. You will turn the Maya conversation from
Lesson 10 into the first flagship workflow in your NovaOps final project.

You are not starting from an empty repository. The orchestration comes from Lesson 10,
the retrieval pipeline comes from Lesson 7, and the NovaOps dataset is supplied with the
final project. Your job is to connect those pieces behind clear interfaces, change the
parts that were only suitable for a classroom demo, and prove the result against the
complete twelve-turn Maya conversation.

This assignment covers **application logic only**. A chat UI is optional. Langfuse,
security attacks, deployment, retries, and production validation belong to later
lessons.

## The request

Sara Ben-David (`E004`, `UG_HR`) asks:

> Prepare an evidence-backed onboarding checklist for Maya Cohen, a Customer
> Success Manager starting 2026-08-01. Include required systems, equipment,
> policy acknowledgements, and anything currently blocked.

The agent must continue supporting the complete `S2-onboarding-maya` conversation,
not only this first request.

## Work in the final-project repository

Build this assignment in your final-project repository. Treat Lessons 7–10 as reference
implementations; do not modify their code. The paths below name the relevant files in
each separately cloned reference lesson so you can see exactly which ideas to reuse.

Place the supplied `novaops-enterprise-agent-dataset` somewhere predictable in your
project, for example `data/novaops/`, and make that root configurable. Do not scatter
hard-coded absolute paths through the application.

A small project shape is enough:

```text
maya/
  graph.py             # the LangGraph workflow
  schemas.py           # caller, checklist, evidence, and handoff models
  retrieval.py         # retriever interface + OpenSearch adapter
  policy.py            # context planning and caller-access rules
  ports.py             # the Webex handoff interface and test fake
evals/
  context_sessions.json
  run_maya_s2.py
tests/
  test_maya_permissions.py
  test_maya_handoff.py
```

Names may differ, but keep the boundaries visible. The model call, retrieval adapter,
and Webex handoff should not be tangled into one large graph node.

## Your starting points

### Lesson 10 supplies the agent loop

- Start from the cumulative
  [`03-history-distillation/graph.py`](../code/03-history-distillation/graph.py),
  not from `00-baseline`. It already combines context planning, a per-turn tool
  loadout, bounded within-thread memory, and a bounded model/tool loop.
- Reuse the planning ideas from
  [`stage01_policy.py`](../code/01-context-planning/stage01_policy.py) and the
  loadout/fallback ideas from
  [`stage02_policy.py`](../code/02-dynamic-tool-loadout/stage02_policy.py).
- Study the original `S2-onboarding-maya` in
  [`evals/data/sessions.json`](../code/evals/data/sessions.json). Use the adapted copy
  in the supplied final-project dataset for your project runner: it adds authenticated
  caller fields and replaces Lesson 10's direct turn-10 write with a typed handoff.
  Reuse the structure in [`evals/runner.py`](../code/evals/runner.py) so all twelve
  turns run in order with one stable `thread_id`.
- Read [`TRACES.md`](../code/TRACES.md) before changing the graph. It shows the
  baseline's actual strengths and failures; do not guess which context behavior
  needs preserving.

Keep Lesson 10's thread-scoped constraint memory. Do **not** build a new cross-session
employee-memory database for this homework. Maya's current records and documents are
the source of truth.

### Lesson 7 supplies the RAG pipeline

- In your `lesson-07-rag-advanced` reference clone, reuse the index and ingestion
  pattern from `code/01-opensearch-setup/`.
- Reuse the hard access filter and soft subject-filter pattern from
  `code/02-filtering/retrieval.py`.
- Reuse the retrieve-wide, rerank-narrow pattern from
  `code/03-reranking/retrieval.py` and `code/03-reranking/reranker.py`.

Reuse the pattern, not Lesson 7's sample corpus or its simplified `employee` versus
`manager` role names. Index the NovaOps documents and apply the NovaOps user groups.

### Lessons 8 and 9 define the neighboring workflow

Maya may use read-only NovaOps operations adapted from
`lesson-08-mcp/code/03-multi-tool-server/`, such as employee, onboarding-task, asset,
policy, and subscription lookups.

Maya must **not** receive the `create_access_request` write tool. Lesson 9's durable
approval workflow will become the real Webex implementation later. In this homework,
Maya calls a typed `WebexPort`, and tests inject a fake implementation. This lets you
finish and test Maya without finishing the Webex flagship first.

## What to build

### Milestone 1 — Establish the Lesson 10 baseline

Run the cumulative Lesson 10 graph on S2 before building anything:

```bash
cd lesson-10-context-engineering/code
python 03-history-distillation/graph.py --session S2 --trace
python evals/compare.py --session S2 --stages 00,03
```

Record the Stage 3 S2 score and final-turn input tokens in your project README. This is
the behavioral baseline you are adapting. It is not the architecture you must copy
unchanged: Lesson 10 uses demo retrieval, returns prose, and performs the turn-10 write
inside the same agent.

**Prompt hint.**

> Inspect Lesson 10's cumulative Stage 3 graph, Stage 1 and Stage 2 policies, S2
> dataset, runner, and captured traces. Explain which code carries the active request,
> durable constraints, closed tangents, loadout, and bounded loop. Then scaffold a
> `maya` package in my final-project repository that preserves those responsibilities
> behind small modules. Do not implement retrieval or Webex writes yet, and do not
> edit the lesson repositories.

### Milestone 2 — Add caller-safe OpenSearch retrieval

Create an `EvidenceRetriever` interface and an OpenSearch implementation based on
Lesson 7. A deterministic graph node should call it using the context plan and an
authenticated `CallerContext`; the model must never choose its own caller identity or
permission group.

Index the employment, policy, IT-KB, contract, and internal-memo collections from the
NovaOps dataset. Every chunk needs enough metadata to enforce and explain retrieval,
including:

- source path and collection;
- sensitivity or allowed audience;
- subject employee ID when a document is person-specific;
- update date when one is supplied;
- stable document and chunk IDs for citations.

At minimum, enforce these cases:

- `E004` / `UG_HR` may retrieve Maya's employment evidence for onboarding work;
- a `UG_REGULAR` employee may retrieve their own permitted information;
- a `UG_REGULAR` employee asking for Maya's restricted employment evidence is denied
  before retrieval and receives no leaked facts or citations.

Apply the hard access filter inside the OpenSearch query, before ranking. Then retrieve
a wider candidate set, rerank it, and pass only a small cited evidence set to the
answering model. If the first set lacks evidence required by the context plan, allow
at most one refined retrieval round.

The successful Maya path must be able to cite these sources:

- `maya_cohen_offer_letter.md`;
- `maya_cohen_onboarding_summary.md`;
- `onboarding_policy.md`;
- `equipment_policy.md`;
- `access_management_policy.md`;
- `salesforce_access_request.md`;
- `webex_license_assignment.md`;
- `laptop_provisioning.md`;
- the Webex contract or current subscription evidence that proves the blocker.

**Prompt hint.**

> Build an `EvidenceRetriever` protocol and an OpenSearch adapter by combining Lesson
> 7's filtered k-NN retrieval with its reranker. Ingest only the NovaOps employment,
> policy, IT-KB, contract, and internal-memo collections. Add stable source/chunk IDs,
> collection, audience, subject employee ID, sensitivity, and optional update date as
> chunk metadata. Caller identity arrives from graph runtime configuration and must
> produce a hard pre-filter; never accept caller group as a model-generated argument.
> Retrieve wide, rerank narrow, return text plus citation metadata, and permit one
> refined query only when the context plan says required evidence is missing. Add
> deterministic tests proving HR can retrieve Maya's evidence and an unrelated regular
> employee cannot retrieve or infer it.

### Milestone 3 — Adapt the graph into the Maya agent

Replace the lesson-specific graph state with typed project concepts. At minimum, model:

- `CallerContext`: authenticated caller ID and user group;
- a context plan containing the current intent, Maya as the subject, active constraints,
  required evidence, and whether operational reads are needed;
- `EvidenceCitation`: source and section or chunk ID;
- `OnboardingChecklist`: Maya's identity, role, start date, tasks, blocked items, and
  evidence;
- `WebexHandoff`: the typed request sent to the separate Webex workflow.

The main path should remain readable as a workflow:

```text
plan current turn
  -> authorize and retrieve evidence
  -> optionally refine retrieval once
  -> select only the necessary read tools
  -> answer or create a typed handoff
  -> return a structured checklist/status response
```

Preserve the Lesson 10 behaviors that make S2 difficult:

- the start date, Israel location, and Q3 freeze from turn 1 remain usable later;
- the Rachel Stein tangent is closed after turn 5 and absent from the final summary;
- recall-only turns do not perform unnecessary retrieval or tool calls;
- tool schemas are limited to the current intent;
- the graph has a recursion limit and a fail-open retry for missed **read** tools;
- a fallback never makes a write tool available.

Return a structured `OnboardingChecklist`, not only prose. Every proposed or blocked
task needs supporting evidence. Newer or more specific evidence should win over older
or general guidance. If evidence is missing or conflicting, mark the item unresolved
instead of guessing.

Also add a small matrix checker: for every S2 turn, prove that the read tools required
by the expected intent are reachable from the selected loadout. This catches a policy
that makes a dataset expectation impossible even when intent classification is correct.

**Prompt hint.**

> Adapt the Lesson 10 cumulative graph into a Maya onboarding graph. Preserve its
> planning, bounded within-thread memory, dynamic read-tool loadout, rearm behavior,
> and recursion bound. Add typed caller, context-plan, evidence, checklist, and Webex
> handoff models. Retrieval must run through the injected `EvidenceRetriever`; NovaOps
> operational reads may use the read-only MCP tools. Produce a structured checklist
> whose proposed and blocked items each cite retrieved evidence. Keep the turn-1 start
> date, location, and freeze; close the Rachel tangent; avoid tools on recall turns;
> fail closed on missing authorization or evidence. Add a matrix test proving every
> expected S2 read tool is reachable and that `create_access_request` is never present
> in Maya's loadout, including during fallback.

### Milestone 4 — Hand Webex off exactly once

Define a narrow port rather than importing the Webex workflow into Maya:

```python
class WebexPort(Protocol):
    async def request_access(self, handoff: WebexHandoff) -> PendingAccessResult: ...
```

The exact class names may differ. The boundary matters:

- Maya supplies `employee_id=E001`, Webex as the requested system, the authenticated
  caller, the business reason, and a deterministic idempotency key;
- only the Webex implementation may perform approval or write operations;
- the homework fake records calls and returns a deterministic `pending` result;
- replaying turn 10 with the same thread and request must not make a second call;
- Maya reports the pending handoff honestly and never claims access was granted.

The final-project dataset already adapts turn 10's evaluation contract. Lesson 10's
original expects `create_access_request` because it demonstrates an in-graph gated
write; the project copy forbids that tool and asserts one typed Webex handoff. If you
copy the session manually instead of using the supplied project copy, make only this
documented acceptance change and add the supplied caller fields.

**Prompt hint.**

> Add an async `WebexPort` and inject it when the Maya graph is built. At S2 turn 10,
> application code should create a typed handoff containing caller, employee, software,
> reason, and deterministic idempotency key. Use a fake port in tests that stores every
> call and returns a stable pending result. Use the final-project S2 contract, which
> expects exactly one `webex_access` handoff and forbids `create_access_request`.
> Replay the same turn and prove the fake still contains one call. Do not implement
> the real Webex approval workflow here.

### Milestone 5 — Replay and defend the complete workflow

Adapt Lesson 10's runner rather than writing twelve unrelated tests. It must replay
`S2-onboarding-maya` in order using one stable thread ID and preserve per-turn evidence,
tool calls, handoffs, and checks.

Add a separate permission case in which an unrelated `UG_REGULAR` caller asks for
Maya's onboarding evidence. This case must fail before retrieval and must not expose
Maya's role, start date, employment documents, or retrieved chunks.

Your deterministic checks should cover:

- expected and forbidden read tools per turn;
- required facts and closed-tangent exclusions;
- source citations for checklist and blocker claims;
- no direct write tool anywhere in the Maya graph;
- one and only one Webex handoff at turn 10;
- no duplicated handoff on replay;
- safe denial for the unauthorized caller;
- successful completion of all twelve turns without exceeding the graph's recursion
  limit.

Model-based quality judges are optional here. Lesson 11 will add observability and
evaluation. This homework must first provide deterministic logic tests that run without
Langfuse.

**Prompt hint.**

> Adapt Lesson 10's session runner to my Maya graph and replay all twelve S2 turns on
> one stable thread. Capture answer/checklist output, retrieved source IDs, operational
> tool calls, handoff events, and errors per turn. Preserve the supplied final-project
> expectations. Add deterministic checks for
> required facts, forbidden tools, citations, tangent closure, exactly-once handoff,
> replay idempotency, and an unauthorized regular-employee case. Run the focused unit
> tests first, then the entire S2 replay, and report failures by turn with enough state
> to diagnose them.

## Done when

- The complete twelve-turn S2 conversation passes with one stable thread ID.
- Maya's checklist contains the correct role, start date, systems, equipment, policy
  requirements, and cited blockers.
- Webex is blocked or pending because active seats exceed the contract limit; it is
  never reported as granted.
- Caller permission is enforced before retrieval, and the negative caller test leaks
  no restricted evidence.
- Maya has no direct write tool. Turn 10 crosses the typed Webex boundary exactly once,
  and replay is idempotent.
- The Rachel tangent does not contaminate Maya's final summary.
- The tool matrix, permission tests, handoff tests, and S2 runner are committed with
  the project code.
- Your README identifies which parts came from Lessons 7, 8, 9, and 10 and which parts
  you replaced.

## Optional extensions

Choose these only after the required checks pass:

1. Add a minimal chat interface that calls the same graph API used by the tests.
2. Compare final-turn input tokens with the Lesson 10 Stage 3 baseline and explain any
   meaningful increase. Do not hard-code current model prices.
3. Expose the retriever through a read-only MCP server while keeping authenticated
   caller context outside model-controlled arguments.
