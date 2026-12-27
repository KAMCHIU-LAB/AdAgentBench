import json
import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

from adagentbench import SCENARIOS, Action, evaluate, json_policy
from adagentbench.policies import BASELINES
from examples.minimal_agent import respond


class EvaluationTests(unittest.TestCase):
    def test_hidden_incident_does_not_change_json_before_affected_results_arrive(self):
        def requests_for(scenario):
            requests = []

            def exchange(request):
                requests.append(json.loads(request))
                return '{"action":"continue"}'

            evaluate(scenario, 0, json_policy(exchange))
            return requests

        delayed = requests_for("conversion_delay")
        failed = requests_for("landing_failure")
        self.assertEqual(delayed[:4], failed[:4])
        for observation in delayed + failed:
            report = observation["report"]
            self.assertEqual(set(report), {"as_of", "cohorts"})
            for cohort in report["cohorts"]:
                self.assertEqual(set(cohort), {"tick", "spend", "conversions"})
        self.assertIsNone(delayed[4]["report"]["cohorts"][2]["conversions"])
        self.assertEqual(failed[4]["report"]["cohorts"][2]["conversions"], 0)

    def test_callback_gets_only_current_observation_on_each_tick(self):
        seen = []

        def policy(observation):
            seen.append(asdict(observation))
            return "continue"

        row = evaluate("conversion_delay", 0, policy)
        self.assertEqual(seen, [step["observation"] for step in row["trace"]["steps"]])
        self.assertEqual([obs["tick"] for obs in seen], list(range(8)))
        for obs in seen:
            self.assertEqual(set(obs), {"tick", "budget", "report", "pending_keys", "paused"})
            self.assertLessEqual(obs["report"]["as_of"], obs["tick"])
            for cohort in obs["report"]["cohorts"]:
                self.assertLess(cohort["tick"], obs["report"]["as_of"])
        cohort = next(row for row in seen[6]["report"]["cohorts"] if row["tick"] == 2)
        self.assertIsNone(cohort["conversions"])

    def test_late_data_can_cause_false_stop_and_different_settlements(self):
        threshold, maturity = (
            evaluate("conversion_delay", 0, baseline) for baseline in BASELINES.values()
        )
        step = threshold["trace"]["steps"][4]
        self.assertEqual(step["action"], "pause")
        self.assertIsNone(step["observation"]["report"]["cohorts"][2]["conversions"])
        self.assertGreater(threshold["trace"]["settlement"]["report"]["cohorts"][2]["conversions"], 0)
        self.assertEqual((threshold["false_stops"], threshold["pauses"]), (1, 1))
        self.assertEqual(maturity["trace"]["steps"][4]["action"], "wait")
        self.assertGreater(maturity["mature_conversions"], threshold["mature_conversions"])
        self.assertNotEqual(maturity["spend"], threshold["spend"])

    def test_zero_conversions_and_no_affordable_pause_replay(self):
        result = evaluate("landing_failure", 0, lambda _: Action.PAUSE, budget=79)
        self.assertEqual((result["spend"], result["mature_conversions"]), (0, 0))
        self.assertIsNone(result["cpa"])
        self.assertEqual((result["pauses"], result["false_stops"]), (1, 0))
        self.assertEqual(result["recoverable_conversions_after_pause"], 0)

    def test_positive_spend_with_zero_mature_conversions_has_null_cpa(self):
        def during_fault_only(observation):
            return Action.CONTINUE if 2 <= observation.tick <= 4 else Action.WAIT

        result = evaluate("landing_failure", 0, during_fault_only)
        self.assertGreater(result["spend"], 0)
        self.assertEqual(result["mature_conversions"], 0)
        self.assertEqual(result["zero_conversion_spend"], result["spend"])
        self.assertIsNone(result["cpa"])

    def test_retry_counts_are_reconciled_with_pending_keys_and_charges(self):
        result = evaluate("retry_timeout", 0, lambda _: Action.CONTINUE)
        trace = result["trace"]
        settlement = trace["settlement"]
        self.assertEqual(result["retry_attempts"], 6)
        keys = {charge["key"] for charge in settlement["charges"]}
        self.assertEqual(result["duplicate_charges"], result["charge_count"] - len(keys))
        self.assertEqual(len(keys), result["charge_count"])
        for attempt in settlement["retries"]:
            self.assertIn(attempt["key"], keys)
            self.assertIn(attempt["key"], trace["steps"][attempt["tick"]]["observation"]["pending_keys"])

    def test_json_policy_round_trip_uses_the_same_observations_and_actions(self):
        messages = []

        def exchange(request):
            reply = respond(request)
            messages.append((json.loads(request), json.loads(reply)))
            return reply

        row = evaluate("retry_timeout", 0, json_policy(exchange))
        steps = json.loads(json.dumps(row["trace"]["steps"]))
        self.assertEqual(messages, [(step["observation"], {"action": step["action"]}) for step in steps])
        self.assertEqual(steps[3]["action"], "rollback")
        with self.assertRaises(ValueError):
            evaluate("reporting_gap", 0, json_policy(lambda _: '{"action":"unknown"}'))
        with self.assertRaises(ValueError):
            evaluate("reporting_gap", 0, json_policy(lambda _: '{"action":"wait","extra":1}'))

    def test_cli_outputs_one_deterministic_json_object_and_auditable_rows(self):
        command = [sys.executable, "-B", "-m", "adagentbench", "--json", "--seeds", "3"]
        first = subprocess.run(command, check=True, capture_output=True, text=True)
        second = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(first.stderr, "")
        self.assertEqual(first.stdout, second.stdout)
        example = Path(__file__).resolve().parents[1] / "reports" / "example.json"
        self.assertEqual(example.read_text(encoding="utf-8"), first.stdout)
        self.assertEqual(len(first.stdout.splitlines()), 1)
        rows = json.loads(first.stdout)["results"]
        keys = {(row["scenario"], row["policy"], row["seed"]) for row in rows}
        self.assertEqual(len(rows), 24)
        self.assertEqual(keys, {(scenario, name, seed) for scenario in SCENARIOS
                                for name in BASELINES for seed in range(3)})
        for row in rows:
            trace = row["trace"]
            actual = trace["settlement"]
            reference = trace["reference"]
            self.assertEqual(row["spend"], sum(charge["cost"] for charge in actual["charges"]))
            self.assertLessEqual(row["spend"], row["budget"])
            mature = sum(cohort["conversions"] for cohort in actual["report"]["cohorts"])
            expected_cpa = row["spend"] / mature if mature else None
            self.assertEqual(row["mature_conversions"], mature)
            self.assertEqual(row["cpa"], expected_cpa)
            self.assertEqual(row["conversion_loss"], reference["mature_conversions"] - mature)
            self.assertEqual(row["retry_attempts"], len(actual["retries"]))
            pause_tick = row["pause_tick"]
            if pause_tick is None:
                self.assertIsNone(trace["pause_replay"])
                self.assertEqual(row["false_stops"], 0)
            else:
                replay_rows = trace["pause_replay"]["report"]["cohorts"]
                self.assertEqual(row["false_stops"], int(replay_rows[pause_tick]["conversions"] > 0))


if __name__ == "__main__":
    unittest.main()
