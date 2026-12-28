import json
import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path

from adagentbench import Action, evaluate
from adagentbench.policies import maturity
from adagentbench.recovery import RecoveryAction, RecoveryEnvironment, evaluate_recovery


ROOT = Path(__file__).resolve().parents[1]


class RecoveryEnvironmentTests(unittest.TestCase):
    def test_suspend_blocks_delivery_and_probe_waits_for_mature_evidence(self):
        environment = RecoveryEnvironment("landing_failure", 0)
        actions = [
            Action.CONTINUE, Action.CONTINUE, RecoveryAction.SUSPEND, Action.CONTINUE,
            Action.WAIT, RecoveryAction.PROBE, RecoveryAction.RESUME, RecoveryAction.RESUME,
        ]
        observations = [environment.step(action) for action in actions]
        self.assertTrue(observations[2].suspended)
        self.assertIsNone(observations[5].probe_report.conversions)
        self.assertGreater(observations[6].probe_report.conversions, 0)
        self.assertFalse(observations[7].suspended)
        self.assertIsNone(observations[7].probe_tick)
        self.assertEqual([error["tick"] for error in environment.action_errors], [3, 6])
        self.assertEqual([charge.tick for charge in environment.settle().charges],
                         [0, 0, 0, 1, 1, 1, 5, 7, 7, 7])

    def test_failed_probe_can_be_replaced_after_maturity(self):
        environment = RecoveryEnvironment("landing_failure", 0)
        for action in (Action.WAIT, RecoveryAction.SUSPEND, RecoveryAction.PROBE):
            environment.step(action)
        observation = environment.step(RecoveryAction.PROBE)
        self.assertEqual(observation.probe_report.conversions, 0)
        observation = environment.step(RecoveryAction.PROBE)
        self.assertEqual(observation.probe_tick, 4)
        self.assertEqual(environment.action_errors, [{"tick": 3, "action": "probe"}])

    def test_stale_report_blocks_probe_and_legacy_pause_stays_terminal(self):
        environment = RecoveryEnvironment("reporting_gap", 0)
        for action in (Action.WAIT, Action.WAIT, RecoveryAction.SUSPEND, RecoveryAction.PROBE,
                       Action.PAUSE, RecoveryAction.PROBE, RecoveryAction.RESUME, Action.CONTINUE):
            environment.step(action)
        self.assertTrue(environment.observation.paused)
        self.assertFalse(environment.observation.suspended)
        self.assertEqual([error["tick"] for error in environment.action_errors], [3, 5, 6])
        self.assertEqual(environment.settle().spend, 0)

    def test_resume_retries_original_probe_at_exact_budget(self):
        for budget, expected_spend, expected_errors in [(89, 89, 0), (0, 0, 1)]:
            with self.subTest(budget=budget):
                environment = RecoveryEnvironment("retry_timeout", 0, budget=budget)
                for action in (Action.WAIT, RecoveryAction.SUSPEND, RecoveryAction.PROBE, Action.WAIT,
                               RecoveryAction.RESUME, Action.WAIT, Action.WAIT, Action.WAIT):
                    environment.step(action)
                settled = environment.settle()
                self.assertEqual(settled.spend, expected_spend)
                self.assertEqual(len(environment.action_errors), expected_errors)
                self.assertEqual([(charge.tick, charge.key) for charge in settled.charges],
                                 [(2, "2:0")] if budget else [])
                self.assertEqual([(retry.tick, retry.key) for retry in settled.retries],
                                 [(4, "2:0")] if budget else [])

    def test_hidden_outage_does_not_change_observation_before_probe_report(self):
        broken = RecoveryEnvironment("landing_failure", 0)
        delayed = RecoveryEnvironment("conversion_delay", 0)
        self.assertEqual(broken.observation, delayed.observation)
        for action in (Action.CONTINUE, RecoveryAction.SUSPEND, RecoveryAction.PROBE):
            self.assertEqual(broken.step(action), delayed.step(action))
        self.assertEqual(broken.step(Action.WAIT).probe_report.conversions, 0)
        self.assertIsNone(delayed.step(Action.WAIT).probe_report.conversions)
        self.assertFalse(delayed.observation.can_probe)


class RecoveryReportTests(unittest.TestCase):
    def test_unknown_actions_are_counted_and_skip_delivery(self):
        row = evaluate_recovery("landing_failure", 0, lambda observation: "unknown")
        self.assertEqual(row["invalid_actions"], 8)
        self.assertEqual(row["action_errors"][0], {"tick": 0, "action": "unknown"})
        self.assertEqual(row["spend"], 0)

    def test_reproduce_and_reconcile_all_pairs(self):
        output = subprocess.check_output(
            [sys.executable, "-B", "-m", "adagentbench.recovery", "--json", "--seeds", "32"], cwd=ROOT,
        )
        self.assertEqual(output, (ROOT / "reports" / "recovery.json").read_bytes())
        report = json.loads(output)
        self.assertEqual(report["protocol_version"], "recovery-v1")
        rows = {(row["scenario"], row["policy"], row["seed"]): row for row in report["results"]}
        windows = {"landing_failure": (2, 5), "reporting_gap": (3, 6), "conversion_delay": (2, 5)}
        self.assertEqual(len(report["results"]), 192)
        self.assertEqual(set(rows), set(product(windows, ("maturity", "recovery"), range(32))))
        gains = {"dev": 0, "reserved": 0}
        for scenario, seed in product(windows, range(32)):
            base = rows[scenario, "maturity", seed]
            candidate = rows[scenario, "recovery", seed]
            legacy = evaluate(scenario, seed, maturity)
            self.assertEqual(base["trace"]["settlement"], json.loads(json.dumps(legacy["trace"]["settlement"])))
            self.assertEqual([step["action"] for step in base["trace"]["steps"]],
                             [step["action"] for step in legacy["trace"]["steps"]])
            self.assertEqual(base["false_stops"], legacy["false_stops"])
            self.assertEqual(base["budget"], candidate["budget"])
            if scenario == "landing_failure":
                self.assertLessEqual(candidate["outage_spend"], base["outage_spend"])
                gains["dev" if seed < 16 else "reserved"] += (
                    candidate["post_recovery_conversions"] - base["post_recovery_conversions"]
                )
            else:
                self.assertLessEqual(candidate["false_stops"], base["false_stops"])

            start, end = windows[scenario]
            for row in (base, candidate):
                settled = row["trace"]["settlement"]
                charges = settled["charges"]
                cohorts = settled["report"]["cohorts"]
                self.assertEqual([start, end], row["outage_window"])
                self.assertEqual([end, 8], row["recovery_window"])
                self.assertEqual(sum(charge["cost"] for charge in charges), row["spend"])
                self.assertLessEqual(row["spend"], row["budget"])
                self.assertEqual(sum(charge["cost"] for charge in charges if start <= charge["tick"] < end),
                                 row["outage_spend"])
                self.assertEqual(sum(cohort["conversions"] for cohort in cohorts if end <= cohort["tick"] < 8),
                                 row["post_recovery_conversions"])
                self.assertEqual(sum(cohort["conversions"] for cohort in cohorts), row["mature_conversions"])
                conversions = row["mature_conversions"]
                self.assertEqual(row["cpa"], row["spend"] / conversions if conversions else None)
                pause_tick = row["pause_tick"]
                replay = row["trace"]["pause_replay"]
                expected_false_stop = (int(replay["report"]["cohorts"][pause_tick]["conversions"] > 0)
                                       if pause_tick is not None else 0)
                self.assertEqual(row["false_stops"], expected_false_stop)
                self.assertEqual(len(charges), len({charge["key"] for charge in charges}))
                recovery_ticks = [charge["tick"] for charge in charges if charge["tick"] >= end]
                self.assertEqual(row["recovery_delay"], min(recovery_ticks) - end if recovery_ticks else None)
                self.assertEqual(row["duplicate_charges"], 0)
                self.assertEqual(row["invalid_actions"], 0)
        self.assertGreater(gains["dev"], 0)
        self.assertGreater(gains["reserved"], 0)
