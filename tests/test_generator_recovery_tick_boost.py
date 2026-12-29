from math import fsum
import unittest

from examples.generator_recovery_event_menu import CANDIDATE, CONTROL, FIXED, SWITCH_STEP
from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate
from test_generator_recovery_capacity import report


class GeneratorRecoveryTickBoostTest(unittest.TestCase):
    def test_archived_boosts_reconcile_and_stay_inside_the_purchase_envelope(self):
        a_b, phase, prior, reference, result = (report(stage) for stage in (52, 54, 57, 58, 59))
        misses = iter(result['misses'])
        unchanged, maxima, ceilings = [], [], []
        stats = result['development_summary']
        strongest = stats['strongest_frozen_control']
        paired = zip(*(archive['development'] for archive in (a_b, phase, prior, reference)), strict=True)
        for controls, shared, fixed, adaptive in paired:
            floor = delivery_floor(controls['arms']['A'], controls['arms']['B'])
            base = adaptive['arms'][CANDIDATE]
            if fits_gate(base, floor):
                unchanged.append(shared['arms'][strongest]['net_contribution'])
                continue
            row = next(misses)
            self.assertEqual(row['case'], adaptive['case'])
            self.assertEqual(row['minimum_impressions'], floor)
            fixed_trace = shared['arms'][FIXED]['trace'][:SWITCH_STEP] + fixed['arms'][CONTROL]['trace']
            start = row['first_post_trial_step']
            trace = fixed_trace[:start] + base['trace']
            envelope = row['post_trial_purchase_bounds']['quote_envelope']
            self.assertEqual([c['boost_step'] for c in row['single_tick_boosts']], list(range(start, len(trace))))
            feasible = []
            for attempt in row['single_tick_boosts']:
                step, arm = attempt['boost_step'], attempt['arm']
                self.assertEqual(arm['trace'][0]['observation'], trace[step]['observation'])
                self.assertEqual(arm['trace'][0]['pacing_multiplier'], 3)
                self.assertEqual(arm['trace'][0]['settlement']['wins'] - trace[step]['settlement']['wins'],
                                 attempt['added_wins_at_step'])
                combined = trace[:step] + arm['trace']
                self.assertEqual([tick['health_action'] for tick in combined],
                                 [tick['health_action'] for tick in trace])
                ledger = [tick['settlement'] for tick in combined]
                self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                self.assertAlmostEqual(arm['net_contribution'], MARGIN * arm['mature_conversions'] - arm['ad_spend'])
                self.assertEqual(arm['outage_spend'], base['outage_spend'])
                self.assertEqual(arm['recovery_delay_ticks'], base['recovery_delay_ticks'])
                self.assertEqual(arm['hard_overrun'], 0)
                self.assertLessEqual(arm['impressions'], envelope['whole_case_maximum_impressions'])
                self.assertEqual(attempt['passes_delivery_and_budget'], fits_gate(arm, floor))
                if fits_gate(arm, floor):
                    self.assertLessEqual(arm['net_contribution'], envelope['whole_case_net_ceiling_at_floor'] + 1e-8)
                    feasible.append(arm['net_contribution'])
            maxima.append(max(feasible, default=None))
            self.assertEqual(maxima[-1], row['best_feasible_boost_net'])
            ceilings.append(envelope['whole_case_net_ceiling_at_floor'])

        self.assertIsNone(next(misses, None))
        self.assertEqual(stats['single_boost_hindsight_delivery_cases'],
                         len(unchanged) + sum(net is not None for net in maxima))
        self.assertAlmostEqual(stats['quote_envelope_net_ceiling_delta'],
                               fsum(unchanged + ceilings) - stats['strongest_control_net'])
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
