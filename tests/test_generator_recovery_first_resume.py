from math import fsum
from types import SimpleNamespace
import unittest

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_first_resume import CAP, CANDIDATE, CONTROL, REFERENCE, THRESHOLD, first_resume
from examples.generator_recovery_pacing import MARGIN, delivery_floor, dumps, fits_gate
from test_generator_recovery_capacity import report


class GeneratorFirstResumeTest(unittest.TestCase):
    def test_boost_only_at_event_then_uses_current_adaptive_state(self):
        visible = SimpleNamespace(step=34, opportunities=300, budget_left=0.30, time_left=0.25)
        event = {'step': 34}
        self.assertEqual(first_resume(visible, event, 600), CAP)
        visible.step += 1
        self.assertEqual(first_resume(visible, event, 600),
                         adaptive_pacing(visible, event, 600, threshold=THRESHOLD))
        self.assertLess(first_resume(visible, event, 600), CAP)

    def test_archived_prefix_ledger_and_visible_menu(self):
        prior, result = (report(stage) for stage in (64, 65))
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
        rows = result['development']
        histories = []
        for previous, row in zip(prior['development'], rows, strict=True):
            self.assertEqual(row['case'], previous['case'])
            arms = row['arms']
            floor = delivery_floor(arms['A'], arms['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            candidate, reference = arms[CANDIDATE], previous['arms'][REFERENCE]
            event = reference['event']
            keep = candidate['shared_prefix_ticks']
            base = reference['trace']
            if event is None:
                self.assertEqual(candidate['trace'], [])
                self.assertEqual(candidate['net_contribution'], reference['net_contribution'])
                self.assertEqual(keep, len(base))
                histories.append(None)
            else:
                self.assertEqual(keep, event['step'])
                self.assertEqual(candidate['event'], base[keep]['observation'])
                self.assertEqual(candidate['trace'][0]['observation'], event)
                self.assertEqual(candidate['trace'][0]['pacing_multiplier'], CAP)
                self.assertEqual(base[keep - 1]['health_action'], 'probe')
                histories.append(dumps([tick['observation'] for tick in base[:keep + 1]]))
            ledger = [tick['settlement'] for tick in base[:keep] + candidate['trace']]
            wins = sum(tick['wins'] for tick in ledger)
            conversions = sum(tick['conversions'] for tick in ledger)
            spend = fsum(tick['spend'] for tick in ledger)
            self.assertEqual(candidate['impressions'], wins)
            self.assertEqual(candidate['mature_conversions'], conversions)
            self.assertAlmostEqual(candidate['ad_spend'], spend)
            self.assertAlmostEqual(candidate['net_contribution'], MARGIN * conversions - spend)
            self.assertLessEqual(spend, candidate['budget'] + 1e-9)

        summary = result['development_summary']
        menu = summary['menu']
        groups = menu['groups']
        self.assertEqual(sorted(i for group in groups for i in group['case_indices']), list(range(len(rows))))
        self.assertEqual(len(groups), len(set(histories)))
        for group in groups:
            indices = group['case_indices']
            self.assertEqual(len({histories[i] for i in indices}), 1)
            for name in (REFERENCE, CANDIDATE):
                options = [rows[i]['arms'][name] for i in indices]
                expected = None
                if all(fits_gate(arm, rows[i]['minimum_impressions'])
                       for i, arm in zip(indices, options, strict=True)):
                    expected = fsum(arm['net_contribution'] for arm in options)
                self.assertEqual(group['net_at_floor'][name], expected)
        nets = [group['best_net_at_floor'] for group in groups]
        strongest = summary['arms'][CONTROL]['net_contribution']
        expected = None if None in nets else fsum(nets) - strongest
        self.assertEqual(menu['net_delta_at_floor'], expected)
        self.assertEqual(menu['positive_inference_cost_headroom'], max(0.0, expected or 0.0))
        self.assertEqual(summary['joint_gate_pass'],
                         summary['arms'][CANDIDATE]['delivery_passes'] == len(rows)
                         and summary['arms'][CANDIDATE]['hard_overruns'] == 0
                         and summary['net_delta_vs_strongest_control'] > 0)
