import json 
import unittest
from pathlib import Path

from maya.policy import FALLBACK_TOOLS, LOADOUTS, READ_TOOLS, select_tools
from maya.schemas import ContextPlan

SESSIONS = Path(__file__).resolve().parent.parent / "evals" / "data" / "sessions.json"
WRITE_TOOL = "create_access_request"

def s2_turns() -> list[dict]:
    data = json.loads(SESSIONS.read_text(encoding="utf-8"))
    sessions = data if isinstance(data, list) else data["sessions"]
    return next(s for s in sessions if s["id"] == "S2-onboarding-maya")["turns"]

class ToolMatrixTest(unittest.TestCase):
    def test_expected_read_tools_are_reachable(self):
        turns = s2_turns()
        self.assertEqual(len(turns), 12)
        for turn in turns:
            # the lesson's turn 10 expects the write tool; Maya hands off instead.
            expected = set(turn["expected_tools"]) - {WRITE_TOOL}
            for intent in (turn["expected_intent"] or "other").split("|"):
                with self.subTest(turn=turn["n"], intent=intent):
                    plan = ContextPlan(
                        current_intent=intent,
                        needs_operational_reads=turn["should_use_tools"],
                    )
                    self.assertLessEqual(expected, select_tools(plan))

    def test_no_write_tool_anywhere(self):
        for name, tools in {**LOADOUTS, "fallback": FALLBACK_TOOLS}.items():
            with self.subTest(loadout=name):
                self.assertNotIn(WRITE_TOOL, tools)
                self.assertLessEqual(tools, READ_TOOLS)

    def test_recall_turns_get_no_tools(self):
        for intent in LOADOUTS:
            with self.subTest(intent=intent):
                plan = ContextPlan(current_intent=intent, needs_operational_reads=False)
                self.assertEqual(select_tools(plan), frozenset())

if __name__ == "__main__":
    unittest.main()