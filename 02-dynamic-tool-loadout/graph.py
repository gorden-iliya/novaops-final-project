"""Stage 2: project conversation context and bind only this turn's tools.

Start with AgentState below, then inspect tool selection in stage02_policy.py
before returning here for the runtime flow:

    START -> plan -> select -> model[selected tools] -> tools --+
                               | no tool calls                |
                               | under-served -> rearm -------+
                               +---------------------> END
"""

import sys
from pathlib import Path
from typing import Annotated, TypedDict

STAGE_DIR = Path(__file__).resolve().parent
CODE_DIR = STAGE_DIR.parent
sys.path.insert(0, str(CODE_DIR))
sys.path.insert(0, str(CODE_DIR / "00-agent-shared"))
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
from stage02_policy import (
    TurnPlan,
    WRITE_TOOLS,
    answer_messages,
    planner_messages,
    select_tools,
)


# 1. GRAPH STATE -------------------------------------------------------------

# Stage 2 adds the selected tools and fallback status to state.
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]  # Stage 0: complete conversation
    plan: dict                              # Stage 1: current context plan
    loadout: list[str]                      # Stage 2: tools visible this turn
    rearmed: bool                           # Stage 2: fallback already used?


# Routing inspects only the current complete user turn, never older tool results.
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
    """Prevent the fallback from rearming after this turn already used a tool."""

    return any(
        isinstance(message, ToolMessage)
        for message in recent_turns(messages, keep=1)
    )


def build_graph(tools: list):
    base_model = get_model()
    by_name = {tool.name: tool for tool in tools}
    all_tool_names = sorted(by_name)
    planner = get_model().with_structured_output(TurnPlan, include_raw=True)
    bound_cache: dict[tuple, object] = {}

    # The chosen names become the schemas bound to this model call.
    def model_for(names: list[str]):
        """Bind each distinct loadout once; an empty loadout uses the plain model."""

        key = tuple(sorted(names))
        if key not in bound_cache:
            bound_cache[key] = (
                base_model.bind_tools([by_name[name] for name in key])
                if key
                else base_model
            )
        return bound_cache[key]

    # 2. PLAN AND SELECT ------------------------------------------------------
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
        """Turn the plan into this turn's toolbox.

        NOT a model call. Every other node in this graph spends a request; this one is
        a dict lookup and a permission rule, and that is the point — the model says what
        the turn is ABOUT, and deterministic code decides what it may therefore touch.
        Relevance stays reviewable, testable without an API key, and identical on every
        run. It is a node at all only because LangGraph needs one to write state.
        """

        # None means fail open to the complete catalogue; [] means no tools.
        chosen = select_tools(TurnPlan(**state["plan"]))
        loadout = all_tool_names if chosen is None else chosen
        METER.note("loadout", ",".join(loadout) or "(none)")
        return tracing.update("select", state, {"loadout": loadout, "rearmed": False})

    # 3. MODEL AND FALLBACK ---------------------------------------------------
    def call_model(state: AgentState) -> dict:
        loadout = state["loadout"]
        plan = TurnPlan(**state["plan"])
        response = invoke_answer(
            model_for(loadout), answer_messages(state, plan),
            meter=METER, exposed=loadout, catalogue=all_tool_names, state=state,
        )
        return tracing.update("model", state, {"messages": [response]})

    def rearm(state: AgentState) -> dict:
        """The recovery path for a loadout that turned out to be too narrow.

        Restricting tools creates a failure stage 01 could not have: the model finishes
        a turn without the tool it needed, because `select` never offered it. Nothing
        raises — it writes a fluent answer from no evidence, which is how a confidently
        wrong reply gets made. This node exists so a misclassified intent degrades into
        "slower and dearer" rather than "wrong".

        It costs a model call you throw away, every time it fires. That is the price of
        selecting tools at all: narrow what the model can see and you need both a signal
        that the choice was wrong and a way to widen it.
        """

        METER.bump("rearms")
        # Every READ comes back. A write comes back only if this turn had already
        # authorised it. Widening after a failure is safe for reads and dangerous for
        # writes — a retry must never be the thing that opens create_access_request.
        allowed = [
            name
            for name in all_tool_names
            if name not in WRITE_TOOLS or name in state["loadout"]
        ]
        return tracing.update("rearm", state, {
            "loadout": allowed,
            # The loop guard, and the whole reason `rearmed` is a state field: `route`
            # will not send the same turn here twice. Without it, a model that keeps
            # answering without tools bounces model -> rearm -> model until the
            # recursion limit kills the turn.
            "rearmed": True,
            # Discard the answer we just paid for. It was written without the lookup,
            # so keeping it would let the retry read it and simply agree with itself,
            # and would leave two assistant replies to one question in the transcript.
            # RemoveMessage tells the add_messages reducer to delete by id rather than
            # append — the one place in this lab where state SHRINKS. Nothing is being
            # rewritten behind the user's back: this draft was never shown.
            "messages": [RemoveMessage(id=state["messages"][-1].id)],
        })

    def route(state: AgentState) -> str:
        """Execute requested tools, or rearm a required but unserved lookup."""

        last = state["messages"][-1]
        if last.tool_calls:
            return "tools"

        plan = TurnPlan(**state["plan"])
        # The rearm signal is a DISAGREEMENT between the plan and what happened, not an
        # error anything reported. Each condition earns its place:
        #   requires_tools        the plan claimed this turn needs a lookup
        #   not rearmed           we have not already retried this turn
        #   not used_tool_this_turn   no tool ran — without this, the final answer after
        #                             a successful lookup would look like a miss too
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
    graph.add_node("plan", plan_turn)
    graph.add_node("select", select)
    graph.add_node("model", call_model)
    graph.add_node("rearm", rearm)
    graph.add_node("tools", tracing.tool_node(ToolNode(tools)))

    graph.add_edge(START, "plan")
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
    main(build_graph, "Stage 2 - expose only this turn's allowed tools.")
