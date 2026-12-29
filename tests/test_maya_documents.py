import unittest
from datetime import date

from maya.documents import load_chunks

class DocumentsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chunks = load_chunks()
    def find(self, name):
        found = [c for c in self.chunks if c.source_path.endswith(name)]
        self.assertTrue(found, f"{name} was not loaded")
        return found
    def test_all_four_collections_are_loaded(self):
        self.assertEqual(
            {c.collection for c in self.chunks},
            {"policy", "it_kb", "memo", "employment"},
        )

    def test_chunk_ids_are_unique(self):
        ids = [c.chunk_id for c in self.chunks]
        self.assertEqual(len(ids), len(set(ids)))

    def test_employment_documents_are_hr_only_and_have_a_subject(self):
        for chunk in self.chunks:
            if chunk.collection == "employment":
                with self.subTest(chunk=chunk.chunk_id):
                    self.assertEqual(chunk.audience, ["UG_HR"])
                    self.assertTrue(chunk.subject_employee_ids)

    def test_mayas_offer_letter_is_about_maya(self):
        for chunk in self.find("maya_cohen_offer_letter.md"):
            self.assertEqual(chunk.subject_employee_ids, ["E001"])

    def test_documents_open_to_everyone_never_mention_maya(self):
        for chunk in self.chunks:
            if "UG_REGULAR" in chunk.audience:
                with self.subTest(chunk=chunk.chunk_id):
                    self.assertNotIn("Maya", chunk.text)

    def test_dates_are_read_when_present(self):
        self.assertEqual(self.find("saas_renewal_freeze_q3.md")[0].updated_on, date(2026, 6, 25))
        self.assertIsNone(self.find("maya_cohen_offer_letter.md")[0].updated_on)

    def test_documents_are_split_into_sections(self):
        for chunk in self.chunks:
            with self.subTest(chunk=chunk.chunk_id):
                self.assertTrue(chunk.text)
        sections = [c.section for c in self.find("/onboarding_policy.md")]
        self.assertIn("Role-based baseline access", sections)

if __name__ == "__main__":
    unittest.main()