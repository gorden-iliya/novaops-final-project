import unittest

from maya.evidence import gather_evidence, refine_query
from maya.policy import AccessDenied, authorize
from maya.schemas import CallerContext, ContextPlan, Evidence, EvidenceCitation 

SARA_HR = CallerContext(employee_id="E004", user_group="UG_HR")
DANIEL = CallerContext(employee_id="E002", user_group="UG_REGULAR")

def chunk(name, number=0):
    return Evidence(
        text=name,
        citation=EvidenceCitation(source_path=f"policies/{name}", chunk_id=f"{name}#{number}"),
    )

def plan(*required):
    return ContextPlan(
        current_intent="onboarding_status",
        subject_employee_id="E001",
        required_evidence=list(required),
        needs_operational_reads=False
    )

class FakeRetriever:
    """Returns the prepared answers in order and records every search."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.queries = []
        self.scopes = []

    async def retrieve(self, query, *, caller, subject_employee_id=None, limit=5):
        authorize(caller, subject_employee_id)
        self.queries.append(query)
        self.scopes.append((caller, subject_employee_id))
        return list(self.answers.pop(0))

class GatherEvidenceTest(unittest.IsolatedAsyncioTestCase):
    async def test_one_search_when_nothing_is_missing(self):
        retriever = FakeRetriever([chunk("onboarding_policy.md")])
        result = await gather_evidence(
            retriever, "q", plan=plan("onboarding_policy.md"), caller=SARA_HR
        )
        self.assertEqual(retriever.queries, ["q"])
        self.assertFalse(result.refined)

    async def test_no_required_evidence_means_no_second_search(self):
        retriever = FakeRetriever([])
        result = await gather_evidence(retriever, "q", plan=plan(), caller=SARA_HR)
        self.assertEqual(retriever.queries, ["q"])
        self.assertEqual(result.missing, [])

    async def test_second_search_asks_only_for_what_is_missing(self):
        first, second = chunk("onboarding_policy.md"), chunk("equipment_policy.md")
        retriever = FakeRetriever([first], [first, second])
        result = await gather_evidence(
            retriever, "q",
            plan=plan("onboarding_policy.md", "equipment_policy.md"), caller=SARA_HR
        )
        self.assertEqual(retriever.queries, ["q", "equipment policy"])
        self.assertEqual(result.evidence, [first, second]) # no duplication
        self.assertEqual(result.missing, [])
        self.assertTrue(result.refined)

    async def test_never_a_third_search(self):
        retriever = FakeRetriever([], [], [chunk("equipment_policy.md")])
        result = await gather_evidence(
            retriever, "q", plan=plan("equipment_policy.md"), caller=SARA_HR
        )
        self.assertEqual(len(retriever.queries), 2)
        self.assertEqual(result.missing, ["equipment_policy.md"])

    async def test_both_searches_use_the_same_caller_and_employee(self):
        retriever = FakeRetriever([], [])
        await gather_evidence(
            retriever, "q", plan=plan("equipment_policy.md"), caller=SARA_HR
        )
        self.assertEqual(retriever.scopes, [(SARA_HR, "E001")] * 2)

    async def test_denied_caller_gets_no_search_and_no_hint(self):
        retriever = FakeRetriever([chunk("maya_cohen_offer_letter.md")])
        with self.assertRaises(AccessDenied) as denied:
            await gather_evidence(
                retriever, "Maya's role?",
                plan=plan("maya_cohen_offer_letter.md"), caller=DANIEL
            )
        self.assertEqual(retriever.queries, [])
        self.assertNotIn("offer", str(denied.exception))

    async def test_refined_query_uses_readable_names(self):
        self.assertEqual(
            refine_query(["onboarding_policy.md", "equipment_policy.md"]),
            "onboarding policy, equipment policy"
        )