import json
import unittest

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from maya.graph import NO_SOURCE, REFUSAL, ask, build_graph
from maya.planner import TurnPlan
from maya.schemas import CallerContext, Evidence, EvidenceCitation

SARA_HR = CallerContext(employee_id="E004", user_group="UG_HR")
RACHEL = CallerContext(employee_id="E010", user_group="UG_REGULAR")
PEOPLE = [
    {"employee_id": "E001", "full_name": "Maya Cohen"},
    {"employee_id": "E010", "full_name": "Rachel Stein"}
]

class FakePlanner:
    def __init__(self, turn):
        self.turn = turn

    async def ainvoke(self, messages):
        return {"parsed": self.turn, "raw": None}

class FakeModel:
    """Gives the prepared replies in order and records what it received."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []
        self.offered = []
        self.bound = []
        self.forced = []

    def bind_tools(self, tools, tool_choice=None):
        self.bound = [t.name for t in tools]
        self.forced.append(tool_choice)
        return self

    async def ainvoke(self, messages):
        self.prompts.append(messages)
        self.offered.append(self.bound)
        self.bound = []
        return self.replies.pop(0)

class FakeRetriever:
    def __init__(self):
        self.queries = []

    async def retrieve(self, query, *, caller, subject_employee_id=None, limit=5):
        self.queries.append(query)
        return [Evidence(text="Maya gets a monitor.", citation=EvidenceCitation(
            source_path="policies/equipment_policy.md",
            chunk_id="policies/equipment_policy#1"
        ))]

def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "call-1"}])

def turn(**changes):
    return TurnPlan(**{
        "current_intent": "onboarding_status", "turn_kind": "status_check",
        "subject_name": "Maya Cohen", **changes,
    })

class GraphTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.retriever = FakeRetriever()
        self.tool_calls = tool_calls = []

        @tool
        def get_employee(query: str) -> list[dict]:
            """Find employees"""
            return [p for p in PEOPLE if query.lower() in p["full_name"].lower()]

        @tool
        def list_onboarding_tasks(employee_id: str) -> list[dict]:
            """List tasks."""
            tool_calls.append(employee_id)
            return [{"task_id": "OT1", "status": "blocked"}]

        @tool
        def create_access_request(employee_id: str) -> list[dict]:
            """Write."""
            raise AssertionError("a write tool was called")

        self.tools = [get_employee, list_onboarding_tasks, create_access_request]

    async def run_turn(self, plan, model, caller=SARA_HR):
        graph = build_graph(
            tools=self.tools, retriever=self.retriever,
            planner=FakePlanner(plan), model=model,
        )
        return await ask(graph, "question", caller=caller, thread_id="t")

    async def test_answer_uses_evidence_and_a_tool(self):
        model = FakeModel(call("list_onboarding_tasks", employee_id="E001"),
                          AIMessage("done"))
        state = await self.run_turn(turn(active_constraints=["Q3 freeze"]), model)
        self.assertEqual(state["messages"][-1].text, "done")
        self.assertEqual(self.tool_calls, ["E001"])
        prompt = model.prompts[0][0].text
        self.assertIn("Q3 freeze", prompt)
        self.assertIn("policies/equipment_policy#1", prompt)

    async def test_denied_caller_stops_before_any_search_or_model_call(self):
        model = FakeModel()
        state = await self.run_turn(turn(), model, caller=RACHEL)
        self.assertEqual(state["messages"][-1].text, REFUSAL)
        self.assertEqual((self.retriever.queries, self.tool_calls, model.prompts), ([],[],[]))

    async def test_tool_call_for_someone_else_is_refused(self):
        model = FakeModel(call("list_onboarding_tasks", employee_id="E001"),
                          AIMessage("done"))
        plan = turn(subject_name="", subject_is_caller=True)
        state = await self.run_turn(plan, model, caller=RACHEL)
        self.assertEqual(self.tool_calls, [])
        self.assertIn(REFUSAL, [m.text for m in state["messages"]])

    async def test_other_employees_are_removed_from_tool_results(self):
        model = FakeModel(call("get_employee", query="a"), AIMessage("done"))
        plan = turn(subject_name="", subject_is_caller=True)
        state = await self.run_turn(plan, model, caller=RACHEL)
        result = next(m for m in state["messages"] if isinstance(m, ToolMessage))
        self.assertEqual([p["employee_id"] for p in json.loads(result.text)], ["E010"])

    async def test_missed_lookup_is_retried_once_without_a_write_tool(self):
        model = FakeModel(AIMessage("guess"), AIMessage("still no tool"))
        state = await self.run_turn(turn(), model)
        self.assertEqual(model.forced, [None, "any"])
        self.assertNotIn("guess", [m.text for m in state["messages"]])
        for offered in model.offered:
            self.assertNotIn("create_access_request", offered)

    async def test_write_tool_cannot_run_even_if_the_model_asks(self):
        model = FakeModel(call("create_access_request", employee_id="E001"),
        AIMessage("done"))
        state = await self.run_turn(turn(), model)
        self.assertIn("not available", state["messages"][-2].text)

    async def test_invented_source_is_never_shown(self):
        model = FakeModel(
            call("list_onboarding_tasks", employee_id="E001"),
            AIMessage("Weekly feedback [manager_guide/feedback#2]")
        )
        state = await self.run_turn(turn(), model)
        self.assertEqual(state["messages"][-1].text, NO_SOURCE)

    async def test_real_source_is_kept(self):
        answer = "She gets a monitor [policies/equipment_policy#1]"
        model = FakeModel(call("list_onboarding_tasks", employee_id="E001"), AIMessage(answer))
        state = await self.run_turn(turn(), model)
        self.assertEqual(state["messages"][-1].text, answer)

    async def test_endless_tool_loop_is_stopped(self):
        model = FakeModel(*[call("list_onboarding_tasks", employee_id="E001") for _ in range(10)])
        state = await self.run_turn(turn(), model)
        self.assertEqual(len(self.tool_calls), 4)
        self.assertEqual(state["messages"][-1].text, NO_SOURCE)

    async def test_recall_turn_does_no_search_and_offers_no_tools(self):
        model = FakeModel(AIMessage("2026-08-01"))
        await self.run_turn(turn(turn_kind="recall"), model)
        self.assertEqual(self.retriever.queries, [])
        self.assertEqual(model.offered, [[]])
if __name__ == "__main__":
    unittest.main()
