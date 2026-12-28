from math import fsum
import unittest

from examples.generator_recovery_pacing import MARGIN
from examples.generator_recovery_reach import LOWER_MULTIPLIERS
from examples.generator_recovery_quality import FIXED
from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryReachTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = report(51)
        prior = report(50)
        cls.anchor = next(row for row in prior['test'] if row['case'] == cls.result['case'])

    def test_fixed_replay_and_nested_quote_bounds(self):
        result = self.result
        fixed = result['fixed']
        self.assertEqual(fixed['trace'], trace(self.anchor, FIXED))
        floor = (98 * max(self.anchor['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
        self.assertEqual(result['minimum_impressions'], floor)
        audit = result['audit']
        prefix = fixed['trace'][:audit['prefix_ticks']]
        self.assertEqual(audit['prefix_ticks'], fixed['event']['step'])
        self.assertEqual(prefix[-1]['health_action'], 'probe')
        self.assertEqual(audit['prefix_impressions'], sum(tick['settlement']['wins'] for tick in prefix))
        self.assertAlmostEqual(audit['prefix_spend'], fsum(tick['settlement']['spend'] for tick in prefix))
        self.assertEqual(audit['required_suffix_impressions'], floor - audit['prefix_impressions'])
        bounds = (audit['fixed_3x_quotes'], result['weight_cap_quotes'], audit['unrestricted_quotes'])
        for key in ('eligible_opportunities', 'maximum_impressions'):
            self.assertEqual([bound[key] for bound in bounds], sorted(bound[key] for bound in bounds))
        for bound in bounds:
            best = bound['best_feasible']
            self.assertEqual(best is not None, bound['maximum_impressions'] >= audit['required_suffix_impressions'])
            if best is not None:
                self.assertLessEqual(best['ad_spend'], audit['remaining_budget'] + 1e-9)
                self.assertAlmostEqual(best['net_contribution'],
                                       best['mature_conversions'] * MARGIN - best['ad_spend'])
        ceiling = (audit['prefix_mature_conversions'] * MARGIN - audit['prefix_spend']
                   + bounds[1]['best_feasible']['net_contribution'])
        summary = result['diagnostic_summary']
        control = result['control_scores'][result['strongest_frozen_control']]
        self.assertAlmostEqual(summary['weight_cap_case_net_ceiling_at_floor'], ceiling)
        self.assertAlmostEqual(summary['weight_cap_net_headroom_vs_strongest_control'],
                               ceiling - control['net_contribution'])

    def test_single_tick_menu_scores_from_ledger(self):
        result = self.result
        fixed = result['fixed']['trace']
        first = result['audit']['prefix_ticks']
        trials = result['trials']
        self.assertEqual([(trial['changed_tick'], trial['multiplier']) for trial in trials],
                         [(step, multiplier) for step in range(first, len(fixed))
                          for multiplier in LOWER_MULTIPLIERS])
        control = result['control_scores'][result['strongest_frozen_control']]
        for trial in trials:
            step = trial['changed_tick']
            arm = trial['arm']
            self.assertEqual(arm['event'], result['fixed']['event'])
            ticks = fixed[:step] + arm['trace']
            self.assertEqual(len(ticks), len(fixed))
            self.assertEqual(ticks[step]['observation'], fixed[step]['observation'])
            for i, tick in enumerate(ticks[first:], first):
                self.assertEqual(tick['health_action'], 'resume')
                multiplier = trial['multiplier'] if i == step else 3.0
                self.assertEqual(tick['pacing_multiplier'], multiplier)
                self.assertEqual(tick['effective_ratio'], tick['observation']['proposed_ratio'] * multiplier)
            ledger = [tick['settlement'] for tick in ticks]
            self.assertEqual(arm['impressions'], sum(row['wins'] for row in ledger))
            self.assertEqual(arm['mature_conversions'], sum(row['conversions'] for row in ledger))
            self.assertAlmostEqual(arm['ad_spend'], fsum(row['spend'] for row in ledger))
            self.assertAlmostEqual(arm['net_contribution'], arm['mature_conversions'] * MARGIN - arm['ad_spend'])
            self.assertLessEqual(arm['impressions'], result['audit']['prefix_impressions']
                                 + result['weight_cap_quotes']['maximum_impressions'])
            self.assertEqual(trial['delivery_pass'], arm['impressions'] >= result['minimum_impressions']
                             and arm['ad_spend'] <= arm['budget'])
            self.assertAlmostEqual(trial['net_delta_vs_strongest_control'],
                                   arm['net_contribution'] - control['net_contribution'])
        summary = result['diagnostic_summary']
        self.assertEqual(summary['trials'], len(trials))
        self.assertEqual(summary['delivery_passes'], sum(trial['delivery_pass'] for trial in trials))
        self.assertEqual(summary['case_joint_passes'],
                         sum(trial['delivery_pass'] and trial['net_delta_vs_strongest_control'] > 0 for trial in trials))
        self.assertEqual(summary['maximum_replayed_impressions'], max(trial['arm']['impressions'] for trial in trials))
        self.assertEqual(result['model_calls'], 0)
        self.assertIsNone(result['model_latency_ns'])
        self.assertIsNone(result['model_cost'])
        self.assertIn('C', result['missing_arms'])
