from math import fsum
import unittest

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate
from examples.generator_strong_control_trial import ARMS, CANDIDATE, CONTROL
from examples.generator_supervision import ACTIONS
from test_generator_recovery_capacity import report


class GeneratorStrongControlTrialTest(unittest.TestCase):
    def test_trial_only_change_and_scores_reconcile_with_ledger(self):
        controls, result = (report(stage) for stage in (60, 67))
        for archived, row in zip(controls['development'], result['development'], strict=True):
            with self.subTest(case=row['case']):
                self.assertEqual(row['case'], archived['case'])
                base, candidate = archived['arms'][CONTROL], row['arms'][CANDIDATE]
                floor = delivery_floor(archived['arms']['A'], archived['arms']['B'])
                self.assertEqual(floor, row['minimum_impressions'])
                trial = candidate['shared_control_prefix_ticks']
                suffix = candidate['trace']
                if base['event'] is None:
                    self.assertEqual(trial, len(base['trace']))
                    self.assertEqual(suffix, [])
                    self.assertEqual(candidate['net_contribution'], base['net_contribution'])
                    self.assertEqual(candidate['healthy_pause_ticks'], 0)
                else:
                    self.assertEqual(trial, base['event']['step'] - 1)
                    self.assertEqual(suffix[0]['observation'], base['trace'][trial]['observation'])
                    self.assertEqual(suffix[0]['health_action'], 'probe')
                    self.assertEqual(suffix[0]['effective_ratio'],
                                     suffix[0]['observation']['proposed_ratio'] * ACTIONS['probe'])
                    self.assertEqual(candidate['event']['step'], trial + 1)
                trace = base['trace'][:trial] + suffix
                self.assertEqual([tick['health_action'] for tick in trace],
                                 [tick['health_action'] for tick in base['trace']])
                ledger = [tick['settlement'] for tick in trace]
                spend = fsum(tick['spend'] for tick in ledger)
                conversions = sum(tick['conversions'] for tick in ledger)
                self.assertEqual(candidate['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(candidate['mature_conversions'], conversions)
                self.assertAlmostEqual(candidate['ad_spend'], spend)
                self.assertAlmostEqual(candidate['net_contribution'], MARGIN * conversions - spend)
                self.assertLessEqual(spend, candidate['budget'] + 1e-9)
                if row['case']['scenario'] == 'landing_outage':
                    start, end = row['case']['window']
                    recovered = ledger[end:]
                    self.assertAlmostEqual(candidate['outage_spend'], fsum(tick['spend'] for tick in ledger[start:end]))
                    self.assertEqual(candidate['post_recovery_mature_conversions'],
                                     sum(tick['conversions'] for tick in recovered))
                    delay = next((i for i, tick in enumerate(recovered) if tick['wins']), None)
                    self.assertEqual(candidate['recovery_delay_ticks'], delay)

        self.assertEqual(totals(result['development'], ARMS), result['development_summary']['arms'])

    def test_relaxing_trial_includes_post_trial_purchases(self):
        controls, after_trial, result = (report(stage) for stage in (60, 66, 67))
        misses = result['control_misses']
        self.assertEqual([row['case_index'] for row in misses], [
            i for i, row in enumerate(result['development'])
            if not fits_gate(row['arms'][CONTROL], row['minimum_impressions'])
        ])
        for after, before in zip(after_trial['control_misses'], misses, strict=True):
            index = before['case_index']
            self.assertEqual(index, after['case_index'])
            row = result['development'][index]
            base = controls['development'][index]['arms'][CONTROL]
            trial = base['event']['step'] - 1
            prefix = [tick['settlement'] for tick in base['trace'][:trial]]
            audit = before['bounds']
            self.assertEqual(audit['prefix_ticks'], trial)
            self.assertEqual(audit['prefix']['impressions'], sum(tick['wins'] for tick in prefix))
            self.assertAlmostEqual(audit['remaining_budget'], base['budget'] - fsum(tick['spend'] for tick in prefix))
            self.assertEqual(audit['tick_eligibility'][0]['step'], trial)
            self.assertEqual(audit['tick_eligibility'][1:], after['bounds']['tick_eligibility'])
            maximum = audit['quote_envelope']['whole_case_maximum_impressions']
            self.assertGreaterEqual(maximum, after['bounds']['quote_envelope']['whole_case_maximum_impressions'])
            self.assertGreaterEqual(maximum, row['arms'][CANDIDATE]['impressions'])
            floor = row['minimum_impressions']
            self.assertEqual(before['from_trial_quote_envelope_shortfall'], max(0, floor - maximum))
            ceiling = audit['quote_envelope']['whole_case_net_ceiling_at_floor']
            self.assertEqual(ceiling is None, maximum < floor)
            if fits_gate(row['arms'][CANDIDATE], floor):
                self.assertLessEqual(row['arms'][CANDIDATE]['net_contribution'], ceiling + 1e-9)
