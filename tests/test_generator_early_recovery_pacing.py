from math import fsum
import unittest

from examples.generator_early_recovery_pacing import CANDIDATE, menu_bounds
from test_generator_recovery_capacity import report


class GeneratorEarlyRecoveryPacingTest(unittest.TestCase):
    def test_acceleration_reconciles_delivery_economics_and_health(self):
        stage52, stage54, stage55, current = (report(stage) for stage in (52, 54, 55, 56))
        new_arms = []
        repaired = []
        for original, prior, row in zip(stage52['development'], stage54['development'],
                                        current['development'], strict=True):
            with self.subTest(case=row['case']):
                self.assertEqual(row['case'], prior['case'])
                self.assertEqual(row['case'], original['case'])
                arm = row['arms'][CANDIDATE]
                control = prior['arms']['higher_both']
                new_arms.append(arm)
                floor = (98 * max(original['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                self.assertGreaterEqual(arm['impressions'], floor)
                self.assertEqual(arm['hard_overrun'], 0)
                self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
                self.assertEqual(arm['recovery_delay_ticks'], control['recovery_delay_ticks'])
                for i, (tick, ref) in enumerate(zip(arm['trace'], control['trace'], strict=True)):
                    self.assertEqual(tick['health_action'], ref['health_action'])
                    if i < 16:
                        self.assertEqual(tick['pacing_multiplier'], 1.25)
                        self.assertEqual(ref['pacing_multiplier'], 0.8)
                    if row['trial_step'] is not None and i >= row['trial_step']:
                        self.assertAlmostEqual(tick['effective_ratio'], 3 * tick['observation']['proposed_ratio'])
                    if row['case']['scenario'] in ('healthy', 'report_delay'):
                        self.assertEqual(tick['health_action'], 'resume')
                ledger = [tick['settlement'] for tick in arm['trace']]
                self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                self.assertAlmostEqual(arm['net_contribution'], 10 * arm['mature_conversions'] - arm['ad_spend'])
                if prior['best_feasible_menu_arm'] is None:
                    repaired.append(row['case'])
                    self.assertEqual(row['best_feasible_menu_arm'], CANDIDATE)
        self.assertEqual(repaired, [row['case'] for row in stage55['misses']])
        summary = current['development_summary']
        strongest_net, strongest = max((score['net_contribution'], name)
                                       for name, score in stage54['development_summary']['arms'].items())
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        self.assertAlmostEqual(summary['net_delta_vs_strongest_control'],
                               fsum(arm['net_contribution'] for arm in new_arms) - strongest_net)
        self.assertFalse(summary['joint_gate_pass'])
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])

    def test_menu_cannot_route_identical_initial_observations_using_outcomes(self):
        def arm(net, impressions):
            return {'net_contribution': net, 'impressions': impressions, 'hard_overrun': 0,
                    'trace': [{'observation': {'step': 0, 'budget': 100}}]}

        prior = [{'arms': {'reserve': arm(100, 10)}}, {'arms': {'reserve': arm(100, 9)}}]
        rows = [
            {'minimum_impressions': 10, 'arms': {CANDIDATE: arm(50, 10)}},
            {'minimum_impressions': 10, 'arms': {CANDIDATE: arm(75, 10)}},
        ]
        bounds = menu_bounds(rows, prior, 150)
        self.assertEqual(bounds['delivery_cases'], 2)
        self.assertEqual(bounds['pooled_delta_at_floor'], 25)
        self.assertEqual(bounds['identical_first_observation_groups'], 1)
        self.assertEqual(bounds['groups_with_common_feasible_prefix'], 1)
        self.assertEqual(bounds['first_observation_consistent_delta_ceiling'], -25)

        rows[0]['arms'][CANDIDATE]['impressions'] = 9
        bounds = menu_bounds(rows, prior, 150)
        self.assertEqual(bounds['delivery_cases'], 2)
        self.assertEqual(bounds['groups_with_common_feasible_prefix'], 0)
        self.assertIsNone(bounds['first_observation_consistent_delta_ceiling'])
