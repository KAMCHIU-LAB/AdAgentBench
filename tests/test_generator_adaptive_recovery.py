import json
from math import fsum
from pathlib import Path
import unittest


REPORTS = Path(__file__).resolve().parents[1] / 'reports'


class GeneratorAdaptiveRecoveryTest(unittest.TestCase):
    def test_paired_recovery_actions_and_ledger(self):
        report = json.loads((REPORTS / 'iteration-41-generator.json').read_text())
        prior = json.loads((REPORTS / 'iteration-40-generator.json').read_text())
        self.assertEqual(report['fixed_multiplier'], prior['fixed_config'][0])
        self.assertEqual([report['fixed_multiplier'], report['event_reserve_threshold']], prior['route_config'])
        stage_40_seeds = set(prior['development_seeds'] + prior['test_seeds'])
        self.assertFalse(stage_40_seeds & set(report['development_seeds'] + report['test_seeds']))
        self.assertFalse(set(report['development_seeds']) & set(report['test_seeds']))
        self.assertEqual(report['model_calls'], 0)
        self.assertIn('C', report['missing_arms'])
        scores = report['development_threshold_scores']
        self.assertEqual(report['frozen_threshold'],
                         max(scores, key=lambda score: (score['delivery_passes'],
                                                       score['net_contribution']))['threshold'])

        for row in report['development'] + report['test']:
            with self.subTest(case=row['case']):
                self.check_case(row, report)

    def check_case(self, row, report):
        arms = row['arms']
        base = arms['B']
        event = base['event']
        floor = (98 * max(arms['A']['impressions'], base['impressions']) + 99) // 100
        self.assertEqual(row['minimum_impressions'], floor)
        prefix = base['trace'][:event['step']] if event else base['trace']
        reference_counts = [tick['observation']['opportunities'] for tick in prefix
                            if tick['health_action'] == 'resume']
        reference = fsum(reference_counts) / len(reference_counts)
        eligible = {}
        for name, result in arms.items():
            trace = result['trace']
            if name not in ('A', 'B'):
                self.assertEqual(result['event'], event)
                self.assertEqual(result['outage_spend'], base['outage_spend'])
                self.assertEqual(result['recovery_delay_ticks'], base['recovery_delay_ticks'])
                self.assertLessEqual(result['impressions'], row['delivery_ceiling'])
                if event:
                    self.assertEqual(trace[0]['observation'], event)
                else:
                    self.assertEqual({**result, 'trace': prefix}, base)
                for tick in trace:
                    obs = tick['observation']
                    expected = report['fixed_multiplier']
                    if name == 'reserve' and event['budget_left'] < event['time_left']:
                        expected = 1.0
                    if name == 'adaptive':
                        load = obs['opportunities'] / reference
                        expected = max(
                            [1.0] + [
                                m for m in report['multipliers'][1:]
                                if load and obs['budget_left'] >=
                                m * report['frozen_threshold'] * load * obs['time_left']
                            ]
                        )
                    self.assertEqual(tick['pacing_multiplier'], expected)
                    self.assertEqual(tick['health_action'], 'resume')
                    self.assertEqual(tick['effective_ratio'], obs['proposed_ratio'] * expected)
                    self.assertEqual(tick['settlement']['ratio'], tick['effective_ratio'])
                trace = prefix + trace
            ledger = [tick['settlement'] for tick in trace]
            self.assertEqual([tick['step'] for tick in ledger], list(range(48)))
            self.assertEqual(result['impressions'], sum(tick['wins'] for tick in ledger))
            self.assertEqual(result['mature_conversions'], sum(tick['conversions'] for tick in ledger))
            self.assertAlmostEqual(result['ad_spend'], fsum(tick['spend'] for tick in ledger))
            self.assertAlmostEqual(result['net_contribution'],
                                   result['mature_conversions'] * 10 - result['ad_spend'])
            self.assertEqual(result['hard_overrun'], 0)
            self.assertLessEqual(result['ad_spend'], result['budget'] + 1e-9)
            if name != 'A' and result['impressions'] >= floor:
                eligible[name] = result['net_contribution']
        self.assertEqual(row['hindsight_best_eligible_arm'], max(eligible, key=eligible.get, default=None))
