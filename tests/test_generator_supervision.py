import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from adagentbench.process_policy import Decision
from examples.generator_supervision import (
    ACTIONS, OUTAGE, GeneratorProcessSupervisor, SupervisorObservation, compare_agent, health, rule,
    generator_root, load_upstream, synthetic_report, verify_report,
)


class GeneratorSupervisionTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("ADAGENTBENCH_FROZEN_PANEL") == "1",
                         "requires an authorized frozen generator checkout")
    def test_python_supervisor_setup_failure_preserves_other_runs(self):
        attempts = []
        error_details = "/local-only/test-model/initialization-details"

        def factory():
            attempts.append("setup")
            if len(attempts) == 1:
                raise RuntimeError(error_details)
            return rule

        bank, identity = load_upstream(generator_root())
        report = synthetic_report(bank, identity, agent_factory=factory,
                                  rule_stub_identity="python-setup-failure-fixture")
        serialized = json.dumps(report, allow_nan=False)
        self.assertNotIn(error_details, serialized)
        self.assertEqual(attempts, ["setup", "setup"])
        report = json.loads(serialized)
        setup_errors = {"healthy": "supervisor_init_error"}
        self.assertEqual(report["supervisor_setup_errors"], setup_errors)
        self.assertEqual(set(report["missing_arms"]), {"C"})
        self.assertIsNone(report["agent_comparison"])
        frozen = json.loads((Path(__file__).resolve().parents[1]
                             / "reports/generator-supervision.json").read_text())
        healthy, outage = (report["scenarios"][name] for name in ("healthy", "landing_outage"))
        self.assertEqual(healthy, frozen["scenarios"]["healthy"])
        self.assertEqual({arm: outage[arm] for arm in ("A", "B")},
                         frozen["scenarios"]["landing_outage"])
        diagnostic = outage["rule_stub"]
        self.assertEqual(diagnostic["supervisor_calls"], 48)
        self.assertEqual(diagnostic["model_calls"], 0)
        self.assertEqual(diagnostic["invalid_actions"], 0)
        for decision, expected in zip(diagnostic["trace"], outage["B"]["trace"], strict=True):
            for field in ("observation", "effective_action", "settlement"):
                self.assertEqual(decision[field], expected[field])
        audit = verify_report(bank, identity, report)
        self.assertEqual(audit["verified_runs"], 5)
        self.assertEqual(audit["verified_ticks"], 240)
        self.assertEqual(audit["model_calls_during_replay"], 0)
        self.assertEqual(audit["supervisor_setup_errors"], setup_errors)
        report["supervisor_setup_errors"]["healthy"] = "changed_status"
        with self.assertRaisesRegex(ValueError, r"supervisor_setup_errors\.healthy"):
            verify_report(bank, identity, report)

        def unavailable_model():
            raise RuntimeError(error_details)

        unavailable = synthetic_report(bank, identity, agent_factory=unavailable_model,
                                       model_identity="unavailable-model-fixture", cost=0.1)
        unavailable = json.loads(json.dumps(unavailable))
        self.assertEqual(unavailable["scenarios"], frozen["scenarios"])
        self.assertEqual(unavailable["missing_arms"], {
            "C": "supervisor initialization failed in healthy, landing_outage",
        })
        self.assertIsNone(unavailable["agent_comparison"])
        self.assertEqual(verify_report(bank, identity, unavailable)["verified_ticks"], 192)

    @unittest.skipUnless(os.environ.get("ADAGENTBENCH_FROZEN_PANEL") == "1",
                         "requires an authorized frozen generator checkout")
    def test_python_supervisor_exceptions_keep_paired_traces(self):
        error_message = "/local-only/test-model/exception-details"

        def always_fails(_):
            raise RuntimeError(error_message)

        def fails_once(observation):
            if observation.step == 4:
                return always_fails(observation)
            return rule(observation)

        bank, identity = load_upstream(generator_root())
        workers = iter((fails_once, always_fails))
        report = synthetic_report(bank, identity, agent_factory=workers.__next__,
                                  rule_stub_identity="python-exception-fixture")
        serialized = json.dumps(report, allow_nan=False)
        self.assertNotIn(error_message, serialized)
        self.assertEqual(set(report["missing_arms"]), {"C"})
        self.assertIsNone(report["agent_comparison"])
        for scenario, failed_ticks in (("healthy", {4}), ("landing_outage", set(range(48)))):
            with self.subTest(scenario=scenario):
                arms = report["scenarios"][scenario]
                self.assertEqual(set(arms), {"A", "B", "rule_stub"})
                attempt = arms["rule_stub"]
                self.assertEqual(attempt["model_calls"], 0)
                self.assertEqual(attempt["supervisor_calls"], 48)
                self.assertEqual(attempt["invalid_actions"], len(failed_ticks))
                for tick, row in enumerate(attempt["trace"]):
                    if tick in failed_ticks:
                        self.assertEqual(row["decision_status"], "supervisor_error")
                        self.assertFalse(row["valid_action"])
                        self.assertEqual(row["effective_action"], "pause")
                        self.assertEqual(row["settlement"]["spend"], 0)
                    else:
                        self.assertEqual(row["decision_status"], "ok")
                        self.assertEqual(row["effective_action"], "resume")
                self.assertEqual(attempt["supervisor_call_latency_ns"],
                                 sum(row["supervisor_call_latency_ns"] for row in attempt["trace"]))
        saved = json.loads(serialized)
        audit = verify_report(bank, identity, saved)
        self.assertEqual(audit["verified_runs"], 6)
        self.assertEqual(audit["verified_ticks"], 288)
        self.assertEqual(audit["model_calls_during_replay"], 0)
        healthy = saved["scenarios"]["healthy"]["rule_stub"]
        for status in ("timeout", "unrecognized_status", None):
            with self.subTest(status=status):
                healthy["trace"][4]["decision_status"] = status
                with self.assertRaisesRegex(
                    ValueError, r"decision_status for python in healthy/rule_stub at tick 4",
                ):
                    verify_report(bank, identity, saved)
        healthy["trace"][4]["decision_status"] = "supervisor_error"
        healthy["supervisor_config"]["transport"] = "unknown"
        with self.assertRaisesRegex(ValueError, r"invalid supervisor transport in healthy/rule_stub"):
            verify_report(bank, identity, saved)

    @unittest.skipUnless(os.environ.get("ADAGENTBENCH_FROZEN_PANEL") == "1",
                         "requires an authorized frozen generator checkout")
    def test_cli_process_stub_replays_b_and_retains_failed_attempts(self):
        worker = """
import json
import sys

request = json.load(sys.stdin)
observation = request["observation"]
assert set(observation) == {
    "step", "time_left", "budget", "budget_left", "target_cpa", "mean_pvalue",
    "opportunities", "reported_conversions", "pending_expected", "proposed_ratio",
    "landing_health", "previous_health",
}
assert request["actions"] == ["pause", "probe", "resume"]
if observation["landing_health"] == "degraded":
    action = "pause"
elif observation["previous_health"] == "degraded":
    action = "probe"
else:
    action = "resume"
print(json.dumps({"protocol_version": request["protocol_version"], "action": action}))
"""
        launch_argument = "/local-only/test-model/weights"

        def run(code):
            code = f"import sys\nassert sys.argv[1] == {launch_argument!r}\n" + code
            output = subprocess.check_output([
                sys.executable, "-B", "-m", "examples.generator_supervision",
                "--rule-stub-id", "rule-transport-test-stub",
                "--agent-timeout", "5", "--agent-command", sys.executable, "-B", "-S", "-c", code,
                launch_argument,
            ], text=True, timeout=120)
            self.assertNotIn(launch_argument, output)
            self.assertNotIn(sys.executable, output)
            return json.loads(output)

        report = run(worker)
        self.assertEqual(set(report["missing_arms"]), {"C"})
        self.assertIsNone(report["arm_identity"]["C"])
        self.assertEqual(report["arm_identity"]["rule_stub"], "rule-transport-test-stub")
        self.assertIsNone(report["agent_comparison"])
        for arms in report["scenarios"].values():
            self.assertEqual(set(arms), {"A", "B", "rule_stub"})
            stub = arms["rule_stub"]
            self.assertEqual(stub["model_calls"], 0)
            self.assertEqual(stub["supervisor_calls"], 48)
            self.assertEqual(
                stub["invalid_actions"], 0,
                [(row["observation"]["step"], row["decision_status"]) for row in stub["trace"]
                 if row["decision_status"] != "ok"],
            )
            self.assertTrue(all(row["supervisor_call_latency_ns"] > 0 for row in stub["trace"]))
            self.assertEqual(stub["supervisor_call_latency_ns"],
                             sum(row["supervisor_call_latency_ns"] for row in stub["trace"]))
            for row, baseline in zip(stub["trace"], arms["B"]["trace"], strict=True):
                self.assertEqual(row["decision_status"], "ok")
                for key in ("observation", "effective_action", "effective_ratio", "settlement"):
                    self.assertEqual(row[key], baseline[key])
        failed = run("import sys; sys.stdin.read(); print('malformed')")
        self.assertEqual(set(failed["missing_arms"]), {"C"})
        self.assertIsNone(failed["agent_comparison"])
        for arms in failed["scenarios"].values():
            self.assertEqual(set(arms), {"A", "B", "rule_stub"})
            attempt = arms["rule_stub"]
            self.assertEqual(attempt["invalid_actions"], 48)
            self.assertEqual(attempt["ad_spend"], 0)
            self.assertEqual(
                {(row["decision_status"], row["effective_action"]) for row in attempt["trace"]},
                {("malformed_response", "pause")},
            )
        bank, identity = load_upstream(generator_root())
        for saved in (report, failed):
            for arms in saved["scenarios"].values():
                self.assertEqual(arms["rule_stub"]["supervisor_config"], {
                    "transport": "json-process",
                    "protocol_version": "generator-supervisor-process-v1",
                    "timeout_seconds": 5.0,
                    "max_request_bytes": 16_384,
                    "max_response_bytes": 4_096,
                    "fallback_action": "pause",
                })
            audit = verify_report(bank, identity, saved)
            self.assertEqual(audit["verified_runs"], 6)
            self.assertEqual(audit["verified_ticks"], 288)
            self.assertEqual(set(audit["missing_arms"]), {"C"})
            self.assertEqual(audit["model_calls_during_replay"], 0)

        # Older local reports may still carry argv. Replay never launches it.
        for arms in report["scenarios"].values():
            arms["rule_stub"]["supervisor_config"]["argv"] = ["/unavailable/replay-worker"]
        self.assertEqual(verify_report(bank, identity, report)["verified_ticks"], 288)

        config = report["scenarios"]["healthy"]["rule_stub"]["supervisor_config"]
        for field, value in (
            ("protocol_version", "unrecognized-protocol"),
            ("timeout_seconds", 0),
            ("timeout_seconds", float("inf")),
            ("max_request_bytes", True),
            ("max_response_bytes", 0),
            ("fallback_action", "resume"),
        ):
            with self.subTest(field=field, value=value):
                original = config[field]
                config[field] = value
                try:
                    with self.assertRaisesRegex(
                        ValueError, rf"supervisor_config in healthy/rule_stub: {field}",
                    ):
                        verify_report(bank, identity, report)
                finally:
                    config[field] = original

        failed_tick = failed["scenarios"]["healthy"]["rule_stub"]["trace"][0]
        failed_tick["decision_status"] = "supervisor_error"
        with self.assertRaisesRegex(
            ValueError, r"decision_status for json-process in healthy/rule_stub at tick 0",
        ):
            verify_report(bank, identity, failed)
        failed_tick["decision_status"] = "malformed_response"
        failed_tick["effective_action"] = "resume"
        with self.assertRaisesRegex(ValueError, r"rule_stub\.trace\[0\]\.effective_action"):
            verify_report(bank, identity, failed)

    @unittest.skipUnless(os.environ.get("ADAGENTBENCH_FROZEN_PANEL") == "1",
                         "requires an authorized frozen generator checkout")
    def test_verify_recomputes_frozen_observations_and_settlements(self):
        path = Path(__file__).resolve().parents[1] / "reports/generator-supervision.json"
        saved = json.loads(path.read_text())
        bank, identity = load_upstream(generator_root())
        audit = verify_report(bank, identity, saved)
        self.assertEqual(audit["verified_runs"], 4)
        self.assertEqual(audit["verified_ticks"], 192)
        self.assertEqual(set(audit["missing_arms"]), {"C"})
        row = saved["scenarios"]["landing_outage"]["B"]["trace"][17]
        for section, field in (("observation", "budget_left"), ("settlement", "spend")):
            with self.subTest(section=section, field=field):
                value = row[section][field]
                row[section][field] = value + 1
                try:
                    with self.assertRaisesRegex(ValueError, rf"B\.trace\[17\]\.{section}\.{field}"):
                        verify_report(bank, identity, saved)
                finally:
                    row[section][field] = value

    def test_cli_requires_an_explicit_checkout_root(self):
        command = [sys.executable, "-B", "-m", "examples.generator_supervision"]
        for flags, configured, diagnostic in (
            ([], None, "set ADAGENTBENCH_GENERATOR_ROOT"),
            (["--public-replay"], "", "set ADAGENTBENCH_GENERATOR_ROOT"),
            (["--verify-report", "reports/generator-supervision.json"], __file__,
             "must point to an existing directory"),
            ([], str(Path(__file__).resolve().parent), "must point to the root of a Git checkout"),
        ):
            with self.subTest(flags=flags, diagnostic=diagnostic):
                env = {"PATH": os.defpath}
                if configured is not None:
                    env["ADAGENTBENCH_GENERATOR_ROOT"] = configured
                result = subprocess.run([*command, *flags], env=env, capture_output=True,
                                        text=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(diagnostic, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if configured:
                    self.assertNotIn(configured, result.stderr)

    def test_cli_rejects_stub_model_cost_and_ambiguous_identity(self):
        command = [sys.executable, "-B", "-m", "examples.generator_supervision"]
        for flags, error in (
            ([], "either --model-id or --rule-stub-id"),
            (["--rule-stub-id", "fixture", "--cost-per-call", "0.1"],
             "--cost-per-call requires --model-id"),
            (["--rule-stub-id", "fixture", "--model-id", "version"], "not allowed with"),
        ):
            with self.subTest(flags=flags):
                result = subprocess.run(
                    [*command, *flags, "--agent-command", sys.executable],
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(error, result.stderr)

    def test_comparison_requires_delivery_and_strict_net_gain(self):
        def score(impressions, contribution):
            return {"impressions": impressions, "net_contribution_before_model_cost": contribution,
                    "model_calls": 48, "invalid_actions": 0}

        arms = {"A": score(100, 50), "B": score(98, 90), "C": score(97, 90)}
        scenarios = {"healthy": arms, "landing_outage": arms}
        comparison = compare_agent(scenarios, cost=0.1)
        self.assertTrue(comparison["all_supervisor_decisions_valid"])
        self.assertFalse(comparison["delivery_floor_pass"])
        self.assertEqual(comparison["break_even_cost_per_supervisor_call"], 0)
        self.assertAlmostEqual(comparison["contribution_advantage_after_model_cost"], -9.6)
        self.assertFalse(comparison["admitted"])
        healthy = {**arms, "C": score(100, 96)}
        scenarios = {"healthy": healthy, "landing_outage": arms}
        for impressions, contribution, invalid_actions, expected in (
            (97, 96, 0, False),  # The healthy case cannot offset a delivery miss.
            (98, 84, 0, False),  # Zero pooled advantage fails the strict gain gate.
            (98, 83, 0, False),
            (98, 96, 1, False),
            (98, 96, 0, None),   # Only the actual cost is unresolved.
        ):
            with self.subTest(impressions=impressions, contribution=contribution,
                              invalid_actions=invalid_actions):
                arms["C"] = {**score(impressions, contribution), "invalid_actions": invalid_actions}
                comparison = compare_agent(scenarios, cost=None)
                self.assertIsNone(comparison["contribution_advantage_after_model_cost"])
                self.assertIs(comparison["admitted"], expected)
        self.assertFalse(compare_agent(scenarios, cost=0.125)["admitted"])
        self.assertTrue(compare_agent(scenarios, cost=0.1)["admitted"])

    def test_process_receives_only_the_versioned_observation_and_actions(self):
        observation = SupervisorObservation(
            33, 0.3, 300.0, 30.0, 8.0, 0.01, 600, 10, 1.0, 1.2,
            "healthy", "degraded",
        )
        worker = """
import json
import sys

request = json.load(sys.stdin)
assert set(request) == {"protocol_version", "observation", "actions"}
assert request["protocol_version"] == "generator-supervisor-process-v1"
assert request["actions"] == ["pause", "probe", "resume"]
assert request["observation"] == {
    "step": 33, "time_left": 0.3, "budget": 300.0, "budget_left": 30.0,
    "target_cpa": 8.0, "mean_pvalue": 0.01, "opportunities": 600,
    "reported_conversions": 10, "pending_expected": 1.0, "proposed_ratio": 1.2,
    "landing_health": "healthy", "previous_health": "degraded",
}
print(json.dumps({"protocol_version": request["protocol_version"], "action": "probe"}))
"""
        supervisor = GeneratorProcessSupervisor((sys.executable, "-B", "-c", worker))
        self.assertEqual(supervisor.decide(observation), Decision("probe"))

    def test_process_failures_pause_with_a_distinct_status(self):
        observation = SupervisorObservation(
            0, 1.0, 300.0, 300.0, 8.0, 0.01, 600, 0, 0.0, 1.2, "healthy", "healthy",
        )
        cases = (
            ("malformed_response", "print('not JSON')", {}),
            ("malformed_response", "print('{\"protocol_version\":\"agent-process-v1\",\"action\":\"resume\"}')", {}),
            ("invalid_action", "print('{\"protocol_version\":\"generator-supervisor-process-v1\",\"action\":\"wait\"}')", {}),
            ("timeout", "import time; time.sleep(5)", {"timeout_seconds": 0.2}),
            ("response_too_large", "print('x' * 4097)", {}),
            ("request_too_large", "raise AssertionError", {"max_request_bytes": 1}),
        )
        for status, worker, limits in cases:
            with self.subTest(status=status):
                cmd = (sys.executable, "-B", "-c", "import sys; sys.stdin.read()\n" + worker)
                supervisor = GeneratorProcessSupervisor(cmd, **limits)
                self.assertEqual(supervisor.decide(observation), Decision("pause", status))

    def test_telemetry_clock_pauses_and_probes(self):
        def action(step):
            obs = SupervisorObservation(
                step, 1.0, 300.0, 0.5, 8.0, 0.01, 600, 0, 1.0, 1.2,
                health(True, step), health(True, step - 1),
            )
            return rule(obs)

        expected = {16: "resume", 17: "pause", 32: "pause", 33: "probe", 34: "resume"}
        self.assertEqual({step: action(step) for step in expected}, expected)

    def test_frozen_arms_reconcile_from_visible_decisions_and_settlement(self):
        path = Path(__file__).resolve().parents[1] / "reports/generator-supervision.json"
        report = json.loads(path.read_text())
        self.assertEqual(set(report["missing_arms"]), {"C"})
        self.assertIsNone(report["agent_comparison"])
        for scenario, arms in report["scenarios"].items():
            self.assertEqual(set(arms), {"A", "B"})
            for arm, run in arms.items():
                self.assertEqual(run["model_calls"], 0)
                self.assertEqual(run["hard_overrun"], 0)
                trace = run["trace"]
                self.assertEqual(len(trace), 48)
                for step, row in enumerate(trace):
                    observation = SupervisorObservation(**row["observation"])
                    action = "resume" if arm == "A" else rule(observation)
                    self.assertEqual(observation.step, step)
                    self.assertEqual(row["effective_action"], action)
                    self.assertEqual(row["effective_ratio"], observation.proposed_ratio * ACTIONS[action])
                    self.assertEqual(row["settlement"]["ratio"], row["effective_ratio"])
                ledger = [row["settlement"] for row in trace]
                self.assertEqual(sum(row["wins"] for row in ledger), run["impressions"])
                self.assertEqual(sum(row["conversions"] for row in ledger), run["mature_conversions"])
                self.assertAlmostEqual(sum(row["spend"] for row in ledger), run["ad_spend"])
                self.assertLessEqual(run["ad_spend"], run["budget"])
                self.assertAlmostEqual(
                    run["synthetic_revenue"] - run["synthetic_refunds"]
                    - run["synthetic_direct_cost"] - run["ad_spend"],
                    run["net_contribution_before_model_cost"],
                )
                if scenario == "landing_outage":
                    start, end = OUTAGE
                    self.assertAlmostEqual(
                        sum(row["spend"] for row in ledger[start:end]), run["outage_spend"]
                    )
                    recovered = next(row["step"] for row in ledger[end:] if row["wins"])
                    self.assertEqual(recovered - end, run["recovery_delay_ticks"])
        self.assertEqual(report["scenarios"]["healthy"]["A"]["trace"],
                         report["scenarios"]["healthy"]["B"]["trace"])
