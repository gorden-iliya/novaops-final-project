"""Stage 1: plan the turn, then project state into a smaller model context.

Start with AgentState below, then inspect the context projections in
stage01_policy.py before returning here for the runtime flow:

    START -> plan -> model[all tools + projected context] -> tools --+
                         | no tool calls                       |
                         +-----------------> END <-------------+
"""

import sys
from pathlib import Path
from typing import Annotated, TypedDict

STAGE_DIR = Path(__file__).resolve().parent
CODE_DIR = STAGE_DIR.parent
sys.path.insert(0, str(CODE_DIR))
sys.path.insert(0, str(CODE_DIR / "00-agent-shared"))
sys.path.insert(0, str(STAGE_DIR))

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

import tracing
from agent import get_model, invoke_answer, invoke_structured
from evals.runner import main
from evals.tokens import METER
from stage01_policy import TurnPlan, answer_messages, planner_messages


# 1. GRAPH STATE -------------------------------------------------------------

# The graph keeps everything; each node chooses what it reads.
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]  # complete conversation, accumulated
    plan: dict                              # current turn's plan, overwritten


def build_graph(tools: list):
    # Stage 1 still exposes the complete tool catalogue to the answer model.
    model = get_model().bind_tools(tools)
    all_tool_names = [tool.name for tool in tools]

    # include_raw preserves usage metadata so planning cost remains measurable.
    planner = get_model().with_structured_output(TurnPlan, include_raw=True)

    # 2. PLAN THE TURN --------------------------------------------------------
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

    # 3. ANSWER FROM THE PROJECTED CONTEXT -----------------------------------
    def call_model(state: AgentState) -> dict:
        plan = TurnPlan(**state["plan"])
        response = invoke_answer(
            model, answer_messages(state, plan),
            meter=METER, exposed=all_tool_names, catalogue=all_tool_names, state=state,
        )
        return tracing.update("model", state, {"messages": [response]})

    def should_continue(state: AgentState) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    # 4. GRAPH WIRING ---------------------------------------------------------
    graph = StateGraph(AgentState)
    graph.add_node("plan", plan_turn)
    graph.add_node("model", call_model)
    graph.add_node("tools", tracing.tool_node(ToolNode(tools)))

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "model")
    graph.add_conditional_edges(
        "model",
        should_continue,
        {"tools": "tools", END: END},
    )
    graph.add_edge("tools", "model")

    return graph.compile(checkpointer=InMemorySaver())


if __name__ == "__main__":
    tracing.enable_from_argv()  # --trace: narrate every state change
    main(build_graph, "Stage 1 - plan each turn and project its context.")
