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

## Homework milestones

1. **Baseline:** Measure how the Lesson 10 agent handles the Maya conversation and set up
   the `maya/` structure, so there is something to compare the new agent against.
2. **Safe retrieval:** Search the NovaOps documents through OpenSearch with permissions
   applied before the search, so answers rest on cited evidence and nobody sees documents
   they shouldn't.
3. **Maya graph:** Connect planning, retrieval, read-only tools and memory into one
   workflow that returns a structured checklist, so every proposed or blocked item is
   backed by evidence, not guesses.
4. **Webex handoff:** Send exactly one typed access request to a separate workflow, so
   Maya never grants access herself and a replay never creates a duplicate.
5. **Full replay:** Run all 12 turns in one conversation with automatic checks, plus an
   unauthorized caller, to prove the whole agent works and is safe.

**In short:** measure -> find evidence safely -> build the agent -> hand off the risky
action -> prove it works.

## Webex logic for Maya (Milestone 4)

Maya never grants or files Webex access. She sends one typed request to a separate
workflow and reports it as `pending`.

**Why:** Webex has 42 active seats and a limit of 40. Adding seats may also need Finance
approval, because the Q3 memo requires it for SaaS expansions above USD 7,500 a year.
A person has to approve it, not the agent.

### Who does what

| Maya agent | Webex workflow (later, faked for now) |
|---|---|
| Finds and cites the seat problem | Asks a person for approval |
| Waits for the user to confirm | Creates the access request |
| Sends one typed request | Assigns the seat |
| Reports `pending` | Decides the final result |

### Flow at turn 10

```text
Did the user confirm, and is the intent access_request?
  no  -> don't send anything
  yes -> is the caller allowed to do this?
           no  -> refuse
           yes -> build the key -> already sent?
                                     yes -> return the saved result
                                     no  -> call WebexPort once, save the result
```

### Code sketch (not implemented yet)

The key must be the same every time for the same request, so it can't use a random ID or
the current time:

```python
import hashlib

def handoff_key(thread_id: str, employee_id: str, system: str) -> str:
    raw = f"{thread_id}:{employee_id}:{system.lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
```

Ordinary code sends the handoff. The model never sees it as a tool:

```python
async def send_handoff(state, *, caller, thread_id, webex):
    key = handoff_key(thread_id, "E001", "Webex")
    sent = state.get("handoffs", {})

    if key in sent:              # replay: don't call again
        return {}

    result = await webex.request_access(WebexHandoff(
        caller=caller,           # from runtime config, not from the model
        employee_id="E001",      # in the real node: the plan's subject
        business_reason="Customer Success Manager starting 2026-08-01",
        idempotency_key=key,
    ))
    return {"handoffs": {**sent, key: result.model_dump()}}
```

`handoffs` is saved in the graph state for that `thread_id`, which is how a replay finds
the earlier result.

The test that proves it:

```python
await run_turn_10(thread_id="s2")
await run_turn_10(thread_id="s2")    # replay
assert len(fake.calls) == 1
```

### Not part of this homework

The real approval process, seat assignment, database writes, and a connection to Webex.
`FakeWebexPort` stands in for all of it.

## Next step: the `maya/` scaffold (finishes Milestone 1)

Create the data types, interfaces and tool rules. There is no OpenSearch, model call or
Webex logic yet.

```text
maya/
  __init__.py    # empty, makes it a package
  schemas.py     # data types
  ports.py       # Webex interface + test fake
  retrieval.py   # search interface
  policy.py      # which tools each intent may use
  graph.py       # placeholder until Milestone 3
  README.md      # baseline numbers and where the code came from
tests/
  __init__.py
  test_maya_tool_matrix.py
```

### `maya/schemas.py`

```python
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal[
    "policy_question", "employee_lookup", "onboarding_status", "equipment_request",
    "subscription_review", "access_request", "ticket_status", "other",
]


class CallerContext(BaseModel):          # who is asking; never chosen by the model
    model_config = ConfigDict(frozen=True)
    employee_id: str
    user_group: Literal["UG_REGULAR", "UG_HR", "UG_IT"]


class ContextPlan(BaseModel):            # what this turn needs
    current_intent: Intent
    subject_employee_id: str | None = None
    active_constraints: list[str] = Field(default_factory=list)
    required_evidence: list[str] = Field(default_factory=list)
    needs_operational_reads: bool


class EvidenceCitation(BaseModel):       # where a claim comes from
    source_path: str
    chunk_id: str
    section: str | None = None


class Evidence(BaseModel):               # one retrieved chunk
    text: str
    citation: EvidenceCitation
    updated_on: date | None = None


class ChecklistItem(BaseModel):          # no evidence -> use "unresolved"
    description: str
    status: Literal["proposed", "pending", "done", "blocked", "unresolved"]
    reason: str | None = None
    evidence: list[EvidenceCitation] = Field(default_factory=list)


class OnboardingChecklist(BaseModel):    # the structured answer
    employee_id: str
    full_name: str
    role: str
    start_date: date
    items: list[ChecklistItem] = Field(default_factory=list)


class WebexHandoff(BaseModel):           # the request sent to the Webex workflow
    model_config = ConfigDict(frozen=True)
    caller: CallerContext
    employee_id: str
    system: Literal["Webex"] = "Webex"
    business_reason: str
    idempotency_key: str                 # same request = same key


class PendingAccessResult(BaseModel):    # can only be pending, never "granted"
    request_id: str
    status: Literal["pending"] = "pending"
```

### `maya/ports.py`

```python
from typing import Protocol

from maya.schemas import PendingAccessResult, WebexHandoff


class WebexPort(Protocol):
    async def request_access(self, handoff: WebexHandoff) -> PendingAccessResult: ...


class FakeWebexPort:                     # for tests: records every call
    def __init__(self) -> None:
        self.calls: list[WebexHandoff] = []

    async def request_access(self, handoff: WebexHandoff) -> PendingAccessResult:
        self.calls.append(handoff)
        return PendingAccessResult(request_id=f"fake-{handoff.idempotency_key}")
```

The fake doesn't remove duplicates. Sending only once is Maya's job, and hiding repeats
here would hide a bug.

### `maya/retrieval.py`

```python
from typing import Protocol

from maya.schemas import CallerContext, Evidence


class EvidenceRetriever(Protocol):
    async def retrieve(
        self,
        query: str,
        *,
        caller: CallerContext,
        subject_employee_id: str | None = None,
        limit: int = 5,
    ) -> list[Evidence]: ...
```

### `maya/policy.py`

Lesson 10's Stage 2 table without the write tool:

```python
from maya.schemas import ContextPlan

READ_TOOLS = frozenset({
    "list_policies", "get_policy", "search_knowledge_base", "search_hr_documents",
    "get_employee", "check_software_subscription", "list_onboarding_tasks",
    "check_asset_inventory", "list_employee_tickets",
})

LOADOUTS = {
    "policy_question": frozenset({
        "list_policies", "get_policy", "search_knowledge_base", "search_hr_documents",
    }),
    "employee_lookup": frozenset({"get_employee", "search_hr_documents"}),
    "onboarding_status": frozenset({
        "get_employee", "list_onboarding_tasks", "search_hr_documents",
        "check_asset_inventory", "list_policies", "get_policy",
        "check_software_subscription",
    }),
    "equipment_request": frozenset({
        "check_asset_inventory", "list_policies", "get_policy", "search_hr_documents",
    }),
    "subscription_review": frozenset({
        "check_software_subscription", "search_hr_documents", "get_policy",
    }),
    "access_request": frozenset({
        "get_employee", "check_software_subscription", "search_hr_documents",
        "list_policies", "get_policy",
    }),
    "ticket_status": frozenset({"get_employee", "list_employee_tickets"}),
    "other": READ_TOOLS,                 # read tools only, unlike the lesson
}

FALLBACK_TOOLS = READ_TOOLS              # the retry never adds a write tool


def select_tools(plan: ContextPlan) -> frozenset[str]:
    if not plan.needs_operational_reads:
        return frozenset()               # recall turns get no tools
    return LOADOUTS[plan.current_intent]
```

### `maya/graph.py`

```python
def build_graph(*, tools, retriever, webex):
    raise NotImplementedError("Built in Milestone 3.")
```

### What the test checks

- Every read tool that S2 expects is available for that turn's intent.
- `create_access_request` is never available, including for `other` and the retry.
- Recall turns get no tools.

### Milestone 1 commands

Run these in PowerShell from the repo root.

**1. Start the tools server (terminal 1).** Leave it running:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python server/server.py
```

**2. Run the baseline (terminal 2).** The encoding lines prevent garbled `ΓöÇ` symbols:

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
python 03-history-distillation/graph.py --session S2 --trace | Tee-Object baseline-trace.txt
```

Restart the server (Ctrl-C, then the same command) to clear turn 10's access request.
Then compare the stages:

```powershell
python evals/compare.py --session S2 --stages 00,03 | Tee-Object baseline-compare.txt
```

Both runs make paid model calls and overwrite the saved output files.

**3. Check the `maya/` files.** This needs no server or model calls. Expect `imports OK`
and 3 passing tests:

```powershell
python -c "import maya.graph, maya.ports, maya.retrieval, maya.policy; print('imports OK')"
python -m unittest discover -s tests -t . -v
```

**4. Ignore generated files and commit.** Run this once. `git rm --cached` stops tracking
the files but leaves them on disk:

```powershell
Add-Content .gitignore "`n__pycache__/"
git rm -r --cached --quiet 00-agent-shared/__pycache__ 00-baseline/__pycache__ 01-context-planning/__pycache__ 02-dynamic-tool-loadout/__pycache__ 03-history-distillation/__pycache__ evals/__pycache__ server/__pycache__
git add .gitignore STAGES-EXPLAINED.md maya tests
git status
git commit -m "Milestone 1: baseline and maya scaffold"
```

Check the `git status` output before committing: `.env` must not be listed.

## How the test finds `sessions.json`

`tests/test_maya_tool_matrix.py` contains this line:

```python
SESSIONS = Path(__file__).resolve().parent.parent / "evals" / "data" / "sessions.json"
```

It builds the full path to the file with the 12 turns of the S2 conversation. The test
reads the tools each turn expects and checks that `LOADOUTS` allows them.

| Part | Result |
|---|---|
| `__file__` | The test file itself |
| `Path(...)` | Turns that text into a path object |
| `.resolve()` | Full path: `...\lesson-10-homework\tests\test_maya_tool_matrix.py` |
| `.parent` | Up one level: `...\lesson-10-homework\tests` |
| `.parent` | Up again: `...\lesson-10-homework` (the repo root) |
| `/ "evals" / "data" / "sessions.json"` | Down to `...\lesson-10-homework\evals\data\sessions.json` |

The `/` isn't division. `Path` uses it to join names, and it works on Windows, Mac and Linux.

**Why not just `"evals/data/sessions.json"`?** That path is relative to the folder you run
the command from. It works from the repo root but fails with `FileNotFoundError` from
other folders. Starting from `__file__` always finds the right file, and it avoids a
hard-coded path such as `C:\Users\...` that breaks on other computers.

**Why read the file at all?** Copying the expected tools into the test would create a
second list to keep in sync. Reading the file checks against the real conversation.

**Later:** point this line to the adapted S2 session in the NovaOps dataset, where turn 10
expects a Webex handoff instead of `create_access_request`.
