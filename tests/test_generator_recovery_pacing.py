import json
from math import fsum
from pathlib import Path
import unittest

from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate, pick
from examples.generator_supervision import ACTIONS


REPORTS = Path(__file__).resolve().parents[1] / 'reports'


class GeneratorRecoveryPacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((REPORTS / 'iteration-40-generator.json').read_text())

    def test_recovery_experiment_ledger_and_policy_evidence(self):
        report = self.report
        self.assertEqual(report['model_calls'], 0)
        self.assertIn('C', report['missing_arms'])
        self.assertFalse(set(report['development_seeds']) & set(report['test_seeds']))
        for split in ('development', 'test'):
            self.assertEqual({row['case']['seed'] for row in report[split]}, set(report[split + '_seeds']))
        cases = [report['anchor'], *report['development'], *report['test']]
        for row in cases:
            with self.subTest(case=row['case']):
                base = row['B']
                event = base['event']
                self.assertEqual(row['minimum_impressions'], delivery_floor(row['A'], base))
                self.assertEqual(row['fixed_choice'], pick(row, *report['fixed_config']))
                self.assertEqual(row['route_choice'], pick(row, *report['route_config']))
                if row['case']['scenario'] != 'landing_outage':
                    self.assertIsNone(event)
                    self.assertFalse(row['options'])
                    self.assertEqual(row['A'], base)
                else:
                    self.assertEqual(event['step'], row['case']['window'][1] + 2)
                    self.assertEqual(base['trace'][event['step'] - 1]['health_action'], 'probe')
                    self.assertEqual(event['landing_health'], 'healthy')
                    self.assertTrue(base['trace'][event['step']]['recovery_event'])
                candidates = [(base, base['trace'], 1.0)]
                for multiplier, candidate in row['options'].items():
                    self.assertEqual(candidate['event'], event)
                    self.assertEqual(candidate['outage_spend'], base['outage_spend'])
                    self.assertEqual(candidate['trace'][0]['observation'], event)
                    candidates.append((candidate, base['trace'][:event['step']] + candidate['trace'],
                                       float(multiplier)))
                eligible = {}
                for outcome, trace, multiplier in candidates:
                    self.assertLessEqual(outcome['impressions'], row['delivery_ceiling'])
                    self.assertEqual(outcome['hard_overrun'], 0)
                    self.assertEqual([tick['observation']['step'] for tick in trace], list(range(48)))
                    ledger = [tick['settlement'] for tick in trace]
                    self.assertEqual(outcome['impressions'], sum(tick['wins'] for tick in ledger))
                    self.assertEqual(outcome['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                    self.assertAlmostEqual(outcome['ad_spend'], fsum(tick['spend'] for tick in ledger))
                    self.assertAlmostEqual(outcome['net_contribution'],
                                           outcome['mature_conversions'] * MARGIN - outcome['ad_spend'])
                    self.assertLessEqual(outcome['ad_spend'], outcome['budget'] + 1e-9)
                    for tick in trace:
                        obs = tick['observation']
                        pacing = multiplier if event and obs['step'] >= event['step'] else 1.0
                        self.assertEqual(tick['pacing_multiplier'], pacing)
                        self.assertEqual(tick['effective_ratio'],
                                         obs['proposed_ratio'] * ACTIONS[tick['health_action']] * pacing)
                        self.assertEqual(tick['settlement']['ratio'], tick['effective_ratio'])
                    if fits_gate(outcome, row['minimum_impressions']):
                        eligible[multiplier] = outcome['net_contribution']
                self.assertEqual(row['oracle_choice'], max(eligible, key=eligible.get, default=None))

    def test_frozen_anchor_reuses_stage_39_controls(self):
        report = self.report
        previous = json.loads((REPORTS / 'generator-live-agent.json').read_text())
        for arm in ('A', 'B'):
            historical = previous['scenarios']['landing_outage'][arm]
            current = report['anchor'][arm]
            self.assertEqual([tick['settlement'] for tick in current['trace']],
                             [tick['settlement'] for tick in historical['trace']])
            self.assertEqual(current['net_contribution'], historical['net_contribution_before_model_cost'])


if __name__ == '__main__':
    unittest.main()
