import json
import os
import re
from datetime import date
from typing import Annotated, TypedDict

from langchain_aws import ChatBedrockConverse
from langchain_core.messages import (
    AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime

from maya.database import REGION
from maya.evidence import gather_evidence
from maya.planner import build_planner, plan_turn
from maya.policy import (
    DOCUMENT_TOOLS, FALLBACK_TOOLS, AccessDenied, authorize, select_tools
)
from maya.schemas import CallerContext, ContextPlan

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.amazon.nova-2-lite-v1:0")
TODAY = os.environ.get("NOVAOPS_TODAY") or date.today().isoformat()
MAX_TOOL_ROUNDS = 4 # stops an endless model <-> tools loop
MAX_STEPS = 20 # a second limit, for the whole graph

REFUSAL = "I can't help with that: you don't have access to that employee's information."
NO_SOURCE = "I couldn't find a document or record that I can use to answer that."

# [policies/equipment_policy#1]
CITATION = re.compile(r"\[([\w./-]+#\d+)\]")

ANSWER_RULES = """
You are Maya, the NovaOps HR and onboarding assistant.
- Use only the evidence, the tool results and this conversation. Never invent a fact.
- Cite every claim from a document with its id, like [policies/equipment_policy#1].
  For a tool result, name the tool, like [list_onboarding_tasks].
- If two documents disagree, the newer or more specific one wins.
- If something is missing, say so. Do not guess. If the user asks about a document that is not in the evidence, say you don't have it.
- Records change. For what is open, blocked or available now, call a tool.
- You can only read. Never say that you filed, sent, changed or granted anything.
- If it is unclear which employee is meant, ask for the full name. Never list names.
- When you describe an employee record, include the employee ID.
- Answer the newest message in at most six sentences.
"""

REMINDER = """Before you answer: put the source in brackets after each fact, copied exactly from the
evidence ids above, or the tool name. A date in the user's message is not a fact from a record.
"""

class MayaState(TypedDict):
    messages: Annotated[list, add_messages]     # the whole conversation
    plan: dict                                  # the rest is replaced every turn
    evidence: list[dict]
    missing: list[str]
    loadout: list[str]
    rearmed: bool

# --- helpers -------------------------------------------------------------------

# cuts the conversation in two: everything before the newest user message, and everything from that message on.
def split_turns(messages: list) -> tuple[list, list]:
    """(earlier turns, this turn). A turn starts with a user message."""
    start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    return messages[:start], messages[start:]

def without_tool_calls(messages: list) -> list:
    """Only what was said. Old tool results may be out of date."""
    return [
        m for m in messages
        if isinstance(m, HumanMessage) or (isinstance(m, AIMessage) and not m.tool_calls)
    ]

def as_text(messages: list) -> str:
    return "\n".join(f"{m.type}: {m.text}" for m in without_tool_calls(messages))

def read_rows(result) -> list:
    """The tool server sends each row as JSON text. Turn the rows back into dicts."""
    return [
        json.loads(item["text"]) if isinstance(item, dict) and item.get("type") == "text"
        else item
        for item in result
    ]

def may_see(caller: CallerContext, row) -> bool:
    try:
        authorize(caller, row.get("employee_id") if isinstance(row, dict) else None)
    except AccessDenied:
        return False
    return True

def tool_rounds(state: MayaState) -> int:
    """How many times the model already asked for tools this turn."""
    _, current = split_turns(state["messages"])
    return sum(1 for m in current if isinstance(m, AIMessage) and m.tool_calls)

def invented_citations(state: MayaState) -> set[str]:
    """Document ids in the answer that were never in the evidence or the conversation"""

    # *before returns a list of all the list members in state["messages"], except the last element
    # which "answer" receives.
    """
    example:
        state = {
            "messages": [
                "System: You are helpful.",
                "Human: Hi!",
                "AI: Hello! How can I help?",
            ]
        }

        *before, answer = state["messages"]

        print(before)  # ['System: You are helpful.', 'Human: Hi!']
        print(answer)  # 'AI: Hello! How can I help?'
    """
    *before, answer = state["messages"]
    known = {e["citation"]["chunk_id"] for e in state["evidence"]}
    for message in before:
        known |= set(CITATION.findall(message.text))
    return set(CITATION.findall(answer.text)) - known

def build_system_prompt(state: MayaState) -> str:
    plan = ContextPlan(**state["plan"])

    def bullets(items: list[str]) -> str:
        return "\n".join(f"- {item}" for item in items) or "(none)"

    sources = "\n\n".join(
        f"[{e["citation"]["chunk_id"]}] updated: {e["updated_on"] or "unknown"}\n{e["text"]}"
        for e in state["evidence"]
    )
    parts = [
        ANSWER_RULES,
        f"Today is {TODAY}. This is not an employee's start date.",
        f"Employee this is about: {plan.subject_employee_id or '(not known)'}",
        f"Constraints that still apply:\n{bullets(plan.active_constraints)}",
        f"Known facts:\n{bullets(plan.relevant_facts)}",
        f"Evidence:\n{sources or '(none)'}"
    ]
    if state["missing"]:
        parts.append(f"Documents that were not found:\n{bullets(state["missing"])}")
    return "\n\n".join([*parts, REMINDER])

# --- the graph -------------------------------------------------------------------------

def build_graph(*, tools, retriever, webex=None, planner=None, model=None, checkpointer=None):
    """Tests pass a fake planner and model. webex is used in Milestone 4."""
    planner = planner or build_planner()
    model = model or ChatBedrockConverse(model=MODEL_ID, region_name=REGION, temperature=0)
    # Only known read tools get in, so a write tool can't be called by mistake.
    # Documents come from the evidence step, which knows who is asking.
    by_name = {t.name: t for t in tools if t.name in FALLBACK_TOOLS - DOCUMENT_TOOLS}

    async def find_employees(name: str) -> list[dict]:
        return read_rows(await by_name["get_employee"].ainvoke({"query": name}))

    async def plan(state: MayaState, runtime: Runtime[CallerContext]) -> dict:
        earlier, current = split_turns(state["messages"])
        result = await plan_turn(
            planner, current[0].text,
            caller=runtime.context,
            find_employees=find_employees,
            conversation=as_text(earlier),
        )
        return {
            "plan": result.model_dump(),
            "evidence": [], "missing": [], "loadout": [], "rearmed": False
        }

    def check_access(state: MayaState, runtime: Runtime[CallerContext]) -> str:
        try:
            # check that the caller (employee) is authorized to get info 
            # about the employee of subject_employee_id
            authorize(runtime.context, state["plan"]["subject_employee_id"])
        except AccessDenied:
            return "refuse"
        return "evidence"

    def refuse(state: MayaState) -> dict:
        return {"messages": [AIMessage(REFUSAL)]}

    async def evidence(state: MayaState, runtime: Runtime[CallerContext]) -> dict:
        turn_plan = ContextPlan(**state["plan"])
        if not turn_plan.needs_operational_reads:
            return {}                               # gather_evidence always searches, so skip it completely
        _, current = split_turns(state["messages"])
        found = await gather_evidence(
            retriever, current[0].text, plan=turn_plan, caller=runtime.context
        )
        return {
            "evidence": [e.model_dump(mode="json") for e in found.evidence],
            "missing": found.missing
        }

    def select(state: MayaState) -> dict:
        allowed = select_tools(ContextPlan(**state["plan"]))
        return {"loadout": sorted(allowed & by_name.keys())}

    async def call_model(state: MayaState) -> dict:
        earlier, current = split_turns(state["messages"])
        chosen = [by_name[name] for name in state["loadout"]]
        if not chosen:
            ready = model
        elif state["rearmed"] and tool_rounds(state) == 0:
            ready = model.bind_tools(chosen, tool_choice="any")     # the retry must look
        else:
            ready = model.bind_tools(chosen)
        reply = await ready.ainvoke([
            SystemMessage(build_system_prompt(state)),
            *without_tool_calls(earlier),
            *current,
        ])
        return {"messages": [reply]}

    async def run_tools(state: MayaState, runtime: Runtime[CallerContext]) -> dict:
        caller = runtime.context

        async def run(call: dict) -> str:
            if call["name"] not in state["loadout"]:
                return "This tool is not available for this question."
            try:
                # The model chose this ID, so check it again.
                authorize(caller, call["args"].get("employee_id"))
                rows = read_rows(await by_name[call["name"]].ainvoke(call["args"]))
            except AccessDenied:
                return REFUSAL
            except Exception as error:
                return f"The tool failed: {type(error).__name__}"
            return json.dumps([row for row in rows if may_see(caller, row)], default=str)

        return {"messages": [
            ToolMessage(await run(call), tool_call_id=call["id"], name=call["name"])
            for call in state["messages"][-1].tool_calls
        ]}

    def after_model(state: MayaState) -> str:
        if state["messages"][-1].tool_calls:
            return "tools" if tool_rounds(state) <= MAX_TOOL_ROUNDS else "check"
        if state["loadout"] and tool_rounds(state) == 0 and not state["rearmed"]:
            return "rearm"
        return "check"
    
    def rearm(state: MayaState) -> dict:
        """One retry with every read tool. The first answer is removed. """
        return {
            "loadout": sorted(by_name), 
            "rearmed": True,
            "messages": [RemoveMessage(id=state["messages"][-1].id)]
        }

    def check(state: MayaState) -> dict:
        """Replace an answer that has an invented source, or that never stopped calling tools."""
        answer = state["messages"][-1]
        if not answer.tool_calls and not invented_citations(state):
            return {}
        return {"messages": [AIMessage(NO_SOURCE, id=answer.id)]}

    graph = StateGraph(MayaState, context_schema=CallerContext)
    graph.add_node("plan", plan)            # Works out what the message is about and which employee it concerns.
    graph.add_node("refuse", refuse)        # Tells the caller they don't have access, then the turn ends.
    graph.add_node("evidence", evidence)    # Searches the documents the caller may see (skipped on recall turns).
    graph.add_node("select", select)        # Picks which read-only tools the model may use for this question.
    graph.add_node("model", call_model)     # Asks the model to answer or to request tools.
    graph.add_node("tools", run_tools)      # Runs the requested tools, checking access again, and returns the results.
    graph.add_node("rearm", rearm)          # If no tool was used, removes the answer and retries once with every allowed read tool.
    graph.add_node("check", check)          # Replaces the answer if it cites an invented source or never stopped calling tools.

    graph.add_edge(START, "plan")
    # check_access:  The authorize decision: refuses before any document search or answer
    graph.add_conditional_edges("plan", check_access, ["refuse", "evidence"])
    graph.add_edge("refuse", END)
    graph.add_edge("evidence", "select")
    graph.add_edge("select", "model")
    graph.add_conditional_edges("model", after_model, ["tools", "rearm", "check"])
    graph.add_edge("tools", "model")
    graph.add_edge("rearm", "model")
    graph.add_edge("check", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())

async def ask(graph, message: str, *, caller: CallerContext, thread_id: str) -> dict:
    """Run one turn and return the final state. The answer is the last message"""
    return await graph.ainvoke(
        {"messages": [HumanMessage(message)]},
        config={"configurable": {"thread_id": thread_id}, "recursion_limit": MAX_STEPS},
        context=caller
    )
