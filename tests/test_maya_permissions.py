import unittest

from maya.policy import AccessDenied, access_filter, authorize
from maya.schemas import CallerContext

MAYA = "E001"
SARA_HR = CallerContext(employee_id="E004", user_group="UG_HR")
DANIEL = CallerContext(employee_id="E002", user_group="UG_REGULAR")
MAYA_SELF = CallerContext(employee_id="E001", user_group="UG_REGULAR")
AMIR_IT = CallerContext(employee_id="E006", user_group="UG_IT")

class AuthorizeTest(unittest.TestCase):
    def test_hr_can_see_mayas_documents(self):
        authorize(SARA_HR, MAYA)
    def test_employee_can_see_their_own_documents(self):
        authorize(MAYA_SELF, MAYA)
    def test_other_callers_are_denied(self):
        for caller in (DANIEL, AMIR_IT):
            with self.subTest(caller=caller.employee_id):
                with self.assertRaises(AccessDenied):
                    authorize(caller, MAYA)
    def test_general_question_are_allowed(self):
        authorize(DANIEL, None)
    def test_denial_message_reveals_nothing(self):
        with self.assertRaises(AccessDenied) as caught:
            authorize(DANIEL, MAYA)
        for secret in ("Maya", "E001", "Customer Success", "2026-08-01"):
            self.assertNotIn(secret, str(caught.exception))

class AccessFilterTest(unittest.TestCase):
    def test_filter_uses_only_the_callers_identity(self):
        sql, params = access_filter(DANIEL)
        self.assertEqual(
            sql,
            "(%(caller_group)s = ANY(audience)"
            " OR %(caller_id)s = ANY(subject_employee_ids))",
        )
        self.assertEqual(params, {"caller_group": "UG_REGULAR", "caller_id": "E002"})

    def test_caller_values_are_never_pasted_into_the_sql(self):
        sql, _ = access_filter(DANIEL)
        self.assertNotIn("E002", sql)
        self.assertNotIn("UG_REGULAR", sql)

if __name__ == "__main__":
    unittest.main()
