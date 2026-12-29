"""Only the policy Stage 3 adds: bounded planning history and durable memory.

Same two-file split as Stages 1 and 2 — `graph.py` holds the mechanics, this file
holds the policy. Stage 1's header explains the split.

Stage 3 reuses Stage 2's TurnPlan, answer context, and tool-selection policy, and it
IMPORTS them rather than copying. So "each stage adds one capability" is enforced by
the code instead of by discipline, and what is new in Stage 3 is exactly what this
file contains — you are not asked to diff 150 unchanged lines to find it.

**Trade-off:** Stage 2 copies its inherited policy and Stage 3 imports it, which are
the two honest answers to the same question. Copying gives you a file that reads on
its own but can silently drift from its parent; importing gives you a short file that
cannot drift, at the cost of one hop to `02-dynamic-tool-loadout/stage02_policy.py`
when you want the whole policy in front of you at once.
"""

import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
STAGE_2_DIR = CODE_DIR / "02-dynamic-tool-loadout"
sys.path.insert(0, str(CODE_DIR))
sys.path.insert(0, str(CODE_DIR / "00-agent-shared"))
sys.path.insert(0, str(STAGE_2_DIR))

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from agent import message_text
from evals.tokens import estimate_tokens
from stage02_policy import (  # unchanged capabilities inherited from Stage 2
    KEEP_VERBATIM_TURNS,
    PLANNER_PROMPT as STAGE_2_PLANNER_PROMPT,
    TurnPlan as Stage2TurnPlan,
    WRITE_TOOLS,
    answer_messages,
    render_transcript,
    select_tools,
)


DISTIL_AFTER_MESSAGES = 12
DISTIL_AFTER_TOKENS = 2500


class TurnPlan(Stage2TurnPlan):
    """Unchanged from stage 02 — what THIS turn needs."""


# 1. STRUCTURED DURABLE MEMORY ----------------------------------------------

# Named fields preserve important facts better than free-form prose.
class ConversationMemory(BaseModel):
    """What survives when the messages do not.

    Five named fields rather than one summary string. A summary blurs them together,
    and blurring is exactly how "don't file anything until I say so" becomes "the
    user discussed filing procedures". Named fields give the summarizer somewhere
    specific to put each kind of thing, and give you somewhere specific to check.
    """

    current_intent: str = Field(description="What the session is about NOW.")
    important_facts: list[str] = Field(
        default_factory=list,
        description="Durable values later turns may need: ids, names, dates, numbers.",
    )
    active_constraints: list[str] = Field(
        default_factory=list,
        description=(
            "Rules the user imposed that are STILL in force. Never drop one unless "
            "the user withdrew it."
        ),
    )
    decisions: list[str] = Field(
        default_factory=list,
        description="Conclusions reached and actions taken, including things closed.",
    )
    unresolved_items: list[str] = Field(
        default_factory=list,
        description="Open questions and outstanding work. These must survive.",
    )


PLANNER_PROMPT = (
    STAGE_2_PLANNER_PROMPT
    + "\n- You are given distilled memory plus the raw conversation since it was written. "
      "The memory's topic is the session's history, not this turn.\n"
    + "- Checklists, seat counts, tickets and inventory in memory are a SNAPSHOT; if the "
      "user asks what the state is NOW, requires_tools is True."
)

DISTIL_PROMPT = (
    "You maintain the durable memory of a long support conversation.\n"
    "You are given the memory so far and the conversation since it was last updated. "
    "Return the UPDATED memory.\n\n"
    "Rules:\n"
    "- Carry every still-relevant item forward. This memory replaces the raw messages, "
    "so anything you omit is gone.\n"
    "- Keep concrete values (E001, 2026-08-01, 42 of 40 seats), not descriptions of them.\n"
    "- NEVER silently drop an active constraint. Move it to decisions only if the user "
    "explicitly withdrew or satisfied it.\n"
    "- Move a topic the user closed into decisions, and drop its raw detail.\n"
    "- unresolved_items must keep anything still outstanding.\n"
    "- Be compact. This is a working memory, not minutes."
)


# 2. WHEN TO DISTIL, AND WHETHER TO TRUST THE RESULT -------------------------

# Either threshold can trigger a memory update.
def needs_distillation(state: dict) -> bool:
    """Distil when fresh history crosses either the message or token threshold."""

    fresh = state["messages"][state.get("distilled_upto", 0):]
    return (
        len(fresh) >= DISTIL_AFTER_MESSAGES
        or estimate_tokens(render_transcript(fresh)) >= DISTIL_AFTER_TOKENS
    )


# Rejected memory leaves the raw history available—nothing is lost.
def memory_is_safe(old: dict, new: ConversationMemory) -> bool:
    """Reject empty memory or a result that silently drops active constraints."""

    if not (new.important_facts or new.decisions or new.unresolved_items):
        return False
    return len(new.active_constraints) >= len(old.get("active_constraints", []))


# 3. STATE -> DISTILLER AND PLANNER CONTEXT ---------------------------------

def render_memory(memory: dict) -> str:
    if not memory:
        return "(nothing distilled yet)"
    memory_model = ConversationMemory(**memory)

    def bullets(items: list[str]) -> str:
        return "\n".join(f"  - {item}" for item in items) if items else "  - (none)"

    return (
        f"Session is about: {memory_model.current_intent}\n"
        f"Established facts:\n{bullets(memory_model.important_facts)}\n"
        f"Constraints in force:\n{bullets(memory_model.active_constraints)}\n"
        f"Decisions made:\n{bullets(memory_model.decisions)}\n"
        f"Still open:\n{bullets(memory_model.unresolved_items)}"
    )


def distiller_messages(state: dict) -> list:
    """Give the distiller old memory plus everything not yet represented by it."""

    covered = state.get("distilled_upto", 0)
    fresh = state["messages"][covered:]
    prompt = (
        f"Memory so far:\n{render_memory(state.get('memory') or {})}\n\n"
        f"Conversation since then:\n{render_transcript(fresh)}"
    )
    return [SystemMessage(DISTIL_PROMPT), HumanMessage(prompt)]


# This bounded slice is what stops planner context from growing forever.
def planner_messages(state: dict) -> list:
    """Bound planner growth: durable memory + only post-distillation messages."""

    covered = state.get("distilled_upto", 0)
    fresh = state["messages"][covered:-1]
    prompt = (
        f"Session memory:\n{render_memory(state.get('memory') or {})}\n\n"
        f"Conversation since then:\n{render_transcript(fresh) or '(nothing new)'}\n\n"
        f"User's newest message:\n{message_text(state['messages'][-1])}"
    )
    return [SystemMessage(PLANNER_PROMPT), HumanMessage(prompt)]


# Re-exported Stage 2 names make graph.py's inherited capabilities explicit.
__all__ = [
    "ConversationMemory",
    "KEEP_VERBATIM_TURNS",
    "TurnPlan",
    "WRITE_TOOLS",
    "answer_messages",
    "distiller_messages",
    "memory_is_safe",
    "needs_distillation",
    "planner_messages",
    "select_tools",
]
