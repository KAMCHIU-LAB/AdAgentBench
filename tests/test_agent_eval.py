import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from io import StringIO
from unittest.mock import patch

from adagentbench.agent_eval import evaluate_agent_case, main
from adagentbench.environment import Action, Environment
from adagentbench.policies import maturity
from adagentbench.process_policy import PROTOCOL_VERSION, Decision, ProcessPolicy
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import SCENARIOS, evaluate_case, make_case


def python_policy(code, **limits):
    return ProcessPolicy((sys.executable, "-B", "-c", code), **limits)


def reply_policy(output, **limits):
    code = f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({output!r})"
    return python_policy(code, **limits)


class ProcessPolicyTest(unittest.TestCase):
    def setUp(self):
        self.observation = make_case("compound_failure", 37).environment().observation

    def test_request_contains_only_visible_fields_and_protocol(self):
        expected = json.dumps({
            "protocol_version": PROTOCOL_VERSION,
            "observation": asdict(self.observation),
            "actions": (*Action, *RecoveryAction),
        }, separators=(",", ":")) + "\n"
        code = (
            f"import sys; assert sys.stdin.buffer.read() == {expected.encode()!r}; "
            f"print({json.dumps(dict(protocol_version=PROTOCOL_VERSION, action='continue'))!r})"
        )
        self.assertEqual(python_policy(code).decide(self.observation), Decision(Action.CONTINUE))
        probe = json.dumps(dict(protocol_version=PROTOCOL_VERSION, action="probe")).encode()
        self.assertEqual(reply_policy(probe).decide(self.observation), Decision("probe"))
        self.assertEqual(reply_policy(probe).decide(Environment("landing_failure", 0).observation),
                         Decision(Action.WAIT, "invalid_action"))

    def test_request_limit_is_checked_before_launch(self):
        missing = ("/__adagentbench_nonexistent__/policy",)
        self.assertEqual(ProcessPolicy(missing).decide(self.observation),
                         Decision(Action.WAIT, "process_error"))
        self.assertEqual(ProcessPolicy(missing, max_request_bytes=1).decide(self.observation),
                         Decision(Action.WAIT, "request_too_large"))

    def test_response_cap_includes_whitespace_and_stops_streaming_output(self):
        output = json.dumps(dict(protocol_version=PROTOCOL_VERSION, action="continue")).encode() + b"\n"
        self.assertEqual(reply_policy(output, max_response_bytes=len(output)).decide(self.observation),
                         Decision(Action.CONTINUE))
        for cap in (1, len(output) - 1):
            with self.subTest(cap=cap):
                self.assertEqual(reply_policy(output, max_response_bytes=cap).decide(self.observation),
                                 Decision(Action.WAIT, "response_too_large"))
        streaming = python_policy(
            "import sys\nwhile True: sys.stdout.buffer.write(b'x' * 8192)",
        )
        self.assertEqual(streaming.decide(self.observation), Decision(Action.WAIT, "response_too_large"))

    def test_malformed_replies_fall_back(self):
        valid = json.dumps(dict(protocol_version=PROTOCOL_VERSION, action="continue")).encode()
        for output in (
            b"", b"\xff", b"[]", b"{", b'{"action":"continue"}',
            valid + b"\n" + valid, valid.replace(b"}", b', "action":"wait"}'),
            valid.replace(b'"continue"', b"NaN"), valid.replace(b'"continue"', b"42"),
        ):
            with self.subTest(output=output):
                self.assertEqual(reply_policy(output).decide(self.observation),
                                 Decision(Action.WAIT, "malformed_response"))

    def test_timeout_while_writing_or_after_stdout_closes(self):
        large = replace(self.observation, pending_keys=("x" * 200_000,))
        no_read = python_policy("import time; time.sleep(5)", max_request_bytes=250_000,
                                timeout_seconds=0.2)
        closed = python_policy(
            "import os, sys, time; sys.stdin.read(); os.close(1); time.sleep(5)", timeout_seconds=0.2,
        )
        for policy, observation in ((no_read, large), (closed, self.observation)):
            self.assertEqual(policy.decide(observation), Decision(Action.WAIT, "timeout"))

    def test_failed_decisions_use_wait_and_shared_score(self):
        case = make_case("landing_failure", 36)
        reference = evaluate_case(case, lambda _: Action.WAIT, policy_name="wait")
        probe = json.dumps(dict(protocol_version=PROTOCOL_VERSION, action="probe")).encode()
        candidate = evaluate_agent_case(case, reply_policy(probe), policy_name="probe", policy_kind="stub")
        self.assertEqual(candidate["decision_failures"], {"invalid_state": 12})
        self.assertEqual(candidate["invalid_actions"], 12)
        self.assertEqual(candidate["fallback_decisions"], 12)
        self.assertEqual(candidate["trace"]["settlement"], reference["trace"]["settlement"])
        self.assertTrue(all(step["decision"]["applied_action"] == Action.WAIT
                            for step in candidate["trace"]["steps"]))

    def test_offline_cli_uses_paired_cases_and_original_scores(self):
        raw = subprocess.check_output(
            (sys.executable, "-B", "-m", "adagentbench.agent_eval", "--offline", "--json"), timeout=60,
        )
        report = json.loads(raw)
        self.assertEqual(report["mode"], "offline")
        self.assertEqual(report["protocol_version"], PROTOCOL_VERSION)
        self.assertEqual(report["checks"], {"valid_action": True, "invalid_action": True, "timeout": True})
        self.assertEqual(len(report["results"]), 2 * len(SCENARIOS))
        for scenario, baseline, candidate in zip(
            SCENARIOS, report["results"][::2], report["results"][1::2], strict=True,
        ):
            case = make_case(scenario, 37)
            self.assertEqual(candidate["run_config"]["process"]["timeout_seconds"], 5.0)
            for row in baseline, candidate:
                self.assertEqual((row["scenario"], row["seed"], row["budget"]),
                                 (case.scenario, case.seed, case.budget))
                self.assertEqual(row["invalid_actions"], 0)
                self.assertEqual(row["decision_failures"], {})
                actions = iter(step["decision"]["applied_action"] for step in row["trace"]["steps"])
                replay = evaluate_case(case, lambda _: next(actions), policy_name=row["policy"])
                self.assertEqual(row["trace"]["settlement"], json.loads(json.dumps(replay["trace"]["settlement"])))
                for field in ("spend", "mature_conversions", "cpa", "false_stops", "outage_spend",
                              "recovery_delay", "duplicate_charges"):
                    self.assertEqual(row[field], replay[field], field)
            expected = evaluate_case(case, maturity, policy_name="maturity")
            self.assertEqual([step["action"] for step in baseline["trace"]["steps"]],
                             [step["action"] for step in expected["trace"]["steps"]])

    def test_cli_failure_retains_json_and_identifies_failed_case(self):
        row = {"scenario": "healthy", "seed": 37, "policy": "minimal_process_agent",
               "decision_failures": {"timeout": 1}}
        report = {"checks": {"valid_action": False, "timeout": True}, "results": [row]}
        stdout, stderr = StringIO(), StringIO()
        with (patch("adagentbench.agent_eval.offline_report", return_value=report),
              patch.object(sys, "argv", ["agent_eval", "--offline", "--json"]),
              redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as error):
            main()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(json.loads(stdout.getvalue()), report)
        self.assertEqual(json.loads(stderr.getvalue()),
                         {"failed_checks": ["valid_action"], "failed_cases": [row]})


if __name__ == "__main__":
    unittest.main()
