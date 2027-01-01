import unittest
from maya.documents import load_chunks
from maya.schemas import CallerContext
from maya.planner import (
    TOPIC_DOCUMENTS, TurnPlan, plan_turn, required_documents,
    resolve_employee, to_context_plan
)
from maya.policy import select_tools

SARA_HR = CallerContext(employee_id="E004", user_group="UG_HR")
RACHEL = CallerContext(employee_id="E010", user_group="UG_REGULAR")

class FakePlanner:
    """Returns a prepared plan instead of calling the model."""

    def __init__(self, turn):
        self.turn = turn
        self.prompt = ""

    async def ainvoke(self, messages):
        self.prompt = messages[-1].content
        return {"parsed": self.turn, "raw": None}

class FakeEmployees:
    """Stands in for the live employee records."""
    def __init__(self):
        self.people = [
            {"employee_id": "E001", "full_name": "Maya Cohen"},
            {"employee_id": "E020", "full_name": "Maya Rosen"},
            {"employee_id": "E019", "full_name": "Ben Walker"},
        ]
    async def find(self, name):
        return [p for p in self.people if name.lower() in p["full_name"].lower()]

class EmployeeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.records = FakeEmployees()

    async def resolve(self, name):
        return await resolve_employee(name, self.records.find)

    async def test_full_name_is_resolved(self):
        self.assertEqual(await self.resolve("Maya Cohen"), "E001")

    async def test_unique_first_name_is_resolved(self):
        self.assertEqual(await self.resolve("Ben"), "E019")

    async def test_shared_first_name_is_not_guessed(self):
        self.assertIsNone(await self.resolve("Maya"))

    async def test_unknown_or_empty_name_is_none(self):
        self.assertIsNone(await self.resolve("Nobody Here"))
        self.assertIsNone(await self.resolve(""))

    async def test_new_employee_is_found_without_a_restart(self):
        self.assertIsNone(await self.resolve("Dana Levy"))
        self.records.people.append({"employee_id": "E021", "full_name": "Dana Levy"})
        self.assertEqual(await self.resolve("Dana Levy"), "E021")

class PlanTest(unittest.IsolatedAsyncioTestCase):
    def test_model_cannot_choose_caller_id_or_files(self):
        self.assertEqual(set(TurnPlan.model_fields), {
            "current_intent", "subject_name", "relevant_facts",
            "active_constraints", "turn_kind", "evidence_topics",
            "subject_is_caller"
        })
    def test_every_required_document_exists(self):
        known = {chunk.source_path.split("/")[-1] for chunk in load_chunks()}
        required = required_documents(["personal_documents", *TOPIC_DOCUMENTS], "E001")
        self.assertLessEqual(set(required), known)

    def test_full_checklist_requires_the_readme_documents(self):
        self.assertLessEqual({
            "maya_cohen_offer_letter.md", "maya_cohen_onboarding_summary.md",
            "onboarding_policy.md", "equipment_policy.md", "access_management_policy.md",
            "salesforce_access_request.md", "webex_license_assignment.md",
            "laptop_provisioning.md",
        }, set(required_documents(["full_checklist"], "E001")))

    def test_personal_documents_belong_to_the_subject_only(self):
        found = required_documents(["personal_documents"], "E010")
        self.assertEqual(found, ["rachel_stein_customer_success_access_profile.md"])
        self.assertEqual(required_documents(["personal_documents"], None), [])

    def test_recall_turn_needs_no_documents_and_no_tools(self):
        plan = to_context_plan(TurnPlan(
            current_intent="onboarding_status", subject_name="Maya Cohen",
            turn_kind="recall", evidence_topics=["onboarding"]
        ), "E001")
        self.assertEqual(plan.required_evidence, [])
        self.assertEqual(select_tools(plan), frozenset())

    async def test_unreadable_plan_falls_back_to_reads_only(self):
        plan = await plan_turn(
            FakePlanner(None), "hello",  caller=SARA_HR, find_employees=FakeEmployees().find
        )
        self.assertEqual(plan.current_intent, "other")
        self.assertIsNone(plan.subject_employee_id)
        self.assertNotIn("create_access_request", select_tools(plan))

        '''
        This test checks that plan_turn puts all three pieces of text into the prompt it sends to the model.
        Why it matters: suppose Sara asks:

        "When does she start?"

        The model can't know who "she" is from that message alone. It also needs:
        - conversation: "I'm coordinating Maya Cohen's onboarding"
        - memory: "Q3 freeze applies"

        If plan_turn forgot to include them, the planner would lose track of the conversation.

        Step by step

        1. Create a fake model. It always returns the same prepared plan, and it saves the prompt it receives:
        planner = FakePlanner(TurnPlan(current_intent="other", turn_kind="recall"))
        The plan's values don't matter here. TurnPlan just requires those two fields.
        2. Call the real plan_turn with three easy-to-spot words. It builds this text:
        Session memory:
        Q3 freeze

        Conversation:
        earlier

        Newest message:
        newest
        3. The fake saves that text instead of calling Bedrock:
        self.prompt = messages[-1].content    # the last message is the HumanMessage
        4. Check that each word is in it:
        for text in ("newest", "earlier", "Q3 freeze"):
            self.assertIn(text, planner.prompt)

        If someone deleted the Conversation: line from plan_turn, "earlier" would be missing and the test would fail.

        It only proves the text was sent. It doesn't prove the real model understands it.

        ----

        is memory: "Q3 freeze applies" connected to constaint?

        Yes. They hold the same fact at two different points: memory goes into the planner, and active_constraints comes out of it.

        memory: "Q3 freeze"  ->  planner (model)  ->  active_constraints: ["Q3 SaaS spending freeze"]
            input                                              output

        Example across Sara's conversation

        1. Turn 1: Sara says "the Q3 SaaS freeze applies to anything this costs us". The planner returns:
        active_constraints = ["Q3 SaaS freeze applies to Maya's onboarding costs"]
        2. Between turns: once the conversation gets long, older messages are shortened, and important facts like the freeze are saved in memory.
        3. Turn 9: Sara asks "Given the freeze I mentioned at the start, does adding a seat need Finance?" Turn 1 may no longer be in conversation, but memory still has the freeze, so the planner can return it in active_constraints again.

        Without memory, the freeze could be lost by turn 9 and Maya might answer incorrectly.

        The differences

        ┌───────────┬──────────────────────────────────────────────────────────┬─────────────────────────────┐
        │           │                          memory                          │     active_constraints      │
        ├───────────┼──────────────────────────────────────────────────────────┼─────────────────────────────┤
        │ Direction │ Into the planner                                         │ Out of the planner          │
        ├───────────┼──────────────────────────────────────────────────────────┼─────────────────────────────┤
        │ Type      │ One text                                                 │ A list                      │
        ├───────────┼──────────────────────────────────────────────────────────┼─────────────────────────────┤
        │ Contains  │ Constraints and facts, such as the start date and Israel │ Only rules that still apply │
        ├───────────┼──────────────────────────────────────────────────────────┼─────────────────────────────┤
        │ Lasts     │ Across turns                                             │ Made again every turn       │
        └───────────┴──────────────────────────────────────────────────────────┴─────────────────────────────┘

         how do you add the constraint to the whole query context

        That happens in the graph, which isn't built yet. Right now the planner returns active_constraints and nothing uses it. In step 2, code will add it to the answering model's system prompt on every turn:

        message + memory -> planner -> ContextPlan.active_constraints
                                            |
                                            v
                    system prompt = rules + constraints + facts + evidence
                                            |
                                            v
                                    answering model

        A small function in maya/graph.py can do it. This is a sketch I haven't run:

        def build_system_prompt(plan: ContextPlan, evidence: list[Evidence]) -> str:
            constraints = "\n".join(f"- {c}" for c in plan.active_constraints) or "(none)"
            facts = "\n".join(f"- {f}" for f in plan.relevant_facts) or "(none)"
            sources = "\n\n".join(
                f"[{e.citation.chunk_id}]\n{e.text}" for e in evidence
            ) or "(none)"
            return (
                f"{ANSWER_RULES}\n\n"
                f"Constraints that still apply:\n{constraints}\n\n"
                f"Known facts:\n{facts}\n\n"
                f"Evidence (cite the id in brackets):\n{sources}"
            )

        ANSWER_RULES will be a fixed text, such as "Answer only from the evidence and tool results, and cite every claim."

        The model node then uses it:

        system = build_system_prompt(state["plan"], state["evidence"])
        response = await model.ainvoke([SystemMessage(system), *state["messages"]])

        On turn 9, "does adding a seat need Finance?", the model would see something like:

        Constraints that still apply:
        - Q3 SaaS spending freeze

        Known facts:
        - Maya Cohen starts 2026-08-01
        - Location: Israel

        Evidence (cite the id in brackets):
        [memos/saas_renewal_freeze_q3#0]
        ...the memo text, with the USD 7,500 threshold...
                
        '''

    async def test_memory_and_conversation_reach_the_planner(self):
        planner = FakePlanner(TurnPlan(current_intent="other", turn_kind="recall"))
        await plan_turn(
            planner, "newest", caller=SARA_HR, find_employees=FakeEmployees().find,
            conversation="earlier", memory="Q3 freeze"
        )
        for text in ("newest", "earlier", "Q3 freeze"):
            self.assertIn(text, planner.prompt)

    async def test_my_means_the_caller(self):
        turn = TurnPlan(
            current_intent="ticket_status", turn_kind="status_check", subject_is_caller=True
        )
        plan = await plan_turn(
            FakePlanner(turn), "What is the status of my ticket?",
            caller=RACHEL, find_employees=FakeEmployees().find
        )
        self.assertEqual(plan.subject_employee_id, "E010")

    async def test_someone_else_is_never_replaced_by_the_caller(self):
        turn = TurnPlan(
            current_intent = "employee_lookup", turn_kind="question", subject_name="Maya"
        )
        plan = await plan_turn(
            FakePlanner(turn), "Who is Maya?",
            caller=RACHEL, find_employees=FakeEmployees().find
        )
        self.assertIsNone(plan.subject_employee_id) # two Mayas, so no guess

    def test_drafting_text_needs_no_documents_and_no_tools(self):
        plan = to_context_plan(TurnPlan(
            current_intent="access_request", turn_kind="from_conversation",
            evidence_topics=["webex"]
        ), "E010")
        self.assertEqual(plan.required_evidence, [])
        self.assertEqual(select_tools(plan), frozenset())

if __name__ == "__main__":
    unittest.main()