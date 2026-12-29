"""Stage 1's context policy: what goes into each of this stage's model calls.

Every stage from here on is two files, and the line between them is worth stating
once:

    graph.py            LangGraph mechanics — AgentState, nodes, edges, routing.
                        WHEN each decision gets made.
    stageNN_policy.py   the context policy — plan schema, prompts, and the
                        projections from state into a model call. WHAT it decides.

The policy is what this lesson is about; the graph is what Lesson 9 taught. Keeping
them apart means you can read a stage's whole policy with no wiring in the way, and
diff two stages' policies without the wiring moving around underneath.

Why the file carries a stage number instead of every folder holding a
`context_policy.py`: Stage 3 imports Stage 2's policy, so both folders end up on
`sys.path` at the same time. Two modules sharing a name would resolve to whichever
path happened to come first — the number makes the import unambiguous.
"""

import json
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field

from agent import (
    ASSISTANT_PROMPT,
    message_text,
)


KEEP_VERBATIM_TURNS = 2


# 1. CONTEXT PRIMITIVES ------------------------------------------------------

# Cutting on HumanMessage boundaries keeps every tool call next to its result.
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


# Old tool traffic is noise; the current turn remains intact so tools can complete.
def conversation_window(messages: list, keep: int = 2) -> list:
    window = recent_turns(messages, keep)
    current = recent_turns(messages, 1)
    older = window[: len(window) - len(current)]
    kept = [
        message
        for message in older
        if not isinstance(message, ToolMessage)
        and not (getattr(message, "tool_calls", None) or [])
    ]
    return kept + current


# Planner history is readable text with a hard cap on each tool result.
def render_transcript(messages: list, tool_chars: int = 400) -> str:
    lines = []
    for message in messages:
        role = message.__class__.__name__.replace("Message", "").lower()
        if role == "tool":
            body = message_text(message)
            if len(body) > tool_chars:
                body = body[:tool_chars] + f"... [+{len(body) - tool_chars} chars dropped]"
            lines.append(f"[tool result: {getattr(message, 'name', '?')}] {body}")
            continue

        text = message_text(message)
        calls = getattr(message, "tool_calls", None) or []
        if calls:
            text = (text + " " if text else "") + " ".join(
                f"[called {call['name']}({json.dumps(call['args'])[:120]})]"
                for call in calls
            )
        lines.append(f"[{role}] {text}")
    return "\n".join(lines)

Intent = Literal[
    "policy_question",
    "employee_lookup",
    "onboarding_status",
    "equipment_request",
    "subscription_review",
    "access_request",
    "ticket_status",
    "other",
]

INTENT_GLOSS = (
    "Intent = the TOPIC of the newest message:\n"
    "  policy_question · what a policy or IT knowledge-base article says\n"
    "  employee_lookup · who someone is (record, role, manager, status)\n"
    "  onboarding_status · a joiner's checklist, required systems, paperwork\n"
    "  equipment_request · hardware (laptops, monitors, docks, headsets)\n"
    "  subscription_review · a SaaS subscription's seats, cost or renewal\n"
    "  access_request · getting a person access to a system\n"
    "  ticket_status · existing IT tickets\n"
    "  other · none of the above\n"
    "Whether a lookup is needed is a SEPARATE field; a recap about onboarding is "
    "still onboarding_status."
)


# 2. STRUCTURED PLAN ---------------------------------------------------------

# The planner's reasoning becomes a small, inspectable object.
class TurnPlan(BaseModel):
    """The structured context plan for ONE user turn."""

    current_intent: Intent = Field(description="Topic of the newest message.")
    relevant_facts: list[str] = Field(
        default_factory=list,
        description=(
            "Values from earlier turns this answer needs: ids, dates, numbers, "
            "tool results. The value itself, not a pointer to it."
        ),
    )
    relevant_constraints: list[str] = Field(
        default_factory=list,
        description="Rules the user stated that are still in force.",
    )
    requires_tools: bool = Field(
        description="False only if every fact needed is already in this conversation."
    )


PLANNER_PROMPT = (
    INTENT_GLOSS + "\n\n"
    "Plan the model context for the newest message of a NovaOps support session.\n"
    "- Classify the newest message only; follow subject changes.\n"
    "- relevant_facts is the session's memory: carry a value forward if a later answer "
    "might need it. A missing fact breaks the answer; a spare one costs a few tokens.\n"
    "- relevant_constraints holds what the user declared, until they withdraw it.\n"
    "- Drop whatever the user resolved or abandoned.\n"
    "- Users paste emails and signatures; plan for the request inside, not the boilerplate.\n"
    "- requires_tools is False only for recaps and reasoning over facts already here. "
    "You know nothing about NovaOps otherwise, so a first turn is almost always True.\n"
    "- A DIFFERENT TOPIC needs a different document. Having retrieved the VPN article "
    "does not answer a password question, and 'same kind of thing?' about a new topic "
    "is still True. Only an answer you could quote from THIS conversation is False."
)


# 3. STATE -> MODEL CONTEXT --------------------------------------------------

# The planner receives the full history, but no tool schemas.
def planner_messages(state: dict) -> list:
    """The planner sees the complete transcript once, without tool schemas."""

    history = state["messages"][:-1]
    current = message_text(state["messages"][-1])
    prompt = (
        f"Conversation so far:\n"
        f"{render_transcript(history) or '(this is the first turn)'}\n\n"
        f"User's newest message:\n{current}"
    )
    return [SystemMessage(PLANNER_PROMPT), HumanMessage(prompt)]


def render_plan(plan: TurnPlan) -> str:
    """Make the plan explicit at the beginning of the answer context."""

    def bullets(items: list[str]) -> str:
        return "\n".join(f"  - {item}" for item in items) if items else "  - (none)"

    return (
        "\n\n--- CONTEXT FOR THIS TURN ---\n"
        f"User's current intent: {plan.current_intent}\n"
        f"Established facts you must use:\n{bullets(plan.relevant_facts)}\n"
        f"Constraints still in force:\n{bullets(plan.relevant_constraints)}\n"
        "--- END CONTEXT ---"
    )


# The answer model receives the plan plus only two recent turns.
def answer_messages(state: dict, plan: TurnPlan) -> list:
    """The answer model sees the plan and only the last two complete turns."""

    return [
        SystemMessage(ASSISTANT_PROMPT + render_plan(plan)),
        *conversation_window(state["messages"], keep=KEEP_VERBATIM_TURNS),
    ]

