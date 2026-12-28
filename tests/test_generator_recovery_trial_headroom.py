from math import fsum
import unittest

from test_generator_recovery_capacity import report


class GeneratorRecoveryTrialHeadroomTest(unittest.TestCase):
    def test_misses_and_trial_boundary_reconcile_with_paired_ledger(self):
        current, prior, controls = (report(stage) for stage in (55, 54, 52))
        missed = [(row, control) for row, control in zip(prior['development'], controls['development'], strict=True)
                  if row['best_feasible_menu_arm'] is None]
        self.assertEqual(len(missed), 2)
        for result, (row, control) in zip(current['misses'], missed, strict=True):
            with self.subTest(case=result['case']):
                self.assertEqual(result['case'], row['case'])
                fixed = row['arms']['higher_both']
                trial = row['trial_step']
                floor = (98 * max(control['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(result['minimum_impressions'], floor)
                self.assertEqual(result['trial_step'], trial)
                before, after = (result['bounds'][name] for name in ('from_trial', 'after_trial'))
                for audit, start in ((before, trial), (after, trial + 1)):
                    self.assertEqual(audit['prefix_ticks'], start)
                    ledger = [tick['settlement'] for tick in fixed['trace'][:start]]
                    prefix = audit['prefix']
                    self.assertEqual(prefix['impressions'], sum(tick['wins'] for tick in ledger))
                    self.assertEqual(prefix['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                    self.assertAlmostEqual(audit['remaining_budget'],
                                           fixed['budget'] - fsum(tick['spend'] for tick in ledger))
                    self.assertEqual(audit['required_impressions'], floor - prefix['impressions'])
                    eligibility = audit['tick_eligibility']
                    self.assertEqual(eligibility[0]['step'], start)
                    self.assertEqual(audit['actual_quotes']['eligible_opportunities'],
                                     sum(tick['actual_quote_eligible'] for tick in eligibility))
                    envelope = audit['quote_envelope']
                    self.assertEqual(envelope['eligible_opportunities'],
                                     sum(tick['envelope_eligible'] for tick in eligibility))
                    self.assertLessEqual(audit['actual_quotes']['whole_case_maximum_impressions'],
                                         envelope['whole_case_maximum_impressions'])
                    self.assertLess(envelope['eligible_opportunities'], audit['required_impressions'])
                    self.assertIsNone(envelope['best_feasible'])
                    self.assertIsNone(envelope['whole_case_net_ceiling_at_floor'])
                first = before['tick_eligibility'][0]
                self.assertEqual(first['actual_quote_eligible'], first['envelope_eligible'])
                self.assertEqual(before['tick_eligibility'][1:], after['tick_eligibility'])
                self.assertGreaterEqual(before['quote_envelope']['whole_case_maximum_impressions'],
                                        after['quote_envelope']['whole_case_maximum_impressions'])
        for summary in current['diagnostic_summary'].values():
            self.assertEqual(summary['cases_reachable_in_envelope'], 0)
            self.assertIsNone(summary['conditional_panel_net_delta_ceiling'])
            self.assertIsNone(summary['optimistic_break_even_per_event'])
        self.assertEqual(current['model_calls'], 0)
        self.assertIsNone(current['model_latency_ns'])
        self.assertIsNone(current['model_cost'])
        self.assertIn('C', current['missing_arms'])
