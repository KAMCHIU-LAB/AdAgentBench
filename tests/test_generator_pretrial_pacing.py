from math import fsum
import unittest

from examples.generator_pretrial_pacing import CANDIDATE, CONTROL, REFERENCE
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from test_generator_recovery_capacity import report


class GeneratorPretrialPacingTest(unittest.TestCase):
    def test_paired_trace_changes_only_the_early_multiplier_schedule(self):
        prior, result = report(60), report(62)
        self.assertEqual(result['identity'], prior['identity'])
        self.assertEqual(result['development_seeds'], prior['development_seeds'])
        for archived, row in zip(prior['development'], result['development'], strict=True):
            self.assertEqual(row['case'], archived['case'])
            arms = row['arms']
            floor = delivery_floor(archived['arms']['A'], archived['arms']['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            reference, candidate = (arms[name]['trace'] for name in (REFERENCE, CANDIDATE))
            self.assertEqual(reference[0]['observation'], candidate[0]['observation'])
            self.assertEqual([tick['pacing_multiplier'] for tick in reference[:8]], [0.8] * 8)
            self.assertEqual([tick['pacing_multiplier'] for tick in candidate[:8]], [1.25] * 8)
            for base, changed in zip(reference, candidate, strict=True):
                obs = changed['observation']
                self.assertEqual(obs['opportunities'], base['observation']['opportunities'])
                self.assertEqual(changed['health_action'], base['health_action'])
                self.assertNotIn('settlement', obs)
                if obs['step'] >= 8:
                    self.assertEqual(changed['pacing_multiplier'], base['pacing_multiplier'])
                if row['case']['scenario'] != 'landing_outage':
                    self.assertEqual(changed['health_action'], 'resume')
            for name in (REFERENCE, CANDIDATE):
                arm = arms[name]
                ledger = [tick['settlement'] for tick in arm['trace']]
                impressions = sum(tick['wins'] for tick in ledger)
                conversions = sum(tick['conversions'] for tick in ledger)
                spend = fsum(tick['spend'] for tick in ledger)
                self.assertEqual(arm['impressions'], impressions)
                self.assertEqual(arm['mature_conversions'], conversions)
                self.assertAlmostEqual(arm['ad_spend'], spend)
                self.assertAlmostEqual(arm['net_contribution'], MARGIN * conversions - spend)
                self.assertLessEqual(spend, arm['budget'] + 1e-9)

    def test_from_trial_bound_keeps_the_right_prefix_and_gate(self):
        prior, result = report(61), report(62)
        audited = [row for row in result['development'] if 'trial_audit' in row]
        self.assertEqual([row['case'] for row in audited], [row['case'] for row in prior['misses']])
        for row in audited:
            audit = row['trial_audit']
            trial, floor = audit['trial_step'], row['minimum_impressions']
            for name in (REFERENCE, CANDIDATE):
                arm = row['arms'][name]
                bounds = audit['from_trial'][name]
                self.assertEqual(bounds['prefix_ticks'], trial)
                prefix = [tick['settlement'] for tick in arm['trace'][:trial]]
                self.assertEqual(bounds['prefix']['impressions'], sum(tick['wins'] for tick in prefix))
                self.assertAlmostEqual(bounds['remaining_budget'],
                                       arm['budget'] - fsum(tick['spend'] for tick in prefix))
                self.assertEqual(arm['trace'][trial]['health_action'], 'probe')
                trial_quotes = bounds['tick_eligibility'][0]
                self.assertEqual(trial_quotes['step'], trial)
                self.assertEqual(trial_quotes['actual_quote_eligible'], trial_quotes['envelope_eligible'])
                envelope = bounds['quote_envelope']
                maximum = envelope['whole_case_maximum_impressions']
                self.assertGreaterEqual(maximum, arm['impressions'])
                self.assertEqual(audit['remaining_shortfall'][name], max(0, floor - maximum))
                self.assertEqual(envelope['whole_case_net_ceiling_at_floor'] is None, maximum < floor)

        summary = result['development_summary']
        passes = sum(row['arms'][CANDIDATE]['impressions'] >= row['minimum_impressions']
                     and row['arms'][CANDIDATE]['hard_overrun'] == 0 for row in result['development'])
        delta = fsum(row['arms'][CANDIDATE]['net_contribution'] - row['arms'][CONTROL]['net_contribution']
                     for row in result['development'])
        self.assertEqual(summary['arms'][CANDIDATE]['delivery_passes'], passes)
        self.assertAlmostEqual(summary['net_delta_vs_strongest_control'], delta)
        self.assertEqual(summary['joint_gate_pass'], passes == len(result['development']) and delta > 0)
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
