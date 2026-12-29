from math import fsum
import unittest

from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate
from examples.generator_recovery_short_boost_headroom import BOUNDS, CANDIDATE, CONTROL
from test_generator_recovery_capacity import report


class GeneratorRecoveryShortBoostHeadroomTest(unittest.TestCase):
    def test_misses_reconcile_with_the_shared_trial_and_delivery_bound(self):
        prior, result = report(60), report(61)
        misses = [row for row in prior['development']
                  if not fits_gate(row['arms'][CANDIDATE], row['minimum_impressions'])]
        self.assertEqual(len(result['misses']), 2)
        for row, audit in zip(misses, result['misses'], strict=True):
            self.assertEqual(audit['case'], row['case'])
            arms = row['arms']
            floor = delivery_floor(arms['A'], arms['B'])
            self.assertEqual(audit['minimum_impressions'], floor)
            candidate = arms[CANDIDATE]
            fixed = audit['fixed_suffix']
            start = fixed['first_step']
            prefix = candidate['trace'][:start]
            self.assertEqual(start, candidate['event']['step'])
            self.assertEqual(audit['trial_step'], start - 1)
            self.assertEqual(prefix[-1]['health_action'], 'probe')
            self.assertEqual(fixed['trace'][0]['observation'], candidate['trace'][start]['observation'])
            self.assertTrue(all(tick['pacing_multiplier'] == 3 for tick in fixed['trace']))
            self.assertEqual(fixed['recovery_delay_ticks'], candidate['recovery_delay_ticks'])
            self.assertEqual(fixed['outage_spend'], candidate['outage_spend'])
            ledger = [tick['settlement'] for tick in prefix + fixed['trace']]
            self.assertEqual(fixed['impressions'], sum(tick['wins'] for tick in ledger))
            self.assertEqual(fixed['mature_conversions'], sum(tick['conversions'] for tick in ledger))
            self.assertAlmostEqual(fixed['ad_spend'], fsum(tick['spend'] for tick in ledger))
            self.assertEqual(fixed['hard_overrun'], 0)
            self.assertAlmostEqual(fixed['net_contribution'],
                                   MARGIN * fixed['mature_conversions'] - fixed['ad_spend'])

            bounds = audit['bounds']
            prefix_wins = sum(tick['settlement']['wins'] for tick in prefix)
            self.assertEqual(bounds['prefix']['impressions'], prefix_wins)
            self.assertAlmostEqual(bounds['remaining_budget'],
                                   fixed['budget'] - fsum(tick['settlement']['spend'] for tick in prefix))
            self.assertEqual(bounds['required_impressions'], floor - prefix_wins)
            self.assertEqual([tick['step'] for tick in bounds['tick_eligibility']],
                             list(range(start, len(ledger))))
            for tick, settlement in zip(bounds['tick_eligibility'], ledger[start:], strict=True):
                self.assertEqual(tick['actual_quote_eligible'],
                                 settlement['wins'] + settlement['budget_blocked_wins'])
                self.assertGreaterEqual(tick['envelope_eligible'], tick['actual_quote_eligible'])
            for name, field in zip(BOUNDS, ('actual_quote_eligible', 'envelope_eligible'), strict=True):
                relaxed = bounds[name]
                self.assertEqual(relaxed['eligible_opportunities'],
                                 sum(tick[field] for tick in bounds['tick_eligibility']))
                ceiling = prefix_wins + relaxed['maximum_impressions']
                self.assertEqual(relaxed['whole_case_maximum_impressions'], ceiling)
                self.assertEqual(audit['remaining_shortfall'][name], max(0, floor - ceiling))
                best = relaxed['best_feasible']
                if ceiling < floor:
                    self.assertIsNone(best)
                    self.assertIsNone(relaxed['whole_case_net_ceiling_at_floor'])
                else:
                    self.assertGreaterEqual(best['impressions'] + prefix_wins, floor)
                    self.assertLessEqual(best['ad_spend'], bounds['remaining_budget'])
                    self.assertAlmostEqual(relaxed['whole_case_net_ceiling_at_floor'],
                                           bounds['prefix']['net_contribution'] + best['net_contribution'])

        summary = result['development_summary']
        self.assertEqual(summary['strongest_control_net'],
                         prior['development_summary']['arms'][CONTROL]['net_contribution'])
        patched_net = fsum(
            row['arms'][CANDIDATE]['net_contribution'] for row in prior['development'] if row not in misses
        ) + fsum(row['fixed_suffix']['net_contribution'] for row in result['misses'])
        self.assertAlmostEqual(summary['fixed_suffix']['actual_net_delta'],
                               patched_net - summary['strongest_control_net'])
        for name in BOUNDS:
            expected_passes = summary['cases'] - sum(row['remaining_shortfall'][name] > 0 for row in result['misses'])
            for panel in summary[name].values():
                self.assertEqual(panel['delivery_passes'], expected_passes)
                self.assertIsNone(panel['net_delta_at_floor'])
                self.assertFalse(panel['joint_gate_pass'])
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
