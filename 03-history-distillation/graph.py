"""Stage 3: Stage 2 plus bounded planner history and structured memory.

Start with AgentState below. Then inspect the new memory capability in
stage03_policy.py; it visibly imports the unchanged Stage 2 policy.

    START -> needs distillation? -> distil -> plan -> select -> model -> tools
                | no                         ^
                +----------------------------+
"""

import sys
from pathlib import Path
from typing import Annotated, TypedDict

STAGE_DIR = Path(__file__).resolve().parent
CODE_DIR = STAGE_DIR.parent
STAGE_2_DIR = CODE_DIR / "02-dynamic-tool-loadout"
sys.path.insert(0, str(CODE_DIR))
sys.path.insert(0, str(CODE_DIR / "00-agent-shared"))
sys.path.insert(0, str(STAGE_2_DIR))
sys.path.insert(0, str(STAGE_DIR))

from langchain_core.messages import HumanMessage, RemoveMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

import tracing
from agent import get_model, invoke_answer, invoke_structured
from evals.runner import main
from evals.tokens import METER
from stage03_policy import (
    ConversationMemory,
    TurnPlan,
    WRITE_TOOLS,
    answer_messages,
    distiller_messages,
    memory_is_safe,
    needs_distillation,
    planner_messages,
    select_tools,
)


# 1. GRAPH STATE -------------------------------------------------------------

# The state shows exactly which capability each stage added.
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]  # Stage 0: complete conversation
    plan: dict                              # Stage 1: current context plan
    loadout: list[str]                      # Stage 2: tools visible this turn
    rearmed: bool                           # Stage 2: fallback already used?
    memory: dict                            # Stage 3: durable structured memory
    distilled_upto: int                     # Stage 3: memory/history boundary


# The Stage 2 fallback check: did any tool run since the user's last message?
def recent_turns(messages: list, keep: int = 2) -> list:
    boundaries = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, HumanMessage)
    ]
    if not boundaries:
        return list(messages)
    start = boundaries[-keep] if len(boundaries) >= keep else boundaries[0]
    return list(messages[start:])


def used_tool_this_turn(messages: list) -> bool:
    return any(
        isinstance(message, ToolMessage)
        for message in recent_turns(messages, keep=1)
    )


def build_graph(tools: list):
    base_model = get_model()
    by_name = {tool.name: tool for tool in tools}
    all_tool_names = sorted(by_name)
    planner = get_model().with_structured_output(TurnPlan, include_raw=True)
    distiller = get_model().with_structured_output(
        ConversationMemory,
        include_raw=True,
    )
    bound_cache: dict[tuple, object] = {}

    def model_for(names: list[str]):
        key = tuple(sorted(names))
        if key not in bound_cache:
            bound_cache[key] = (
                base_model.bind_tools([by_name[name] for name in key])
                if key
                else base_model
            )
        return bound_cache[key]

    # 2. DISTIL DURABLE MEMORY ------------------------------------------------
    async def distil(state: AgentState) -> dict:
        covered = state.get("distilled_upto", 0)
        fresh = state["messages"][covered:]
        tracing.trace("distil", f"{len(fresh)} messages since the boundary → distilling")
        result = await invoke_structured(
            distiller, distiller_messages(state),
            node="distil", kind="distil", meter=METER, state=state,
        )
        updated = result["parsed"]

        # Use new memory only after the safety check passes.
        if updated is None or not memory_is_safe(state.get("memory") or {}, updated):
            # Preserve old memory and raw history. The safe failure mode is Stage 2 cost.
            METER.note("distil", "REJECTED")
            tracing.trace("distil", "REJECTED — memory and raw history both kept")
            return tracing.update("distil", state, {})

        METER.note("distil", f"ok/{len(fresh)}msg")
        # Note what this does NOT do: it never deletes a message. Distillation changes
        # what gets SENT, and the raw history stays in state — so a summary that loses
        # something costs tokens on the next turn rather than costing the evidence.
        return tracing.update("distil", state, {
            "memory": updated.model_dump(),
            "distilled_upto": len(state["messages"]),
        })

    # 3. INHERITED PLAN, SELECT, MODEL, FALLBACK -----------------------------
    async def plan_turn(state: AgentState) -> dict:
        result = await invoke_structured(
            planner, planner_messages(state),
            node="plan", kind="plan", meter=METER, state=state,
        )
        plan = result["parsed"] or TurnPlan(
            current_intent="other",
            requires_tools=True,
        )
        METER.note("intent", plan.current_intent)
        return tracing.update("plan", state, {"plan": plan.model_dump()})

    def select(state: AgentState) -> dict:
        """Unchanged from Stage 2, including the part worth remembering: this is the one
        node in the graph that spends no model call — deterministic code, not the model,
        decides which tools the turn may touch."""

        chosen = select_tools(TurnPlan(**state["plan"]))
        loadout = all_tool_names if chosen is None else chosen
        return tracing.update("select", state, {"loadout": loadout, "rearmed": False})

    def call_model(state: AgentState) -> dict:
        loadout = state["loadout"]
        plan = TurnPlan(**state["plan"])
        response = invoke_answer(
            model_for(loadout), answer_messages(state, plan),
            meter=METER, exposed=loadout, catalogue=all_tool_names, state=state,
        )
        return tracing.update("model", state, {"messages": [response]})

    def rearm(state: AgentState) -> dict:
        """Unchanged from Stage 2, whose `rearm` explains the three moves it makes:
        reopen reads but never a write, guard against a second retry, and delete the
        answer that was produced without the lookup."""

        METER.bump("rearms")
        allowed = [
            name
            for name in all_tool_names
            if name not in WRITE_TOOLS or name in state["loadout"]
        ]
        return tracing.update("rearm", state, {
            "loadout": allowed,
            "rearmed": True,
            "messages": [RemoveMessage(id=state["messages"][-1].id)],
        })

    def route(state: AgentState) -> str:
        """Unchanged from Stage 2. Note that distillation does not disturb it: the
        fallback check reads only the CURRENT turn, which is never distilled away."""

        last = state["messages"][-1]
        if last.tool_calls:
            return "tools"

        plan = TurnPlan(**state["plan"])
        lookup_was_missed = (
            plan.requires_tools
            and not state["rearmed"]
            and not used_tool_this_turn(state["messages"])
        )
        destination = "rearm" if lookup_was_missed else END
        tracing.trace("router", f"no tool calls → {destination}")
        return destination

    # 4. GRAPH WIRING ---------------------------------------------------------
    graph = StateGraph(AgentState)
    graph.add_node("distil", distil)
    graph.add_node("plan", plan_turn)
    graph.add_node("select", select)
    graph.add_node("model", call_model)
    graph.add_node("rearm", rearm)
    graph.add_node("tools", tracing.tool_node(ToolNode(tools)))

    # Distillation costs nothing until a threshold is crossed.
    graph.add_conditional_edges(
        START,
        lambda state: "distil" if needs_distillation(state) else "plan",
        {"distil": "distil", "plan": "plan"},
    )
    graph.add_edge("distil", "plan")
    graph.add_edge("plan", "select")
    graph.add_edge("select", "model")
    graph.add_conditional_edges(
        "model",
        route,
        {"tools": "tools", "rearm": "rearm", END: END},
    )
    graph.add_edge("rearm", "model")
    graph.add_edge("tools", "model")

    return graph.compile(checkpointer=InMemorySaver())


if __name__ == "__main__":
    tracing.enable_from_argv()  # --trace: narrate every state change
    main(build_graph, "Stage 3 - distil old history into structured memory.")
