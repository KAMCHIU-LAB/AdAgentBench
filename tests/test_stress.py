import json
import subprocess
import sys
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from random import Random

from adagentbench.environment import Action
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import SCENARIOS, SPLIT_START, StressEnvironment, evaluate_case, make_case
from examples.audit_receipt_clocks import compare_clocks
from examples.confirm_report_recovery import make_confirm_report_recovery
from examples.confirm_resubmission_stop import make_confirm_resubmission_stop
from examples.confirm_resubmission_stop import run_split as run_confirm_resubmission_stop
from examples.defer_first_receipt_retry import make_defer_first_receipt_retry
from examples.defer_first_receipt_retry import run_split as run_deferred_receipt_retry
from examples.guard_sparse_stops import guard_sparse_stops
from examples.hold_receipt_reserve import hold_receipt_reserve
from examples.overlapping_receipts import OverlappingReceiptEnvironment
from examples.overlapping_receipts import run_split as run_overlapping_receipts
from examples.receipt_feedback import ReceiptFeedbackEnvironment, run_split as run_receipt_feedback
from examples.receipt_release import make_receipt_release, run_split as run_receipt_release
from examples.rejected_write import RejectedWriteEnvironment
from examples.rejected_write import run_split as run_rejected_write
from examples.reserve_budget import METRICS, reserve_budget
from examples.resubmit_rejected_write import ResubmissionEnvironment, make_resubmit_rejected_write
from examples.resubmit_rejected_write import run_split as run_resubmission
from examples.retry_only import RETRY_ONLY, RetryOnlyEnvironment, retry_only
from examples.retry_older_receipts import SelectiveRetryEnvironment, make_retry_older_receipts
from examples.retry_older_receipts import run_split as run_retry_older_receipts
from examples.single_pending_receipt import run_split as run_single_pending_receipt, single_pending_receipt
from examples.staggered_receipts import StaggeredReceiptEnvironment, run_split as run_staggered_receipts
from examples.write_rejection_receipts import WriteRejectionReceiptEnvironment
from examples.write_rejection_receipts import run_split as run_write_rejection_receipts


ROOT = Path(__file__).resolve().parents[1]


def run_stress(split):
    return subprocess.check_output(
        [sys.executable, "-B", "-m", "adagentbench.stress", "--json", "--split", split, "--seeds", "16"],
        cwd=ROOT,
    )


def contains(window, tick):
    return window is not None and window[0] <= tick < window[1]


def market(seed, horizon):
    rng = Random(seed)
    return {(tick, slot): (rng.randint(80, 100), rng.random() < 0.70)
            for tick in range(horizon) for slot in range(3)}


class StressReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output = run_stress("eval")
        cls.report = json.loads(cls.output)
        cls.dev = json.loads(run_stress("dev"))

    def test_checked_in_report_and_paired_inputs(self):
        self.assertEqual(self.output, (ROOT / "reports/stress.json").read_bytes())
        report = self.report
        dev = self.dev
        self.assertEqual(report["protocol_version"], "stress-v1")
        self.assertEqual(dev["seed_ids"], list(range(32, 64, 2)))
        self.assertEqual(report["seed_ids"], list(range(33, 65, 2)))
        for split in (dev, report):
            results = split["results"]
            keys = Counter((row["scenario"], row["seed"], row["policy"]) for row in results)
            self.assertEqual(keys, Counter((scenario, seed, policy) for scenario in SCENARIOS
                                           for seed in split["seed_ids"] for policy in ("maturity", "recovery")))
            rows = {(row["scenario"], row["seed"], row["policy"]): row for row in results}
            for scenario in SCENARIOS:
                self.assertEqual({row["budget"] for row in results if row["scenario"] == scenario},
                                 {900, 1600, 3000})
                for seed in split["seed_ids"]:
                    a, b = (rows[scenario, seed, policy] for policy in ("maturity", "recovery"))
                    for field in ("budget", "events", "outage_window", "recovery_window"):
                        self.assertEqual(a[field], b[field])
                    self.assertEqual(a["trace"]["reference"], b["trace"]["reference"])
                    if scenario == "compound_failure":
                        events = a["events"]
                        start, stop = events["landing_failure"]
                        self.assertTrue(any(contains(events["reporting_gap"], t) for t in range(start, stop)))
                        self.assertTrue(contains(events["conversion_delay"], stop))
                        self.assertTrue(contains(events["landing_failure"], events["receipt_tick"]))
                    if scenario == "landing_failure":
                        self.assertEqual(a["outage_spend"], b["outage_spend"])

        landing = [row["events"]["landing_failure"] for row in report["results"]
                   if row["scenario"] == "landing_failure"]
        self.assertGreater(len({start for start, _ in landing}), 1)
        self.assertGreater(len({end - start for start, end in landing}), 1)
        delays = {row["events"]["delayed_maturity_age"] for row in report["results"]
                  if row["scenario"] == "conversion_delay"}
        self.assertGreater(len(delays), 1)

    def test_independently_recompute_both_splits(self):
        for report in (self.dev, self.report):
            for row in report["results"]:
                with self.subTest(case=(row["scenario"], row["seed"], row["policy"])):
                    self.check_row(row, report["horizon"])

    def test_suspend_requires_recent_and_sufficiently_funded_evidence(self):
        for scenario, seed, tick, expected in (
            ("healthy", 58, 8, "rollback"),
            ("reporting_gap", 33, 6, "wait"),
            ("compound_failure", 33, 7, "wait"),
            ("landing_failure", 37, 6, "suspend"),
        ):
            with self.subTest(scenario=scenario, seed=seed):
                case = make_case(scenario, seed)
                baseline, candidate = (
                    evaluate_case(case, policy, policy_name=policy.__name__)
                    for policy in (reserve_budget, guard_sparse_stops)
                )
                old_step, new_step = (row["trace"]["steps"][tick] for row in (baseline, candidate))
                self.assertEqual(old_step["observation"], new_step["observation"])
                self.assertEqual(old_step["action"], "suspend")
                self.assertEqual(new_step["action"], expected)
                if expected != "suspend":
                    self.assertEqual((baseline["false_stops"], candidate["false_stops"]), (1, 0))
                self.check_row(json.loads(json.dumps(candidate)), StressEnvironment.horizon)

    def test_receipt_reserve_holds_until_pending_keys_clear(self):
        case = make_case("retry_timeout", 58)
        baseline, candidate = (
            evaluate_case(case, policy, policy_name=policy.__name__)
            for policy in (guard_sparse_stops, hold_receipt_reserve)
        )
        old_step, new_step = (row["trace"]["steps"][8] for row in (baseline, candidate))
        self.assertEqual(old_step["observation"], new_step["observation"])
        self.assertTrue(new_step["observation"]["pending_keys"])
        self.assertEqual((old_step["action"], new_step["action"]), ("rollback", "wait"))
        release = candidate["trace"]["steps"][10]
        self.assertFalse(release["observation"]["pending_keys"])
        self.assertEqual(release["action"], "rollback")
        self.assertLess(candidate["outage_spend"], baseline["outage_spend"])
        self.assertGreater(candidate["post_recovery_conversions"], baseline["post_recovery_conversions"])
        self.check_row(json.loads(json.dumps(candidate)), StressEnvironment.horizon)

    def test_retry_only_is_idempotent_at_exact_budget_and_keeps_suspension(self):
        case = make_case("retry_timeout", 58)
        tick = case.events.receipt_tick
        budget = market(case.seed, StressEnvironment.horizon)[tick, 0][0]
        for environment_type, paused, valid in (
            (StressEnvironment, False, False),
            (RetryOnlyEnvironment, True, False),
            (RetryOnlyEnvironment, False, True),
        ):
            with self.subTest(environment=environment_type.__name__, paused=paused):
                env = environment_type(case.scenario, case.seed, budget=budget, _events=case.events)
                env.step(RETRY_ONLY)
                self.assertEqual(env.action_errors, [{"tick": 0, "action": RETRY_ONLY}])
                for _ in range(1, tick):
                    env.step(Action.WAIT)
                env.step(Action.ROLLBACK)
                env.step(Action.PAUSE if paused else RecoveryAction.SUSPEND)
                self.assertEqual(env.observation.pending_keys, (f"{tick}:0",))
                env.step(RETRY_ONLY)
                self.assertEqual(env.observation.suspended, not paused)
                self.assertEqual(len(env.action_errors), 1 if valid else 2)
                while env.observation.tick < env.horizon:
                    env.step(Action.WAIT)
                settled = env.settle()
                self.assertEqual(settled.spend, budget)
                self.assertEqual([charge.key for charge in settled.charges], [f"{tick}:0"])
                self.assertEqual([(retry.tick, retry.key) for retry in settled.retries],
                                 [(tick + 2, f"{tick}:0")] if valid else [])

    def test_retry_only_replay_preserves_delivery_and_receipt_schedule(self):
        changed = {"dev": 0, "eval": 0}
        for split, report in (("dev", self.dev), ("eval", self.report)):
            for scenario in SCENARIOS:
                for seed in report["seed_ids"]:
                    with self.subTest(split=split, scenario=scenario, seed=seed):
                        case = make_case(scenario, seed)
                        baseline = evaluate_case(case, hold_receipt_reserve, policy_name="baseline")
                        candidate = evaluate_case(case, retry_only, policy_name="candidate",
                                                  environment_type=RetryOnlyEnvironment)
                        for key, value in baseline.items():
                            if key not in ("policy", "trace", "retry_attempts", "retried_keys"):
                                self.assertEqual(candidate[key], value, key)
                        for key in ("reference", "pause_replay", "final_observation"):
                            self.assertEqual(candidate["trace"][key], baseline["trace"][key], key)
                        base_steps, new_steps = (row["trace"]["steps"] for row in (baseline, candidate))
                        for before, after in zip(base_steps, new_steps, strict=True):
                            self.assertEqual(before["observation"], after["observation"])
                            if before["action"] != after["action"]:
                                self.assertEqual((before["action"], after["action"]), ("wait", RETRY_ONLY))
                                self.assertTrue(after["observation"]["pending_keys"])
                                changed[split] += 1
                        end = [row["trace"]["settlement"] for row in (baseline, candidate)]
                        self.assertEqual(end[0]["charges"], end[1]["charges"])
                        for row in (baseline, candidate):
                            self.check_row(json.loads(json.dumps(row)), StressEnvironment.horizon)
        self.assertGreater(changed["dev"], 0)
        self.assertGreater(changed["eval"], 0)

    def test_receipt_feedback_respects_readiness_and_exact_budget(self):
        case = make_case("retry_timeout", 58)
        tick = case.events.receipt_tick
        budget = market(case.seed, StressEnvironment.horizon)[tick, 0][0]
        env = ReceiptFeedbackEnvironment(case.scenario, case.seed, budget=budget, _events=case.events)
        for _ in range(tick):
            env.step(Action.WAIT)
        pending = (f"{tick}:0",)
        self.assertEqual(env.step(Action.ROLLBACK).pending_keys, pending)
        env.step(RecoveryAction.SUSPEND)
        self.assertEqual(env.step(RETRY_ONLY).pending_keys, pending)
        self.assertEqual(env.step(RETRY_ONLY).pending_keys, ())
        self.assertTrue(env.observation.suspended)
        self.assertEqual(env.action_errors, [])
        while env.observation.tick < env.horizon:
            env.step(Action.WAIT)
        settled = env.settle()
        self.assertEqual(settled.spend, budget)
        self.assertEqual([charge.key for charge in settled.charges], list(pending))
        self.assertEqual([(retry.tick, retry.key) for retry in settled.retries],
                         [(tick + 2, pending[0]), (tick + 3, pending[0])])

    def test_receipt_feedback_recomputes_both_splits(self):
        self.check_receipt_experiment(run_receipt_feedback, lambda: (hold_receipt_reserve, retry_only))

    def test_receipt_release_recomputes_both_splits(self):
        self.check_receipt_experiment(run_receipt_release, lambda: (retry_only, make_receipt_release()))

    def test_staggered_receipts_recompute_both_splits(self):
        self.check_receipt_experiment(
            run_staggered_receipts, lambda: (retry_only, make_receipt_release()),
            environment_type=StaggeredReceiptEnvironment, receipt_leads=(2, 0, 3),
        )

    def test_single_pending_receipt_recomputes_both_splits(self):
        self.check_receipt_experiment(
            run_single_pending_receipt, lambda: (retry_only, single_pending_receipt),
            environment_type=StaggeredReceiptEnvironment, receipt_leads=(2, 0, 3),
        )

    def test_deferred_receipt_retry_recomputes_both_splits(self):
        self.check_receipt_experiment(
            run_deferred_receipt_retry, lambda: (single_pending_receipt, make_defer_first_receipt_retry()),
            environment_type=StaggeredReceiptEnvironment, receipt_leads=(2, 0, 3),
        )

    def test_overlapping_receipts_recompute_both_splits(self):
        self.check_receipt_experiment(
            run_overlapping_receipts, lambda: (single_pending_receipt, make_defer_first_receipt_retry()),
            environment_type=OverlappingReceiptEnvironment, receipt_leads=(2, 0, 3),
            receipt_batch_offsets=(0, 1),
        )

    def test_selective_retries_recompute_both_splits(self):
        case = make_case("retry_timeout", 58)
        policy = make_retry_older_receipts()
        row = evaluate_case(case, policy, policy_name=policy.__name__, environment_type=SelectiveRetryEnvironment)
        mixed = row["trace"]["steps"][7]
        self.assertEqual(mixed["observation"]["pending_keys"], ("5:0", "6:0"))
        self.assertEqual(mixed["action"], "retry_only:5:0")
        self.check_receipt_experiment(
            run_retry_older_receipts, lambda: (make_defer_first_receipt_retry(), make_retry_older_receipts()),
            environment_type=SelectiveRetryEnvironment, receipt_leads=(2, 0, 3),
            receipt_batch_offsets=(0, 1),
        )

    def test_rejected_write_recomputes_both_splits(self):
        for split, start in SPLIT_START.items():
            results = json.loads(json.dumps(run_rejected_write(split)))
            self.assertEqual([(r["scenario"], r["seed"]) for r in results], [
                (scenario, seed) for scenario in SCENARIOS for seed in range(start, start + 32, 2)
            ])
            affected = Counter()
            for result in results:
                case = make_case(result["scenario"], result["seed"])
                with self.subTest(split=split, scenario=case.scenario, seed=case.seed):
                    tick = case.events.receipt_tick
                    key = None if tick is None else f"{tick}:0"
                    self.assertEqual(result["scheduled_rejection_key"], key)
                    self.assertEqual(result["budget"], case.budget)
                    self.assertEqual(result["receipt_schedule"], [] if tick is None else [
                        {"delivery_tick": t, "push_tick": t + case.events.receipt_age} for t in (tick, tick + 1)
                    ])
                    traces = []
                    for name, environment, rejected_key in (
                        ("receipt_delay_only", SelectiveRetryEnvironment, None),
                        ("write_rejection", RejectedWriteEnvironment, key),
                    ):
                        row = evaluate_case(case, make_retry_older_receipts(), policy_name="retry_older_receipts",
                                            environment_type=environment)
                        row = json.loads(json.dumps(row))
                        trace = row["trace"]
                        traces.append(trace["steps"])
                        scored = result[name]
                        self.assertEqual(scored["receipts"], self.check_row(
                            row, StressEnvironment.horizon, receipt_leads=(2, 0, 3),
                            receipt_batch_offsets=(0, 1), rejected_write_key=rejected_key,
                        ))
                        self.assertEqual(scored["charges"], trace["settlement"]["charges"])
                        self.assertEqual(scored["retries"], trace["settlement"]["retries"])
                        self.assertEqual(scored["retry_call_units"], len(scored["retries"]))
                        for field in scored.keys() - {"receipts", "charges", "retries", "retry_call_units"}:
                            self.assertEqual(scored[field], row[field], field)
                        for field in ("events", "outage_window", "recovery_window"):
                            self.assertEqual(result[field], row[field], field)
                    charged = next((charge for charge in result["receipt_delay_only"]["charges"]
                                    if charge["key"] == key), None)
                    self.assertEqual(result["rejected_write"], charged)
                    control, candidate = traces
                    if charged is not None:
                        affected[case.scenario] += 1
                        self.assertEqual(control[:tick + 1], candidate[:tick + 1])
                        self.assertIn(key, control[tick + 1]["observation"]["pending_keys"])
                        self.assertNotIn(key, candidate[tick + 1]["observation"]["pending_keys"])
                    else:
                        self.assertEqual(result["receipt_delay_only"], result["write_rejection"])
                        self.assertEqual(control, candidate)
                    self.assertEqual(result["action_differences"], [
                        {"baseline": before, "candidate": after}
                        for before, after in zip(control, candidate, strict=True) if before["action"] != after["action"]
                    ])
            self.assertEqual(set(affected), {"retry_timeout", "compound_failure"})

    def test_write_rejection_receipts_recompute_both_splits(self):
        stage20 = json.loads((ROOT / "reports/iteration-20.json").read_bytes())["results"]
        actual = []
        for split in SPLIT_START:
            actual.extend(json.loads(json.dumps(run_write_rejection_receipts(split))))
        self.assertEqual(len(actual), len(stage20))
        affected_budgets = set()
        for result, earlier in zip(actual, stage20, strict=True):
            case = make_case(result["scenario"], result["seed"])
            with self.subTest(split=result["split"], scenario=case.scenario, seed=case.seed):
                for field in ("split", "scenario", "seed", "budget", "events", "outage_window", "recovery_window"):
                    self.assertEqual(result[field], earlier[field])
                self.assertEqual(result["implicit_rejection"], earlier["write_rejection"])
                self.assertEqual(result["explicit_rejection"], result["implicit_rejection"])
                row = evaluate_case(case, make_retry_older_receipts(), policy_name="retry_older_receipts",
                                    environment_type=WriteRejectionReceiptEnvironment)
                row = json.loads(json.dumps(row))
                self.assertEqual(result["explicit_rejection"]["receipts"], self.check_row(
                    row, StressEnvironment.horizon, receipt_leads=(2, 0, 3), receipt_batch_offsets=(0, 1),
                    rejected_write_key=earlier["scheduled_rejection_key"], show_rejections=True,
                ))
                settled = row["trace"]["settlement"]
                self.assertEqual(result["explicit_rejection"]["charges"], settled["charges"])
                self.assertEqual(result["explicit_rejection"]["retries"], settled["retries"])
                self.assertEqual(result["explicit_rejection"]["retry_call_units"], len(settled["retries"]))
                for field in result["explicit_rejection"].keys() - {"charges", "retries", "receipts", "retry_call_units"}:
                    self.assertEqual(result["explicit_rejection"][field], row[field], field)

                control = evaluate_case(case, make_retry_older_receipts(), policy_name="retry_older_receipts",
                                        environment_type=RejectedWriteEnvironment)
                control = json.loads(json.dumps(control))
                evidence = []
                for before, after in zip(control["trace"]["steps"], row["trace"]["steps"], strict=True):
                    observation = after["observation"]
                    self.assertEqual(before["action"], after["action"])
                    self.assertEqual(before["observation"], {
                        key: value for key, value in observation.items() if key != "rejected_keys"
                    })
                    if observation["rejected_keys"]:
                        evidence.append({"baseline": before, "candidate": after})
                self.assertEqual(result["rejection_observations"], evidence)
                rejected = earlier["rejected_write"]
                self.assertEqual(len(evidence), int(rejected is not None))
                if rejected is not None:
                    affected_budgets.add(case.budget)
                    observation = evidence[0]["candidate"]["observation"]
                    self.assertEqual(observation["tick"], rejected["tick"] + 1)
                    self.assertEqual(observation["rejected_keys"], [rejected["key"]])
                    self.assertNotIn(rejected["key"], observation["pending_keys"])
        self.assertEqual(affected_budgets, {900, 1600, 3000})

    def test_write_rejection_receipt_requires_an_attempt_with_budget(self):
        case = make_case("retry_timeout", 58)
        tick = case.events.receipt_tick
        cost, _ = market(case.seed, StressEnvironment.horizon)[tick, 0]
        events = replace(case.events, reporting=range(tick + 1, tick + 2))
        for budget, action, expected in (
            (cost - 1, Action.ROLLBACK, ()), (cost, Action.WAIT, ()), (cost, Action.ROLLBACK, (f"{tick}:0",)),
        ):
            with self.subTest(budget=budget, action=action):
                env = WriteRejectionReceiptEnvironment(case.scenario, case.seed, budget=budget, _events=events)
                for _ in range(tick):
                    self.assertEqual(env.observation.rejected_keys, ())
                    env.step(Action.WAIT)
                self.assertEqual(env.observation.rejected_keys, ())
                observation = env.step(action)
                self.assertEqual(observation.report.as_of, tick)
                self.assertEqual(observation.rejected_keys, expected)
                self.assertEqual(observation.pending_keys, ())
                self.assertEqual(env.step(Action.WAIT).rejected_keys, ())
                while env.observation.tick < env.horizon:
                    env.step(Action.WAIT)
                self.assertEqual(env.settle().charges, ())

    def test_resubmission_recomputes_both_splits(self):
        previous = json.loads((ROOT / "reports/iteration-21.json").read_bytes())["results"]
        results = json.loads(json.dumps([row for split in SPLIT_START for row in run_resubmission(split)]))
        for row, stage21 in zip(results, previous, strict=True):
            case = make_case(row["scenario"], row["seed"])
            with self.subTest(split=row["split"], scenario=case.scenario, seed=case.seed):
                for field in ("split", "scenario", "seed", "budget", "events", "outage_window", "recovery_window"):
                    self.assertEqual(row[field], stage21[field])
                baseline = row["retry_older_receipts"]
                self.assertEqual({field: baseline[field] for field in stage21["explicit_rejection"]},
                                 stage21["explicit_rejection"])
                rejected_tick = case.events.receipt_tick
                key = None if rejected_tick is None else f"{rejected_tick}:0"
                self.assertEqual(baseline["resubmission_call_units"], 0)
                traces = []
                for policy in (make_retry_older_receipts(), make_resubmit_rejected_write()):
                    replay = json.loads(json.dumps(evaluate_case(
                        case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment,
                    )))
                    scored = row[policy.__name__]
                    trace = replay["trace"]
                    traces.append(trace["steps"])
                    self.assertEqual(scored["receipts"], self.check_row(
                        replay, StressEnvironment.horizon, receipt_leads=(2, 0, 3),
                        receipt_batch_offsets=(0, 1), rejected_write_key=key, show_rejections=True,
                    ))
                    settlement = trace["settlement"]
                    self.assertEqual(scored["charges"], settlement["charges"])
                    self.assertEqual(scored["settled_cohorts"], settlement["report"]["cohorts"])
                    self.assertEqual(scored["retries"], settlement["retries"])
                    self.assertEqual(scored["retry_call_units"], len(settlement["retries"]))
                    for metric in stage21["explicit_rejection"].keys() - {
                        "charges", "retries", "receipts", "retry_call_units",
                    }:
                        self.assertEqual(scored[metric], replay[metric])
                evidence = []
                resubmissions = []
                for before, after in zip(*traces, strict=True):
                    o = before["observation"]
                    if o["rejected_keys"] or before["action"] != after["action"]:
                        evidence.append({"baseline": before, "candidate": after})
                    if after["action"].startswith("resubmit:"):
                        resubmissions.append(after)
                        self.assertEqual(before["action"], "rollback")
                        self.assertEqual(o, after["observation"])
                        self.assertEqual(o["report"]["as_of"], o["tick"])
                self.assertEqual(row["decision_evidence"], evidence)
                self.assertEqual(row["resubmit_rejected_write"]["resubmission_call_units"], len(resubmissions))
                self.assertLessEqual(len(resubmissions), 1)
                if not resubmissions:
                    self.assertEqual(row["resubmit_rejected_write"], baseline)

    def test_resubmission_stop_guard_recomputes_both_splits(self):
        previous = json.loads((ROOT / "reports/iteration-22.json").read_bytes())["results"]
        results = json.loads(json.dumps([
            row for split in SPLIT_START for row in run_confirm_resubmission_stop(split)
        ]))
        for row, stage22 in zip(results, previous, strict=True):
            case = make_case(row["scenario"], row["seed"])
            with self.subTest(split=row["split"], scenario=case.scenario, seed=case.seed):
                for field in ("split", "scenario", "seed", "budget", "events", "outage_window", "recovery_window"):
                    self.assertEqual(row[field], stage22[field])
                baseline = row["resubmit_rejected_write"]
                candidate = row["confirm_resubmission_stop"]
                self.assertEqual(baseline, stage22["resubmit_rejected_write"])
                policy = make_confirm_resubmission_stop()
                replay = json.loads(json.dumps(evaluate_case(
                    case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment,
                )))
                rejected_tick = case.events.receipt_tick
                key = None if rejected_tick is None else f"{rejected_tick}:0"
                self.assertEqual(candidate["receipts"], self.check_row(
                    replay, StressEnvironment.horizon, receipt_leads=(2, 0, 3),
                    receipt_batch_offsets=(0, 1), rejected_write_key=key, show_rejections=True,
                ))
                settlement = replay["trace"]["settlement"]
                self.assertEqual(candidate["charges"], settlement["charges"])
                self.assertEqual(candidate["settled_cohorts"], settlement["report"]["cohorts"])
                self.assertEqual(candidate["retries"], settlement["retries"])
                self.assertEqual(candidate["retry_call_units"], len(settlement["retries"]))
                self.assertEqual({field: candidate[field] for field in METRICS},
                                 {field: replay[field] for field in METRICS})
                self.assertEqual(candidate["resubmission_call_units"], baseline["resubmission_call_units"])
                self.assertEqual((candidate["duplicate_charges"], candidate["invalid_actions"]), (0, 0))
                differences = [
                    (pair["baseline"], pair["candidate"]) for pair in row["decision_evidence"]
                    if pair["baseline"]["action"] != pair["candidate"]["action"]
                ]
                if case.scenario == "retry_timeout" and case.seed == 60:
                    self.assertTrue(differences)
                    self.assertEqual(differences[0][0]["observation"]["tick"], 8)
                    self.assertEqual(replay["trace"]["steps"][9]["action"], "suspend")
                    self.assertEqual(candidate["false_stops"], 1)
                if not differences:
                    self.assertEqual(candidate, baseline)
                    continue
                before, after = differences[0]
                observation = before["observation"]
                self.assertEqual(observation, after["observation"])
                self.assertEqual((before["action"], after["action"]), ("suspend", "rollback"))
                resubmission, = [step for step in replay["trace"]["steps"]
                                 if step["action"].startswith("resubmit:")]
                mature = [cohort for cohort in observation["report"]["cohorts"]
                          if cohort["spend"] and cohort["conversions"] is not None]
                self.assertEqual([cohort["conversions"] for cohort in mature[-2:]], [0, 0])
                self.assertIn(resubmission["observation"]["tick"], [cohort["tick"] for cohort in mature[-2:]])

    def test_resubmission_evidence_matches_replay_and_stage23_scores(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.audit_resubmission_evidence"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-24.json").read_bytes())
        audit = json.loads(output)
        stage23 = json.loads((ROOT / "reports/iteration-23.json").read_bytes())
        self.assertEqual(audit["iteration"], 24)
        counts = {split: {} for split in SPLIT_START}
        for pair, archived in zip(audit["results"], stage23["results"], strict=True):
            for field in ("split", "scenario", "seed", "budget"):
                self.assertEqual(pair[field], archived[field])
            for factory in (make_resubmit_rejected_write, make_confirm_resubmission_stop):
                policy = factory()
                name = policy.__name__
                current, previous = pair[name], archived[name]
                tally = counts[pair["split"]].setdefault(name, Counter())
                tally["episodes"] += 1
                self.assertEqual({field: current[field] for field in METRICS},
                                 {field: previous[field] for field in METRICS})
                self.assertEqual(len(current["resubmissions"]), previous["resubmission_call_units"])
                if not current["resubmissions"]:
                    continue
                evidence, = current["resubmissions"]
                case = make_case(pair["scenario"], pair["seed"])
                replay = json.loads(json.dumps(evaluate_case(
                    case, policy, policy_name=name, environment_type=ResubmissionEnvironment,
                )))
                self.assertEqual(current["pause_tick"], replay["pause_tick"])
                steps = replay["trace"]["steps"]
                submission, = [step for step in steps if step["action"].startswith("resubmit:")]
                self.assertEqual(evidence["submission"], submission)
                tick = submission["observation"]["tick"]
                key = submission["action"].split(":", 1)[1]
                charge, = [row for row in previous["charges"] if row["key"] == key and row["tick"] == tick]
                self.assertEqual(evidence["charge"], charge)
                self.assertEqual(evidence["settled_cohort"], previous["settled_cohorts"][tick])
                mature_ticks, zero_ticks, suspension_ticks = [], [], []
                for snapshot, step in zip(evidence["later_observations"], steps[tick + 1:], strict=True):
                    observation = step["observation"]
                    report = observation["report"]
                    cohort = next((row for row in report["cohorts"] if row["tick"] == tick and row["spend"]), None)
                    mature = [row for row in reversed(report["cohorts"])
                              if row["spend"] > 0 and isinstance(row["conversions"], int)][:2]
                    self.assertEqual(snapshot, {
                        "tick": observation["tick"], "report_as_of": report["as_of"], "action": step["action"],
                        "resubmission_cohort": cohort, "latest_two_mature": mature[::-1],
                    })
                    if cohort is not None and cohort["conversions"] is not None:
                        mature_ticks.append(observation["tick"])
                    if len(mature) == 2 and cohort in mature and sum(row["conversions"] for row in mature) == 0:
                        zero_ticks.append(observation["tick"])
                        if step["action"] == "suspend":
                            suspension_ticks.append(observation["tick"])
                self.assertEqual(evidence["first_mature_tick"], next(iter(mature_ticks), None))
                self.assertEqual(evidence["zero_pair_ticks"], zero_ticks)
                self.assertEqual(evidence["supported_suspension_ticks"], suspension_ticks)
                tally.update({
                    "resubmission_attempts": 1,
                    "charged_resubmissions": 1,
                    "visible_mature_resubmissions": bool(mature_ticks),
                    "resubmissions_in_visible_zero_pairs": bool(zero_ticks),
                    "resubmissions_supporting_suspension": bool(suspension_ticks),
                })
        self.assertEqual(audit["coverage"], counts)

    def test_resubmission_threshold_covers_both_sides_with_matched_inputs(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.resubmission_threshold"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-25.json").read_bytes())
        report = json.loads(output)
        self.assertEqual((report["iteration"], report["outcome"]), (25, "experiment"))
        expected = [
            (split, start + 2 * index, budget, age)
            for split, start in SPLIT_START.items()
            for index, budget in enumerate((900, 1600, 3000))
            for age in (2, 3)
        ]
        self.assertEqual([(pair["split"], pair["seed"], pair["budget"], pair["receipt_age"])
                          for pair in report["results"]], expected)
        for pair in report["results"]:
            seed, budget, age = pair["seed"], pair["budget"], pair["receipt_age"]
            with self.subTest(seed=seed, budget=budget, receipt_age=age):
                baseline = pair["resubmit_rejected_write"]
                candidate = pair["confirm_resubmission_stop"]
                horizon = StressEnvironment.horizon
                opportunities = {position: (cost, position != (2, 0) and position[0] != 4)
                                 for position, (cost, _) in market(seed, horizon).items()}
                for row in (baseline, candidate):
                    self.assertEqual((row["scenario"], row["seed"], row["budget"]),
                                     ("retry_timeout", seed, budget))
                    self.assertEqual((row["events"]["receipt_tick"], row["events"]["receipt_age"]), (2, age))
                    self.assertEqual(row["outage_window"], [2, 2 + age])
                    self.assertEqual(row["recovery_window"], [2 + age, horizon])
                    self.check_row(row, horizon, receipt_leads=(2, 0, 3), receipt_batch_offsets=(0, 1),
                                   rejected_write_key="2:0", show_rejections=True, opportunities=opportunities)
                    self.assertEqual(row["duplicate_charges"], 0)
                    attempt, = row["resubmissions"]
                    steps = row["trace"]["steps"]
                    self.assertEqual(attempt["submission"], steps[3])
                    self.assertEqual(steps[3]["action"], "resubmit:2:0")
                    charge, = [charge for charge in row["trace"]["settlement"]["charges"]
                               if charge["key"] == "2:0"]
                    self.assertEqual(attempt["charge"], charge)
                    self.assertEqual(charge["tick"], 3)
                    self.assertEqual(attempt["first_mature_tick"], 5)
                    cohort, = [cohort for cohort in steps[5]["observation"]["report"]["cohorts"]
                               if cohort["tick"] == 3]
                    self.assertEqual(cohort["conversions"], 0)
                    self.assertEqual(attempt["zero_pair_ticks"], [] if budget == 900 else [6])

                before, after = (row["trace"]["steps"][6] for row in (baseline, candidate))
                self.assertEqual(before["observation"], after["observation"])
                if budget == 900:
                    self.assertEqual(before["observation"]["report"]["cohorts"][4]["spend"], 0)
                else:
                    report_rows = before["observation"]["report"]["cohorts"]
                    funded = [row for row in report_rows if row["spend"] and row["conversions"] is not None]
                    self.assertEqual([(row["tick"], row["conversions"]) for row in funded[-2:]], [(3, 0), (4, 0)])
                    self.assertEqual(sum(row["spend"] for row in funded[-2:]) >= 201, age == 2)

                if budget != 900 and age == 2:
                    self.assertEqual((before["action"], after["action"]), ("suspend", "rollback"))
                    prefix_spend = sum(cohort["spend"] for cohort in before["observation"]["report"]["cohorts"])
                    probe_cost, probe_converts = opportunities[6, 0]
                    self.assertTrue(probe_converts and prefix_spend + probe_cost <= budget)
                    self.assertEqual((baseline["false_stops"], candidate["false_stops"]), (1, 0))
                    self.assertEqual(baseline["resubmissions"][0]["supported_suspension_ticks"], [6])
                    self.assertEqual(candidate["resubmissions"][0]["supported_suspension_ticks"], [])
                    self.assertEqual(baseline["trace"]["steps"][:6], candidate["trace"]["steps"][:6])
                else:
                    self.assertEqual(baseline["trace"], candidate["trace"])

    def test_resubmission_seed_replay_recomputes_pairs_and_action_differences(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.resubmission_seed_replay"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-26.json").read_bytes())
        report = json.loads(output)
        self.assertEqual(report["iteration"], 26)
        names = ("resubmit_rejected_write", "confirm_resubmission_stop")
        expected = [
            (split, scenario, seed)
            for split, start in (("dev", 64), ("eval", 65))
            for scenario in ("retry_timeout", "compound_failure")
            for seed in range(start, start + 192, 2)
        ]
        self.assertEqual([(row["split"], row["scenario"], row["seed"]) for row in report["results"]], expected)
        for pair in report["results"]:
            case = make_case(pair["scenario"], pair["seed"])
            self.assertEqual(pair["budget"], case.budget)
            replays = []
            for factory in (make_resubmit_rejected_write, make_confirm_resubmission_stop):
                policy = factory()
                replay = json.loads(json.dumps(evaluate_case(
                    case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment,
                )))
                self.check_row(replay, StressEnvironment.horizon, receipt_leads=(2, 0, 3),
                               receipt_batch_offsets=(0, 1), rejected_write_key=f"{case.events.receipt_tick}:0",
                               show_rejections=True)
                self.assertEqual(replay["duplicate_charges"], 0)
                scored = pair[policy.__name__]
                for field in (*METRICS, "pause_tick", "post_recovery_spend"):
                    self.assertEqual(scored[field], replay[field], (case.seed, case.scenario, field))
                replays.append(replay["trace"])
            expected_difference = next((
                {"baseline": before, "candidate": after}
                for before, after in zip(replays[0]["steps"], replays[1]["steps"], strict=True)
                if before["action"] != after["action"]
            ), None)
            self.assertEqual(pair["first_action_difference"], expected_difference)
            for name, trace in zip(names, replays, strict=True):
                self.assertEqual(pair[name].get("trace"), trace if expected_difference else None)
        for split, groups in report["group_summary"].items():
            for scenario, summary in groups.items():
                pairs = [row for row in report["results"] if (row["split"], row["scenario"]) == (split, scenario)]
                self.assertEqual(summary["pairs"], len(pairs))
                self.assertEqual(summary["action_differences"], sum(bool(row["first_action_difference"]) for row in pairs))
                for name, totals in summary["policies"].items():
                    rows = [row[name] for row in pairs]
                    self.assertEqual(totals["spend"], sum(row["spend"] for row in rows))
                    self.assertEqual(totals["failure_rates"]["false_stops"]["count"], sum(row["false_stops"] for row in rows))
                    self.assertEqual(totals["failure_rates"]["false_stops"]["denominator"], sum(row["pauses"] for row in rows))
                for field, estimate in summary["paired_deltas"].items():
                    differences = [row[names[1]][field] - row[names[0]][field] for row in pairs]
                    self.assertEqual(estimate["mean_delta"], sum(differences) / len(pairs))

    def test_report_recovery_replays_paired_metrics_and_limits_suspension_override(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.confirm_report_recovery"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-27.json").read_bytes())
        report = json.loads(output)
        self.assertEqual(report["iteration"], 27)
        self.assertEqual([(row["split"], row["scenario"], row["seed"]) for row in report["results"]], [
            (split, scenario, seed)
            for split, start in (("dev", 64), ("eval", 257))
            for scenario in SCENARIOS
            for seed in range(start, start + 192, 2)
        ])
        changes = Counter()
        for pair in report["results"]:
            case = make_case(pair["scenario"], pair["seed"])
            self.assertEqual(pair["budget"], case.budget)
            traces = []
            for policy in (make_confirm_resubmission_stop(), make_confirm_report_recovery()):
                row = json.loads(json.dumps(evaluate_case(
                    case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment,
                )))
                current = pair[policy.__name__]
                for field in ("events", "outage_window", "recovery_window"):
                    self.assertEqual(pair[field], row[field])
                for field in (*METRICS, "pause_tick", "post_recovery_spend"):
                    self.assertEqual(current[field], row[field], (case.seed, case.scenario, field))
                self.check_row(row, StressEnvironment.horizon, receipt_leads=(2, 0, 3),
                               receipt_batch_offsets=(0, 1), rejected_write_key=f"{case.events.receipt_tick}:0",
                               show_rejections=True)
                self.assertEqual(current["resubmission_call_units"], sum(
                    step["action"].startswith("resubmit:") for step in row["trace"]["steps"]
                ))
                self.assertEqual(current.get("trace"), row["trace"] if pair["first_action_difference"] else None)
                traces.append(row["trace"]["steps"])

            comparison = make_confirm_resubmission_stop()
            environment = case.environment(ResubmissionEnvironment)
            unspent_override = False
            for step in traces[1]:
                observation = step["observation"]
                tick = observation["tick"]
                if observation["report"]["as_of"] < tick:
                    unspent_override = True
                before = comparison(environment.observation)
                if before != step["action"]:
                    self.assertEqual((before, step["action"]), ("suspend", "rollback"))
                    self.assertTrue(unspent_override)
                    unspent_override = False
                environment.step(step["action"])

            first = next(({"baseline": a, "candidate": b} for a, b in zip(*traces, strict=True)
                          if a["action"] != b["action"]), None)
            self.assertEqual(pair["first_action_difference"], first)
            if first:
                changes[pair["split"], pair["scenario"]] += 1
                before, after = first["baseline"], first["candidate"]
                self.assertEqual((before["action"], after["action"]), ("suspend", "rollback"))
                observation = before["observation"]
                self.assertEqual(observation, after["observation"])
                tick = observation["tick"]
                self.assertEqual(observation["report"]["as_of"], tick)
                stale_ticks = [step["observation"]["tick"] for step in traces[0][:tick]
                               if step["observation"]["report"]["as_of"] < step["observation"]["tick"]]
                mature = [cohort for cohort in observation["report"]["cohorts"]
                          if cohort["spend"] and cohort["conversions"] is not None][-2:]
                self.assertEqual([cohort["conversions"] for cohort in mature], [0, 0])
                self.assertLessEqual(mature[0]["tick"], max(stale_ticks))
                self.assertGreaterEqual(case.budget - sum(c["spend"] for c in observation["report"]["cohorts"]), 300)
        self.assertEqual(changes, {("dev", "compound_failure"): 5, ("eval", "reporting_gap"): 1,
                                   ("eval", "compound_failure"): 5})

    def test_prolonged_landing_retimes_only_the_landing_fault_and_scoring_windows(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.prolonged_landing_failure"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-28.json").read_bytes())
        report = json.loads(output)
        self.assertEqual(report["iteration"], 28)
        self.assertEqual([(row["split"], row["seed"], row["variant"]) for row in report["results"]], [
            (split, seed, variant) for split, start in (("dev", 64), ("eval", 449))
            for seed in range(start, start + 192, 2) for variant in ("original", "prolonged_landing")
        ])
        archive = json.loads((ROOT / "reports/iteration-27.json").read_bytes())
        original_dev = {row["seed"]: row for row in archive["results"]
                        if (row["scenario"], row["split"]) == ("compound_failure", "dev")}
        scores = (*METRICS, "pause_tick", "post_recovery_spend")
        paired = iter(report["results"])
        outage_deltas = Counter()
        for before, after in zip(paired, paired, strict=True):
            seed = after["seed"]
            original_case = make_case("compound_failure", seed)
            events = original_case.events
            horizon = StressEnvironment.horizon
            expected_landing = range(events.landing.start, max(events.landing.stop, min(events.reporting.stop + 3, 11)))
            prolonged_case = replace(original_case, events=replace(events, landing=expected_landing),
                                     outage=expected_landing)
            self.assertEqual({key: value for key, value in after["events"].items() if key != "landing_failure"},
                             {key: value for key, value in before["events"].items() if key != "landing_failure"})
            for case, recorded in ((original_case, before), (prolonged_case, after)):
                window = [case.outage.start, case.outage.stop]
                self.assertEqual(recorded["events"]["landing_failure"], window)
                self.assertEqual(recorded["outage_window"], window)
                self.assertEqual(recorded["recovery_window"], [window[1], horizon])
                traces = []
                for factory in (make_confirm_resubmission_stop, make_confirm_report_recovery):
                    policy = factory()
                    row = json.loads(json.dumps(evaluate_case(
                        case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment,
                    )))
                    recorded_policy = recorded[policy.__name__]
                    self.check_row(row, horizon, receipt_leads=(2, 0, 3), receipt_batch_offsets=(0, 1),
                                   rejected_write_key=f"{events.receipt_tick}:0", show_rejections=True)
                    self.assertEqual({field: row[field] for field in scores},
                                     {field: recorded_policy[field] for field in scores})
                    traces.append(row["trace"])
                difference = next(({"baseline": a, "candidate": b}
                                   for a, b in zip(traces[0]["steps"], traces[1]["steps"], strict=True)
                                   if a["action"] != b["action"]), None)
                self.assertEqual(recorded["first_action_difference"], difference)
                for key, trace in zip(("confirm_resubmission_stop", "confirm_report_recovery"), traces, strict=True):
                    self.assertEqual(recorded[key].get("trace"), trace if difference else None)
            if before["split"] == "dev":
                self.assertEqual({key: value for key, value in before.items() if key != "variant"}, original_dev[seed])
            outage_deltas[after["split"]] += (
                after["confirm_report_recovery"]["outage_spend"] - after["confirm_resubmission_stop"]["outage_spend"]
            )
        self.assertGreater(outage_deltas["dev"], 0)
        self.assertGreater(outage_deltas["eval"], 0)

    def test_wait_report_recovery_replays_scores_and_preserves_retry_action(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "examples.wait_report_recovery"], cwd=ROOT)
        self.assertEqual(output, (ROOT / "reports/iteration-29.json").read_bytes())
        report = json.loads(output)
        self.assertEqual(report["iteration"], 29)
        self.assertEqual([(row["split"], row["seed"], row["variant"]) for row in report["results"]], [
            (split, seed, variant) for split, start in (("dev", 64), ("eval", 641))
            for seed in range(start, start + 192, 2) for variant in ("reporting_gap", "original", "prolonged_landing")
        ])
        changes = Counter()
        checked_pending = False
        for pair in report["results"]:
            case = make_case(pair["scenario"], pair["seed"])
            horizon = StressEnvironment.horizon
            if pair["variant"] == "prolonged_landing":
                landing = range(case.events.landing.start,
                                max(case.events.landing.stop, min(case.events.reporting.stop + 3, horizon - 1)))
                case = replace(case, events=replace(case.events, landing=landing), outage=landing)
            self.assertEqual(pair["budget"], case.budget)
            traces = []
            for name, deliver in (("confirm_report_recovery", True), ("wait_for_report_recovery", False)):
                replay = json.loads(json.dumps(evaluate_case(
                    case, make_confirm_report_recovery(allow_delivery=deliver), policy_name=name,
                    environment_type=ResubmissionEnvironment,
                )))
                self.check_row(replay, horizon, receipt_leads=(2, 0, 3), receipt_batch_offsets=(0, 1),
                               rejected_write_key=f"{case.events.receipt_tick}:0", show_rejections=True)
                for field in (*METRICS, "pause_tick", "post_recovery_spend"):
                    self.assertEqual(pair[name][field], replay[field])
                self.assertEqual(pair[name].get("trace"), replay["trace"] if pair["first_action_difference"] else None)
                traces.append(replay["trace"]["steps"])
            difference = next(({"baseline": a, "candidate": b}
                               for a, b in zip(*traces, strict=True) if a["action"] != b["action"]), None)
            self.assertEqual(pair["first_action_difference"], difference)
            if difference:
                changes[pair["split"], pair["variant"]] += 1
                self.assertEqual(difference["baseline"]["observation"], difference["candidate"]["observation"])
                self.assertEqual(difference["baseline"]["action"], "rollback")
                self.assertIn(difference["candidate"]["action"], ("wait", RETRY_ONLY))
                if not checked_pending:
                    environment = case.environment(ResubmissionEnvironment)
                    policy = make_confirm_report_recovery(allow_delivery=False)
                    tick = difference["baseline"]["observation"]["tick"]
                    for step in traces[1][:tick]:
                        self.assertEqual(policy(environment.observation), step["action"])
                        environment.step(step["action"])
                    with_pending = replace(environment.observation, pending_keys=("visible",))
                    self.assertEqual(policy(with_pending), RETRY_ONLY)
                    checked_pending = True
        self.assertEqual(changes, {("dev", "original"): 5, ("dev", "prolonged_landing"): 14,
                                   ("eval", "reporting_gap"): 2, ("eval", "original"): 3,
                                   ("eval", "prolonged_landing"): 12})
        self.assertTrue(checked_pending)

    def test_resubmission_checks_visibility_and_actual_funds(self):
        case = make_case("retry_timeout", 58)
        tick = case.events.receipt_tick
        cost, _ = market(case.seed, StressEnvironment.horizon)[tick, 0]
        key = f"{tick}:0"
        for budget, first_action, command, expected in (
            (cost, Action.ROLLBACK, f"resubmit:{key}", True),
            (cost, Action.ROLLBACK, f"resubmit:{tick}:1", False),
            (cost, Action.ROLLBACK, "wait", False),
            (cost, Action.CONTINUE, f"resubmit:{key}", False),
        ):
            with self.subTest(first_action=first_action, command=command):
                env = ResubmissionEnvironment(case.scenario, case.seed, budget=budget, _events=case.events)
                for _ in range(tick):
                    env.step(Action.WAIT)
                self.assertEqual(env.step(first_action).rejected_keys, (key,))
                self.assertEqual(env.step(command).rejected_keys, ())
                env.step(f"resubmit:{key}")
                while env.observation.tick < env.horizon:
                    env.step(Action.WAIT)
                charges = [(c.key, c.tick, c.cost) for c in env.settle().charges if c.key == key]
                self.assertEqual(charges, [(key, tick + 1, cost)] if expected else [])
                self.assertEqual([error["tick"] for error in env.action_errors],
                                 [tick + 2] if expected or command == "wait" else [tick + 1, tick + 2])

    def test_selective_retry_validates_all_keys_before_retrying_at_exact_budget(self):
        case = make_case("retry_timeout", 58)
        budget = sum(market(case.seed, StressEnvironment.horizon)[5, slot][0] for slot in range(3))
        for invalid in ("retry_only:", "retry_only:5:0,5:0", "retry_only:5:0,6:0"):
            with self.subTest(invalid=invalid):
                env = SelectiveRetryEnvironment(case.scenario, case.seed, budget=budget, _events=case.events)
                for _ in range(5):
                    env.step(Action.WAIT)
                env.step(Action.CONTINUE)
                env.step(RecoveryAction.SUSPEND)
                self.assertEqual(env.step("retry_only:5:2").pending_keys, ("5:0", "5:1"))
                self.assertTrue(env.observation.suspended)
                self.assertEqual(env.step(invalid).pending_keys, ("5:0", "5:1"))
                while env.observation.tick < env.horizon:
                    env.step(Action.WAIT)
                settled = env.settle()
                self.assertEqual(env.action_errors, [{"tick": 8, "action": invalid}])
                self.assertEqual(settled.spend, budget)
                self.assertEqual([charge.key for charge in settled.charges], ["5:0", "5:1", "5:2"])
                self.assertEqual([(retry.tick, retry.key) for retry in settled.retries], [(7, "5:2")])
        env = SelectiveRetryEnvironment(case.scenario, case.seed, budget=budget, _events=case.events)
        for _ in range(5):
            env.step(Action.WAIT)
        env.step(Action.CONTINUE)
        self.assertIn("5:2", env.step(Action.PAUSE).pending_keys)
        env.step("retry_only:5:2")
        self.assertEqual(env.action_errors, [{"tick": 7, "action": "retry_only:5:2"}])

    def test_deferred_receipt_retry_waits_only_on_first_visibility(self):
        case = make_case("retry_timeout", 44)
        candidate = evaluate_case(case, make_defer_first_receipt_retry(), policy_name="deferred",
                                  environment_type=StaggeredReceiptEnvironment)
        steps = candidate["trace"]["steps"]
        self.assertEqual(steps[2]["action"], Action.ROLLBACK)
        self.assertEqual(steps[3]["observation"]["pending_keys"], ("2:0",))
        self.assertEqual(steps[4]["observation"]["pending_keys"], ("2:0",))
        self.assertEqual([step["action"] for step in steps[3:5]], [Action.WAIT, RETRY_ONLY])
        self.assertEqual(steps[5]["observation"]["pending_keys"], ())
        self.assertEqual(candidate["trace"]["settlement"]["retries"], ({"tick": 4, "key": "2:0"},))
        self.assertEqual(candidate["duplicate_charges"], 0)

    def test_single_pending_receipt_preserves_budget_and_observation(self):
        case = make_case("retry_timeout", 40)
        row = evaluate_case(case, single_pending_receipt, policy_name="single_pending_receipt",
                            environment_type=StaggeredReceiptEnvironment)
        step = row["trace"]["steps"][6]
        observation = step["observation"]
        self.assertEqual(observation["pending_keys"], ("2:1",))
        available = observation["budget"] - sum(cohort["spend"] for cohort in observation["report"]["cohorts"])
        self.assertEqual(available, 494)
        self.assertEqual(step["action"], "rollback")

        case = make_case("retry_timeout", 46)
        row = evaluate_case(case, single_pending_receipt, policy_name="single_pending_receipt",
                            environment_type=StaggeredReceiptEnvironment)
        step = row["trace"]["steps"][5]
        self.assertEqual(step["observation"]["pending_keys"], ("2:1",))
        self.assertEqual(step["action"], "continue")
        self.assertIn({"tick": 5, "key": "2:1"},
                      [{"tick": item["tick"], "key": item["key"]}
                       for item in row["trace"]["settlement"]["retries"]])

    def test_receipt_clock_audit_reconciles_decisions_and_settlement(self):
        case = make_case("retry_timeout", 55)
        audit = compare_clocks("eval", case)
        self.assertEqual(audit["budget"], 3000)
        difference, = audit["decision_differences"]
        before, after = difference["baseline"], difference["candidate"]
        self.assertEqual(before["observation"]["tick"], 6)
        self.assertEqual(before["observation"]["pending_keys"], ())
        self.assertEqual(after["observation"]["pending_keys"], ("4:1",))
        self.assertEqual((before["action"], after["action"]), ("continue", "rollback"))
        for metric, cohort_field in (("spend", "spend"), ("mature_conversions", "conversions")):
            self.assertEqual(audit["candidate"][metric] - audit["baseline"][metric],
                             difference["candidate_cohort"][cohort_field]
                             - difference["baseline_cohort"][cohort_field])
        self.assertEqual(audit["candidate"]["mature_conversions"], 22)
        self.assertEqual(audit["candidate"]["post_recovery_conversions"],
                         audit["baseline"]["post_recovery_conversions"])

    def test_staggered_receipts_clear_only_ready_keys_at_exact_budget(self):
        case = make_case("retry_timeout", 58)
        budget = sum(market(case.seed, StressEnvironment.horizon)[5, slot][0] for slot in range(3))
        env = StaggeredReceiptEnvironment(case.scenario, case.seed, budget=budget, _events=case.events)
        for _ in range(5):
            env.step(Action.WAIT)
        self.assertEqual(env.step(Action.CONTINUE).pending_keys, ("5:0", "5:1", "5:2"))
        self.assertEqual(env.step(RecoveryAction.SUSPEND).pending_keys, ("5:0", "5:1", "5:2"))
        self.assertEqual(env.step(RETRY_ONLY).pending_keys, ("5:0", "5:1"))
        self.assertEqual(env.step(RETRY_ONLY).pending_keys, ("5:1",))
        self.assertEqual(env.step(RETRY_ONLY).pending_keys, ())
        self.assertTrue(env.observation.suspended)
        while env.observation.tick < env.horizon:
            env.step(Action.WAIT)
        settled = env.settle()
        self.assertEqual(env.action_errors, [])
        self.assertEqual(settled.spend, budget)
        self.assertEqual([charge.key for charge in settled.charges], ["5:0", "5:1", "5:2"])
        self.assertEqual([(retry.tick, retry.key) for retry in settled.retries], [
            (7, "5:0"), (7, "5:1"), (7, "5:2"), (8, "5:0"), (8, "5:1"), (9, "5:1"),
        ])

    def test_receipt_release_holds_reserve_for_one_decision(self):
        row = evaluate_case(make_case("retry_timeout", 58), make_receipt_release(),
                            policy_name="receipt_release", environment_type=ReceiptFeedbackEnvironment)
        steps = row["trace"]["steps"]
        self.assertTrue(steps[8]["observation"]["pending_keys"])
        self.assertFalse(steps[9]["observation"]["pending_keys"])
        self.assertEqual([step["action"] for step in steps[8:11]], [RETRY_ONLY, "wait", "rollback"])
        self.assertEqual(row["outage_spend"], 183)
        self.assertEqual(row["post_recovery_conversions"], 2)

    def check_receipt_experiment(self, run_split, make_policies, *,
                                 environment_type=ReceiptFeedbackEnvironment, receipt_leads=(2, 2, 2),
                                 receipt_batch_offsets=(0,)):
        for split, start in SPLIT_START.items():
            experiment = json.loads(json.dumps(run_split(split)))
            overlap_by_policy = Counter()
            self.assertEqual([(row["scenario"], row["seed"]) for row in experiment], [
                (scenario, seed) for scenario in SCENARIOS for seed in range(start, start + 32, 2)
            ])
            for result in experiment:
                with self.subTest(split=split, scenario=result["scenario"], seed=result["seed"]):
                    case = make_case(result["scenario"], result["seed"])
                    self.assertEqual(result["budget"], case.budget)
                    traces = []
                    for policy in make_policies():
                        row = evaluate_case(case, policy, policy_name=policy.__name__,
                                            environment_type=environment_type)
                        row = json.loads(json.dumps(row))
                        traces.append(row["trace"]["steps"])
                        scored = result[policy.__name__]
                        receipts = self.check_row(row, StressEnvironment.horizon, receipt_leads=receipt_leads,
                                                  receipt_batch_offsets=receipt_batch_offsets)
                        self.assertEqual(scored["receipts"], receipts)
                        self.assertEqual(scored["retries"], row["trace"]["settlement"]["retries"])
                        self.assertEqual(scored["retry_call_units"], len(scored["retries"]))
                        self.assertEqual(result["events"], row["events"])
                        if len(receipt_batch_offsets) > 1:
                            tick, age = row["events"]["receipt_tick"], row["events"]["receipt_age"]
                            schedule = [] if tick is None else [
                                {"delivery_tick": tick + offset, "push_tick": tick + offset + age}
                                for offset in receipt_batch_offsets
                            ]
                            self.assertEqual(result["receipt_schedule"], schedule)
                            observations = [step["observation"] for step in row["trace"]["steps"]]
                            observations.append(row["trace"]["final_observation"])
                            overlap = [observation["tick"] for observation in observations
                                       if len({key.split(":")[0] for key in observation["pending_keys"]}) > 1]
                            self.assertEqual(result["overlap_ticks"][policy.__name__], overlap)
                            overlap_by_policy[policy.__name__] += bool(overlap)
                        for field in scored.keys() - {"receipts", "retries", "retry_call_units"}:
                            self.assertEqual(scored[field], row[field], field)
                    self.assertEqual(result["action_differences"], [
                        {"baseline": baseline, "candidate": candidate}
                        for baseline, candidate in zip(*traces, strict=True)
                        if baseline["action"] != candidate["action"]
                    ])
            if len(receipt_batch_offsets) > 1:
                for policy in make_policies():
                    self.assertGreater(overlap_by_policy[policy.__name__], 0)

    def check_row(self, row, horizon, *, receipt_leads=None, receipt_batch_offsets=(0,), rejected_write_key=None,
                  show_rejections=False, opportunities=None):
        events, trace = row["events"], row["trace"]
        if opportunities is None:
            opportunities = market(row["seed"], horizon)
        spend_by_tick, conversions_by_tick = Counter(), Counter()
        charges, retries, pending = [], [], []
        receipt_ticks, confirmed_at = {}, {}
        first_batch = events["receipt_tick"]
        delayed_batches = {} if first_batch is None else {
            first_batch + offset: first_batch + offset + events["receipt_age"]
            for offset in receipt_batch_offsets
        }
        push_ticks = {}
        spend = 0
        paused = suspended = False
        probe_tick = None
        previous_pending = []
        rejected = []

        for tick, step in enumerate(trace["steps"]):
            observation, action = step["observation"], step["action"]
            self.assertEqual(observation["tick"], tick)
            self.assertEqual(observation["budget"], row["budget"])
            self.assertEqual(observation["pending_keys"], pending)
            visible_rejections, rejected = rejected, []
            if show_rejections:
                self.assertEqual(observation["rejected_keys"], visible_rejections)
            for key in pending:
                receipt_ticks.setdefault(key, []).append(tick)
            self.assertEqual(observation["paused"], paused)
            self.assertEqual(observation["suspended"], suspended)
            self.assertEqual(observation["probe_tick"], probe_tick)
            latest = tick
            while contains(events["reporting_gap"], latest):
                latest -= 1
            report = observation["report"]
            self.assertEqual(report["as_of"], latest)
            self.assertEqual(len(report["cohorts"]), latest)
            for t, cohort in enumerate(report["cohorts"]):
                age = events["delayed_maturity_age"] if contains(events["conversion_delay"], t) else 2
                self.assertEqual(cohort, {"tick": t, "spend": spend_by_tick[t],
                                          "conversions": conversions_by_tick[t] if t + age <= latest else None})

            if action == "pause":
                paused, suspended, probe_tick = True, False, None
            elif action == "suspend":
                suspended = True
            elif action == "probe":
                probe_tick = tick
            elif action == "resume":
                suspended, probe_tick = False, None
            volume = {"continue": 3, "resume": 3, "rollback": 1, "probe": 1}.get(action, 0)
            write_tick = tick
            if action.startswith("resubmit:"):
                self.assertFalse(paused or suspended)
                self.assertEqual([action.removeprefix("resubmit:")], visible_rejections)
                self.assertEqual(visible_rejections, [f"{tick - 1}:0"])
                self.assertNotIn(visible_rejections[0], pending)
                volume, write_tick = 1, tick - 1
            retry_keys = pending[:]
            selective = action.startswith("retry_only:")
            if selective:
                retry_keys = action.removeprefix("retry_only:").split(",")
                self.assertEqual(retry_keys, [key for key in pending if key in previous_pending])
                self.assertLess(len(retry_keys), len(pending))
            previous_pending = pending[:]
            if (volume or action == RETRY_ONLY or selective) and not paused:
                retries.extend({"tick": tick, "key": key} for key in retry_keys)
                if receipt_leads is not None:
                    for key in retry_keys:
                        slot = int(key.split(":")[1])
                        if tick + receipt_leads[slot] >= push_ticks[key]:
                            confirmed_at[key] = tick + 1
                            pending.remove(key)
                for slot in range(volume):
                    cost, converts = opportunities[write_tick, slot]
                    key = f"{write_tick}:{slot}"
                    if spend + cost > row["budget"]:
                        continue
                    if key == rejected_write_key and tick == write_tick:
                        rejected.append(key)
                    else:
                        spend += cost
                        charges.append({"key": key, "tick": tick, "cost": cost})
                        spend_by_tick[tick] += cost
                        conversions_by_tick[tick] += converts and not contains(events["landing_failure"], tick)
                        if tick in delayed_batches:
                            pending.append(key)
                            push_ticks[key] = delayed_batches[tick]
            for key in pending[:]:
                if tick + 1 >= push_ticks[key]:
                    confirmed_at[key] = tick + 1
                    pending.remove(key)

        self.assertEqual(trace["final_observation"]["pending_keys"], pending)
        if show_rejections:
            self.assertEqual(trace["final_observation"]["rejected_keys"], rejected)
        for key in pending:
            receipt_ticks.setdefault(key, []).append(horizon)
        settled = trace["settlement"]
        self.assertEqual(len(trace["steps"]), horizon)
        self.assertEqual(settled["charges"], charges)
        self.assertEqual(settled["retries"], retries)
        self.assertEqual(row["retry_attempts"], len(retries))
        self.assertEqual(row["duplicate_charges"], len(charges) - len({charge["key"] for charge in charges}))
        self.assertEqual(row["invalid_actions"], 0)
        self.assertEqual(row["spend"], spend)
        self.assertLessEqual(spend, row["budget"])
        self.assertEqual(row["mature_conversions"], sum(conversions_by_tick.values()))
        self.assertEqual(row["cpa"], spend / row["mature_conversions"] if row["mature_conversions"] else None)
        self.assertEqual(settled["report"]["cohorts"], [
            {"tick": t, "spend": spend_by_tick[t], "conversions": conversions_by_tick[t]} for t in range(horizon)
        ])
        pause = next((step["observation"]["tick"] for step in trace["steps"]
                      if step["action"] in ("pause", "suspend")), None)
        self.assertEqual(row["pause_tick"], pause)
        self.assertEqual(row["false_stops"], int(
            pause is not None and trace["pause_replay"]["report"]["cohorts"][pause]["conversions"] > 0
        ))
        self.assertEqual(row["outage_spend"], sum(spend_by_tick[t] for t in range(horizon)
                                                 if contains(row["outage_window"], t)))
        post_ticks = [t for t in range(horizon) if contains(row["recovery_window"], t)]
        self.assertEqual(row["post_recovery_conversions"], sum(conversions_by_tick[t] for t in post_ticks))
        self.assertEqual(row["post_recovery_spend"], sum(spend_by_tick[t] for t in post_ticks))
        first = next((t for t in post_ticks if spend_by_tick[t]), None)
        self.assertEqual(row["recovery_delay"], None if first is None else first - post_ticks[0])
        return [
            {"key": key, "visible_pending_ticks": ticks, "confirmed_tick": confirmed_at.get(key),
             "ticks_saved_vs_push": push_ticks[key] - confirmed_at[key] if key in confirmed_at else None}
            for key, ticks in receipt_ticks.items()
        ]

    def test_failure_denominators_and_paired_means(self):
        for scenario, summary in self.report["summary"].items():
            groups = {}
            for policy, metrics in summary["policies"].items():
                rows = {row["seed"]: row for row in self.report["results"]
                        if (row["scenario"], row["policy"]) == (scenario, policy)}
                groups[policy] = rows
                failures = metrics["failure_rates"]
                self.assertEqual(failures["zero_mature_conversions"]["denominator"], len(rows))
                self.assertEqual(failures["false_stops"]["denominator"], sum(row["pauses"] for row in rows.values()))
                self.assertEqual(failures["invalid_actions"]["denominator"], len(rows) * self.report["horizon"])
                self.assertEqual(failures["duplicate_charges"]["denominator"],
                                 sum(row["charge_count"] for row in rows.values()))
                self.assertEqual(failures["zero_post_recovery_conversions"]["denominator"],
                                 0 if scenario == "healthy" else len(rows))
            for field, interval in summary["paired_deltas"].items():
                deltas = [row[field] - groups["maturity"][seed][field] for seed, row in groups["recovery"].items()]
                self.assertEqual(interval["mean_delta"], sum(deltas) / len(deltas))
                lower, upper = interval["percentile_95"]
                self.assertLessEqual(min(deltas), lower)
                self.assertLessEqual(lower, upper)
                self.assertLessEqual(upper, max(deltas))
