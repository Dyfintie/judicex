import importlib.util
import unittest

from judicex_memory_os.intake_workflow import build_langgraph_runner, run_intake


@unittest.skipUnless(importlib.util.find_spec("langgraph"), "Install Judicex with the [workflow] extra")
class IntakeWorkflowTests(unittest.TestCase):
    def test_langgraph_and_default_use_the_same_review_rules(self):
        run_graph = build_langgraph_runner()
        turns = [
            {"text": "My name is Asha Rao."},
            {"text": "I sent the invoice to Northstar Studio on 12 November 2026 for 18,000 rupees."},
        ]
        for answers, ended, saved, phase, follow_up in (
            (turns, False, None, "collecting", "due_date"),
            (turns + [{"text": "Payment was due on 30 November 2026."}], False, None, "ready_for_review", None),
            (turns, True, None, "lawyer_review", None),
            (turns, True, "intake-test", "saved", None),
        ):
            with self.subTest(phase=phase):
                inputs = {"turns": answers, "ended": ended, "saved": saved}
                view = run_graph(inputs)
                self.assertEqual(view, run_intake(inputs))
                self.assertEqual(view["phase"], phase)
                self.assertEqual((view["follow_up"] or {}).get("field"), follow_up)
