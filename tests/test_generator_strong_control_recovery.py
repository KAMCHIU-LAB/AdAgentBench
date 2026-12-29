from collections import defaultdict
from math import fsum
import unittest

from examples.generator_recovery_pacing import MARGIN, delivery_floor, dumps, fits_gate
from examples.generator_strong_control_recovery import CANDIDATE, CAP, CONTROL, menu_bound
from test_generator_recovery_capacity import report


class GeneratorStrongControlRecoveryTest(unittest.TestCase):
    def test_menu_cannot_split_identical_observations(self):
        def outcome(impressions):
            return {'impressions': impressions, 'hard_overrun': 0, 'net_contribution': 6}

        rows = [
            {'minimum_impressions': 10, 'arms': {CONTROL: outcome(10), CANDIDATE: outcome(9)}},
            {'minimum_impressions': 10, 'arms': {CONTROL: outcome(9), CANDIDATE: outcome(10)}},
        ]
        shared = menu_bound(rows, [[0, 1]], 10)
        self.assertEqual(shared['feasible_cases'], 0)
        self.assertIsNone(shared['pooled_net_delta_at_floor'])
        self.assertEqual(shared['positive_inference_cost_headroom'], 0)
        separate = menu_bound(rows, [[0], [1]], 10)
        self.assertEqual(separate['feasible_cases'], 2)
        self.assertEqual(separate['positive_inference_cost_headroom'], 2)

    def test_reconcile_candidate_and_recovery_bounds_with_control_ledger(self):
        controls, result = (report(stage) for stage in (60, 66))
        rows = result['development']
        audits = {miss['case_index']: miss for miss in result['control_misses']}
        histories = defaultdict(list)
        for index, (archived, row) in enumerate(zip(controls['development'], rows, strict=True)):
            self.assertEqual(row['case'], archived['case'])
            base, candidate = archived['arms'][CONTROL], row['arms'][CANDIDATE]
            floor = delivery_floor(archived['arms']['A'], archived['arms']['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            event = base['event']
            start = candidate['shared_control_prefix_ticks']
            self.assertEqual(candidate['event'], event)
            if event is None:
                self.assertEqual(start, len(base['trace']))
                self.assertEqual(candidate['trace'], [])
                self.assertEqual(candidate['net_contribution'], base['net_contribution'])
                histories[None].append(index)
            else:
                self.assertEqual(start, event['step'])
                self.assertEqual(base['trace'][start - 1]['health_action'], 'probe')
                self.assertEqual(candidate['trace'][0]['observation'], event)
                self.assertEqual(candidate['trace'][0]['pacing_multiplier'], CAP)
                histories[dumps([tick['observation'] for tick in base['trace'][:start + 1]])].append(index)

            prefix = base['trace'][:start]
            ledger = [tick['settlement'] for tick in prefix + candidate['trace']]
            wins = sum(tick['wins'] for tick in ledger)
            conversions = sum(tick['conversions'] for tick in ledger)
            spend = fsum(tick['spend'] for tick in ledger)
            self.assertEqual(candidate['impressions'], wins)
            self.assertEqual(candidate['mature_conversions'], conversions)
            self.assertAlmostEqual(candidate['ad_spend'], spend)
            self.assertAlmostEqual(candidate['net_contribution'], MARGIN * conversions - spend)
            self.assertLessEqual(spend, base['budget'] + 1e-9)
            self.assertEqual(candidate['outage_spend'], base['outage_spend'])
            self.assertEqual(index in audits, not fits_gate(base, floor))
            if index not in audits:
                continue
            audit = audits[index]
            bounds = audit['bounds']
            self.assertEqual(bounds['prefix_ticks'], start)
            self.assertEqual(bounds['prefix']['impressions'], sum(tick['settlement']['wins'] for tick in prefix))
            self.assertAlmostEqual(bounds['remaining_budget'], base['budget'] - prefix[-1]['settlement']['cumulative_spend'])
            self.assertEqual(audit['fixed_3x']['trace'][0]['observation'], event)
            actual = bounds['actual_quotes']['whole_case_maximum_impressions']
            envelope = bounds['quote_envelope']['whole_case_maximum_impressions']
            self.assertLessEqual(audit['fixed_3x']['impressions'], actual)
            self.assertLessEqual(actual, envelope)
            self.assertLessEqual(candidate['impressions'], envelope)
            self.assertEqual(audit['quote_envelope_shortfall'], max(0, floor - envelope))
            ceiling = bounds['quote_envelope']['whole_case_net_ceiling_at_floor']
            if envelope < floor:
                self.assertIsNone(ceiling)
            elif fits_gate(candidate, floor):
                self.assertLessEqual(candidate['net_contribution'], ceiling + 1e-9)

        summary = result['development_summary']
        self.assertEqual([group['case_indices'] for group in summary['menu']['groups']], list(histories.values()))
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
        self.assertEqual(summary['joint_gate_pass'],
                         summary['arms'][CANDIDATE]['delivery_passes'] == len(rows)
                         and summary['arms'][CANDIDATE]['hard_overruns'] == 0
                         and summary['net_delta_vs_strongest_control'] > 0)
