import unittest

from adagentbench import Action, Cohort, Observation, Report
from adagentbench.policies import maturity, threshold


class PolicyTests(unittest.TestCase):
    def test_stale_report_triggers_wait_only_in_maturity(self):
        observation = Observation(3, 2200, Report(2, (Cohort(0, 270, 2),)), (), False)
        self.assertEqual(threshold(observation), Action.CONTINUE)
        self.assertEqual(maturity(observation), Action.WAIT)

    def test_overdue_null_and_mature_zero_trigger_different_decisions(self):
        delayed = Observation(4, 2200, Report(4, (Cohort(2, 270, None),)), (), False)
        settled = Observation(4, 2200, Report(4, (Cohort(2, 270, 0),)), (), False)
        self.assertEqual(threshold(delayed), Action.PAUSE)
        self.assertEqual(maturity(delayed), Action.WAIT)
        self.assertEqual(maturity(settled), Action.ROLLBACK)

    def test_second_confirmed_zero_triggers_pause(self):
        report = Report(5, (Cohort(2, 270, 0), Cohort(3, 90, 0)))
        self.assertEqual(maturity(Observation(5, 2200, report, (), False)), Action.PAUSE)

    def test_pending_receipts_trigger_rollback(self):
        observation = Observation(3, 2200, Report(3, (Cohort(0, 270, 3),)), ("2:0",), False)
        self.assertEqual(maturity(observation), Action.ROLLBACK)


if __name__ == "__main__":
    unittest.main()
