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

## Milestone 2: safe retrieval with Postgres

The homework README asks for **OpenSearch**. This plan uses Postgres with pgvector instead,
so confirm that with the instructor. The rest of Maya only knows the `EvidenceRetriever`
interface, so an OpenSearch version could be added later without changing the graph.

| Step | What it does | Files |
|---|---|---|
| 1. Access rule | Decides who may see what | `maya/policy.py` |
| 2. Metadata | Splits documents into labelled chunks | `maya/documents.py` |
| 3. Storage | Saves the chunks and embeddings in Postgres | `db/init.sql`, `maya/database.py`, `maya/ingest.py` |
| 4. Retriever | Filtered search, then rerank, with citations | `maya/retrieval.py` |
| 5. Refined search | One more search if required evidence is missing | with the graph |

### Step 1: access rule

- `authorize` stops a forbidden request before any search.
- `access_filter` returns a SQL condition: the document is for my group, or it is about me.
  The outer brackets matter, because SQL evaluates `AND` before `OR`.

### Step 2: document metadata

- Documents are split at `## ` headings, giving 154 chunks.
- Policies, IT articles and memos are open to all groups. Employment documents are HR-only,
  plus the employee they are about.
- An employment document without a label causes an error, so it can't be exposed by accident.
- Contracts are not included yet, because the full NovaOps dataset is still missing.

### Step 3: store the chunks in Postgres

Maya gets her own database on port 5434, separate from the older containers on 5433.

**`docker-compose.yml`**

```yaml
services:
  maya-db:
    image: pgvector/pgvector:0.8.0-pg17
    environment:
      POSTGRES_USER: maya
      POSTGRES_PASSWORD: maya
      POSTGRES_DB: maya
    ports:
      - "127.0.0.1:5434:5432"
    volumes:
      - maya-data:/var/lib/postgresql/data
      - ./db/init.sql:/docker-entrypoint-initdb.d/init.sql:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U maya -d maya"]
      interval: 5s
      timeout: 3s
      retries: 10

volumes:
  maya-data:
```

**`db/init.sql`**

```sql
-- Runs once, when the database volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS maya_chunks (
    chunk_id             TEXT PRIMARY KEY,
    source_path          TEXT NOT NULL,
    collection           TEXT NOT NULL,
    section              TEXT NOT NULL,
    text                 TEXT NOT NULL,
    sensitivity          TEXT NOT NULL,
    audience             TEXT[] NOT NULL,
    subject_employee_ids TEXT[] NOT NULL,
    updated_on           DATE,
    embedding            VECTOR(1024) NOT NULL
);

-- No HNSW index on purpose: it filters after searching, so it could miss allowed
-- chunks. An exact search is fast enough for a few hundred rows.
```

**`maya/database.py`**

```python
import json
import os

import boto3
import psycopg2
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))

REGION = os.environ.get("AWS_REGION", "us-east-1")
EMBED_MODEL_ID = os.environ.get("BEDROCK_EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0")
EMBED_DIM = 1024


def connect():
    url = os.environ.get("MAYA_DATABASE_URL")
    if not url:
        raise RuntimeError("Set MAYA_DATABASE_URL in .env")
    return psycopg2.connect(url, connect_timeout=5)


def embed_text(text: str) -> list[float]:
    # Documents and questions must use the same model, or scores mean nothing.
    bedrock = boto3.client("bedrock-runtime", region_name=REGION)
    response = bedrock.invoke_model(
        modelId=EMBED_MODEL_ID,
        body=json.dumps({"inputText": text, "dimensions": EMBED_DIM, "normalize": True}),
    )
    return json.loads(response["body"].read())["embedding"]


def to_pgvector(vector: list[float]) -> str:
    return json.dumps(vector)  # pgvector reads text like "[0.1, 0.2]"
```

**`maya/ingest.py`**

```python
"""Load every document chunk into Postgres. Run: python -m maya.ingest"""

from contextlib import closing

from maya.database import connect, embed_text, to_pgvector
from maya.documents import load_chunks

INSERT = """
    INSERT INTO maya_chunks (
        chunk_id, source_path, collection, section, text, sensitivity,
        audience, subject_employee_ids, updated_on, embedding
    ) VALUES (
        %(chunk_id)s, %(source_path)s, %(collection)s, %(section)s, %(text)s,
        %(sensitivity)s, %(audience)s, %(subject_employee_ids)s, %(updated_on)s,
        %(embedding)s::vector
    )
"""


def ingest(embed=embed_text) -> int:
    chunks = load_chunks()
    if not chunks:
        raise RuntimeError("No documents found. Check NOVAOPS_DATA_DIR.")

    with closing(connect()) as conn:
        rows = []
        for number, chunk in enumerate(chunks, start=1):
            rows.append({**chunk.model_dump(), "embedding": to_pgvector(embed(chunk.text))})
            print(f"embedded {number}/{len(chunks)}: {chunk.chunk_id}")

        # One transaction: if anything fails, the old rows stay in place.
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM maya_chunks")
            cur.executemany(INSERT, rows)
    return len(rows)


if __name__ == "__main__":
    print(f"maya_chunks now holds {ingest()} chunks.")
```

**Settings.** Add this line to `.env`:

```text
MAYA_DATABASE_URL=postgresql://maya:maya@localhost:5434/maya
```

Add `psycopg2-binary` on its own line in `requirements.txt`.

**Run it**, one command at a time, with Docker Desktop running and `.venv` active:

```powershell
pip install -r requirements.txt
docker compose up -d --wait
```

Check the table before the paid step. It should have 10 columns, including `section` and
`embedding | vector(1024)`:

```powershell
docker compose exec maya-db psql -U maya -d maya -c "\d maya_chunks"
```

Then load the chunks. This makes 154 small paid embedding calls to Bedrock:

```powershell
python -m maya.ingest
```

It should end with `maya_chunks now holds 154 chunks`. Running it again replaces the old
rows and pays for the embeddings again.

**If the table is wrong:** `init.sql` runs only when the database is first created, so
editing it later has no effect. Fix the file, then start again with an empty database:

```powershell
docker compose down -v
docker compose up -d --wait
```

`-v` deletes this project's stored data only. The ingest can rebuild it.

**Check the data.** Expect `it_kb` 75, `policy` 62, `employment` 13 and `memo` 4:

```powershell
docker compose exec maya-db psql -U maya -d maya -c "SELECT collection, count(*) FROM maya_chunks GROUP BY collection;"
```

**What the access filter returns**, tested on a temporary database with fake embeddings:

| Caller | Chunks they can see | About Maya |
|---|---:|---:|
| Sara (HR) | 154 | 3 |
| Daniel (regular) | 141 | 0 |
| Maya herself | 144 | 3 |

### What the table check command does

```powershell
docker compose exec maya-db psql -U maya -d maya -c "\d maya_chunks"
```

It goes inside the database container and asks Postgres to describe the `maya_chunks`
table. It only reads, so it changes nothing and costs nothing.

| Part | Meaning |
|---|---|
| `docker compose exec` | Run a command inside a container that is already running |
| `maya-db` | The service name from `docker-compose.yml` |
| `psql` | The Postgres command-line tool, included in the container |
| `-U maya` | Log in as user `maya` (`POSTGRES_USER`) |
| `-d maya` | Use the database `maya` (`POSTGRES_DB`) |
| `-c "..."` | Run this one command, then exit |
| `\d maya_chunks` | Describe the table: columns, types and indexes |

`\d` is a `psql` shortcut, not SQL, so it doesn't work in Python code. If the output opens
in a scrolling view, press `q` to exit.

| Message | What to do |
|---|---|
| `service "maya-db" is not running` | Run `docker compose up -d --wait` first |
| `Did not find any relation named "maya_chunks"` | Fix `init.sql`, then recreate the database with `down -v` and `up` as shown above |

Other commands to use inside the quotes:

- `\dt` lists all the tables.
- `SELECT count(*) FROM maya_chunks;` counts the chunks: 0 before the ingest, 154 after.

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
