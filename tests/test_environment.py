import unittest
from dataclasses import asdict

from adagentbench import Action, Environment


def run(environment, actions=None):
    observations = [environment.observation]
    actions = [Action.CONTINUE] * environment.horizon if actions is None else actions
    for action in actions:
        observations.append(environment.step(action))
    return observations, environment.settle()


def cohort(observation, tick):
    return next(row for row in observation.report.cohorts if row.tick == tick)


class ScenarioTests(unittest.TestCase):
    def test_reporting_gap_freezes_report_then_recovers_all_cohorts(self):
        observations, result = run(Environment("reporting_gap", seed=0))
        self.assertEqual([observations[t].report.as_of for t in (2, 3, 4, 5, 6)],
                         [2, 2, 2, 2, 6])
        self.assertEqual([row.tick for row in observations[6].report.cohorts], list(range(6)))
        before = sum(row.spend for row in observations[2].report.cohorts)
        after = sum(row.spend for row in observations[6].report.cohorts)
        self.assertGreater(after, before)
        self.assertEqual(after - before,
                         sum(charge.cost for charge in result.charges if 2 <= charge.tick < 6))

    def test_conversion_delay_keeps_spend_fresh_and_backfills_original_cohort(self):
        observations, _ = run(Environment("conversion_delay", seed=0))
        early = cohort(observations[3], 2)
        self.assertEqual(observations[3].report.as_of, 3)
        self.assertGreater(early.spend, 0)
        self.assertIsNone(early.conversions)
        self.assertIsNone(cohort(observations[6], 2).conversions)
        mature = cohort(observations[7], 2)
        self.assertEqual(mature.spend, early.spend)
        self.assertGreater(mature.conversions, 0)
        self.assertEqual(cohort(observations[8], 2), mature)

    def test_landing_failure_spends_but_mature_conversions_are_zero_during_fault(self):
        _, result = run(Environment("landing_failure", seed=0))
        for tick in (2, 3, 4):
            row = result.report.cohorts[tick]
            self.assertGreater(row.spend, 0)
            self.assertEqual(row.conversions, 0)
        self.assertGreater(result.mature_conversions, 0)

    def test_retry_timeout_reuses_pending_keys_without_recharging(self):
        observations, result = run(Environment("retry_timeout", seed=0))
        delayed_keys = {charge.key for charge in result.charges if charge.tick == 2}
        self.assertTrue(delayed_keys)
        self.assertEqual(set(observations[3].pending_keys), delayed_keys)
        self.assertEqual(set(observations[4].pending_keys), delayed_keys)
        self.assertFalse(observations[5].pending_keys)
        self.assertEqual(result.retry_attempts, 2 * len(delayed_keys))
        charge_keys = [charge.key for charge in result.charges]
        self.assertEqual(len(charge_keys), len(set(charge_keys)))
        self.assertEqual(result.spend, sum(charge.cost for charge in result.charges))
        _, ordinary = run(Environment("reporting_gap", seed=0))
        self.assertEqual(result.charges, ordinary.charges)


class InvariantTests(unittest.TestCase):
    def test_pending_business_key_can_be_retried_at_exact_budget_cap(self):
        _, uncapped = run(Environment("retry_timeout", seed=0, budget=10_000))
        budget = sum(charge.cost for charge in uncapped.charges[:7])
        observations, capped = run(Environment("retry_timeout", seed=0, budget=budget))
        delayed_key, = observations[3].pending_keys
        self.assertEqual(capped.spend, budget)
        self.assertEqual(capped.charges, uncapped.charges[:7])
        self.assertEqual([(retry.tick, retry.key) for retry in capped.retries],
                         [(3, delayed_key), (4, delayed_key)])
        self.assertFalse(observations[5].pending_keys)

    def test_budget_caps_spend_even_with_retries_and_can_be_zero(self):
        _, limited = run(Environment("retry_timeout", seed=0, budget=850))
        self.assertGreater(limited.spend, 0)
        self.assertLessEqual(limited.spend, limited.budget)
        self.assertGreater(limited.retry_attempts, 0)
        self.assertLessEqual(sum(charge.cost for charge in limited.charges), 850)
        _, empty = run(Environment("retry_timeout", seed=0, budget=0))
        self.assertEqual((empty.spend, empty.mature_conversions, empty.retry_attempts), (0, 0, 0))

    def test_wait_skips_one_tick_rollback_limits_volume_and_pause_latches(self):
        environment = Environment("reporting_gap", seed=0, budget=10_000)
        actions = [Action.CONTINUE, Action.WAIT, Action.ROLLBACK, Action.CONTINUE, Action.PAUSE]
        actions += [Action.CONTINUE] * (environment.horizon - len(actions))
        observations, result = run(environment, actions)
        counts = [sum(charge.tick == tick for charge in result.charges)
                  for tick in range(environment.horizon)]
        self.assertEqual(counts, [3, 0, 1, 3, 0, 0, 0, 0])
        self.assertTrue(all(obs.paused for obs in observations[5:]))
        self.assertEqual(observations[-1].report.as_of, environment.horizon)

    def test_wait_does_not_retry_and_preserves_receipt_delivery(self):
        environment = Environment("retry_timeout", seed=0)
        actions = [Action.CONTINUE] * environment.horizon
        actions[3:5] = [Action.WAIT, Action.WAIT]
        observations, result = run(environment, actions)
        self.assertTrue(observations[3].pending_keys)
        self.assertFalse(observations[5].pending_keys)
        self.assertEqual(result.retry_attempts, 0)

    def test_replay_keeps_shared_opportunities_when_earlier_actions_differ(self):
        first = Environment("reporting_gap", seed=4, budget=10_000)
        second = Environment("reporting_gap", seed=4, budget=10_000)
        _, baseline = run(first)
        actions = [Action.WAIT, Action.ROLLBACK] + [Action.CONTINUE] * (second.horizon - 2)
        _, changed = run(second, actions)
        self.assertEqual([c for c in baseline.charges if c.tick >= 2],
                         [c for c in changed.charges if c.tick >= 2])
        self.assertEqual(baseline.report.cohorts[2:], changed.report.cohorts[2:])
        self.assertLess(changed.spend, baseline.spend)
        self.assertEqual(baseline, run(Environment("reporting_gap", seed=4, budget=10_000))[1])
        self.assertNotEqual(baseline.charges, run(Environment("reporting_gap", seed=5,
                                                             budget=10_000))[1].charges)

    def test_initial_observation_contains_no_market_identity_or_future_data(self):
        first = Environment("landing_failure", seed=0).observation
        second = Environment("retry_timeout", seed=99).observation
        self.assertEqual(first, second)
        self.assertEqual(asdict(first), {
            "tick": 0, "budget": 2200, "report": {"as_of": 0, "cohorts": ()},
            "pending_keys": (), "paused": False,
        })

    def test_settlement_waits_for_maturity_without_adding_spend(self):
        environment = Environment("conversion_delay", seed=0, budget=10_000)
        with self.assertRaises(RuntimeError):
            environment.settle()
        observations, result = run(environment)
        self.assertIsNone(cohort(observations[-1], 4).conversions)
        self.assertTrue(all(row.conversions is not None for row in result.report.cohorts))
        self.assertEqual(result.spend, sum(row.spend for row in observations[-1].report.cohorts))
        self.assertEqual(result.mature_conversions, sum(row.conversions for row in result.report.cohorts))
        self.assertEqual(environment.settle(), result)
        with self.assertRaises(RuntimeError):
            environment.step(Action.CONTINUE)


if __name__ == "__main__":
    unittest.main()
