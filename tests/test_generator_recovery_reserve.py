import json
from math import fsum
from pathlib import Path
import unittest


REPORTS = Path(__file__).resolve().parents[1] / 'reports'


def read_report(stage):
    return json.loads((REPORTS / f'iteration-{stage}-generator.json').read_text())


def trace(row, name):
    arm = row['arms'][name]
    return row['arms']['B']['trace'][:arm.get('shared_B_prefix_ticks', 0)] + arm['trace']


class GeneratorRecoveryReserveTest(unittest.TestCase):
    def test_stage_41_anchor_and_frozen_choices(self):
        report, prior = read_report(42), read_report(41)
        anchor = report['anchor']
        archived = next(row for row in prior['test'] if row['case'] == anchor['case'])
        self.assertEqual(report['identity'], prior['identity'])
        self.assertEqual(report['adaptive_threshold'], prior['frozen_threshold'])
        self.assertEqual(anchor['minimum_impressions'], archived['minimum_impressions'])
        self.assertEqual(anchor['relaxed_delivery_ceilings']['adaptive']['after_probe'],
                         archived['delivery_ceiling'])
        for name in ('A', 'B'):
            self.assertEqual(anchor['arms'][name], archived['arms'][name])
        adaptive = anchor['arms']['adaptive'].copy()
        del adaptive['shared_B_prefix_ticks']
        adaptive['trace'] = trace(anchor, 'adaptive')[adaptive['event']['step']:]
        self.assertEqual(adaptive, archived['arms']['adaptive'])
        dev, test = set(report['development_seeds']), set(report['test_seeds'])
        self.assertFalse(dev & test)
        for stage in (40, 41):
            past = read_report(stage)
            self.assertFalse((dev | test) & set(past['development_seeds'] + past['test_seeds']))
        for dimension in ('reserve', 'probe'):
            selected = max(report[dimension + '_scores'],
                           key=lambda row: (row['passes'], row['net_contribution']))
            self.assertEqual(report['frozen_' + dimension], selected['value'])

    def test_causal_actions_and_accounting(self):
        report = read_report(42)
        self.assertEqual(report['model_calls'], 0)
        self.assertIn('C', report['missing_arms'])
        self.assertEqual(report['minimum_delivery_percent'], 98)
        economics = report['synthetic_per_conversion']
        margin = economics['revenue'] - economics['refunds'] - economics['direct_cost']
        for row in [report['anchor'], *report['development'], *report['test']]:
            with self.subTest(case=row['case']):
                base = row['arms']['B']['trace']
                outage = row['case']['scenario'] == 'landing_outage'
                start, end = row['case']['window'] if outage else (0, 0)
                floor = (98 * max(row['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                for name, arm in row['arms'].items():
                    ticks = trace(row, name)
                    ledger = [tick['settlement'] for tick in ticks]
                    self.assertEqual([tick['step'] for tick in ledger], list(range(48)))
                    self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                    self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                    self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                    self.assertAlmostEqual(arm['net_contribution'],
                                           margin * arm['mature_conversions'] - arm['ad_spend'])
                    self.assertAlmostEqual(arm['outage_spend'], fsum(tick['spend'] for tick in ledger[start:end]))
                    self.assertEqual(arm['hard_overrun'], 0)
                    self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
                    if outage:
                        recovered = next((tick['step'] for tick in ledger[end:] if tick['wins']), None)
                        self.assertEqual(arm['recovery_delay_ticks'],
                                         None if recovered is None else recovered - end)
                    if name != 'A':
                        self.check_supervised(row, name, base, ticks, report)
                        if outage:
                            bounds = row['relaxed_delivery_ceilings'][name]
                            self.assertLessEqual(arm['impressions'], bounds['after_probe'])
                            self.assertLessEqual(bounds['after_probe'], bounds['before_probe'])

    def check_supervised(self, row, name, base, ticks, report):
        for tick, control in zip(ticks, base, strict=True):
            obs = tick['observation']
            self.assertEqual(tick['health_action'], control['health_action'])
            self.assertEqual(tick['recovery_event'], control['recovery_event'])
            expected = tick['pacing_multiplier']
            action = tick['health_action']
            if action == 'resume' and obs['time_left'] > 0.5:
                target = report['frozen_reserve'] if name in ('reserve', 'combined') else 1.0
                expected = target if 1 - obs['budget_left'] > target * (1 - obs['time_left']) else 1.0
                self.assertEqual(tick['pacing_multiplier'], expected)
            health_multiplier = {'pause': 0, 'probe': 0.25, 'resume': 1.0}[action]
            if action == 'probe' and name in ('probe', 'combined'):
                health_multiplier = report['frozen_probe']
            if action == 'probe' and name == 'early_full':
                health_multiplier = 1.0
            self.assertEqual(tick['effective_ratio'], obs['proposed_ratio'] * health_multiplier * expected)
            self.assertEqual(tick['settlement']['ratio'], tick['effective_ratio'])
        if row['case']['scenario'] in ('healthy', 'report_delay'):
            self.assertEqual(trace(row, 'probe'), base)
            self.assertEqual(trace(row, 'early_full'), base)
            self.assertEqual(trace(row, 'combined'), trace(row, 'reserve'))
        else:
            event = row['arms']['B']['event']['step']
            self.assertEqual(trace(row, 'probe')[:event - 1], base[:event - 1])
            self.assertEqual(trace(row, 'early_full')[:event - 1], base[:event - 1])
            self.assertEqual(trace(row, 'combined')[:event - 1], trace(row, 'reserve')[:event - 1])
