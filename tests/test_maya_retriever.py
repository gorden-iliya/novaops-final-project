import unittest

from maya.database import connect
from maya.policy import AccessDenied
from maya.postgres_retriever import PostgresEvidenceRetriever, search_chunks
from maya.reranker import parse_scores
from maya.schemas import CallerContext

SARA_HR = CallerContext(employee_id="E004", user_group="UG_HR")
DANIEL = CallerContext(employee_id="E002", user_group="UG_REGULAR")
ANY_VECTOR = [1.0] * 1024

def row(name, number=0):
    return {
        "chunk_id": f"{name}#{number}", "source_path": f"{name}.md",
        "section": "Overview", "text": name, "updated_on": None,
    }

class RetrieverText(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []

    def build(self, rows=(), scores=None):
        def embed(query):
            self.calls.append("embed")
            return ANY_VECTOR

        def search(caller, subject, vector):
            self.calls.append("search")
            return list(rows)

        return PostgresEvidenceRetriever(
            embed=embed, search=search, rerank=lambda query, texts: scores or {}
        )

    async def test_denies_caller_never_reaches_the_search(self):
        retriever = self.build(rows=[row("maya_cohen_offer_letter")])
        with self.assertRaises(AccessDenied):
            await retriever.retrieve("Maya's role?", caller=DANIEL, subject_employee_id="E001")
        self.assertEqual(self.calls, [])

    async def test_best_scores_come_first_with_citations(self):
        retriever = self.build([row("a"), row("b"), row("c")], {0: 0.4, 1: 0.9, 2: 0.1})
        found = await retriever.retrieve("q", caller=SARA_HR)
        self.assertEqual([e.citation.chunk_id for e in found], ["b#0", "a#0"])

    async def test_one_document_cannot_fill_the_results(self):
        rows = [row("a", 0), row("a", 1), row("a", 2), row("b")]
        retriever = self.build(rows, {0: 0.9, 1: 0.9, 2: 0.9, 3: 0.5})
        found = await retriever.retrieve("q", caller=SARA_HR)
        self.assertEqual([e.citation.chunk_id for e in found], ["a#0", "a#1", "b#0"])

    async def test_unusable_rerank_reply_keeps_the_search_order(self):
        retriever = self.build([row("a"), row("b"), row("c")])
        with self.assertLogs("maya.postgres_retriever", level="WARNING"):
            found = await retriever.retrieve("q", caller=SARA_HR, limit=2)
        self.assertEqual([e.citation.chunk_id for e in found], ["a#0", "b#0"])

    def test_bad_scores_are_ignored(self):
        scores = [{"index": 0, "score": 0.8}, {"index": 9, "score": 1}, {"score": 1}, "x"]
        self.assertEqual(parse_scores(scores, 2), {0: 0.8})
        self.assertEqual(parse_scores(None, 2), {})

class DatabaseAccessTest(unittest.TestCase):
    """Uses the real database, but no model calls."""

    @classmethod
    def setUpClass(cls):
        try:
            connect().close()
        except Exception as error:
            raise unittest.SkipTest(f"Database not available: {error}")

    def paths(self, caller, subject=None):
        return {r["source_path"] for r in search_chunks(caller, subject, ANY_VECTOR, 1000)}

    def test_hr_finds_mayas_documents(self):
        paths = self.paths(SARA_HR, "E001")
        self.assertIn("employment/maya_cohen_offer_letter.md", paths)
        self.assertIn("policies/onboarding_policy.md", paths)

    def test_searching_for_maya_exludes_other_employees(self):
        paths = self.paths(SARA_HR, "E001")
        self.assertFalse([p for p in paths if "rachel" in p or "ben_walker" in p])

    def test_regular_employee_gets_no_employment_documents(self):
        paths = self.paths(DANIEL)
        self.assertTrue(paths)
        self.assertFalse([p for p in paths if p.startswith("employment/")])

if __name__ == "__main__":
    unittest.main()

