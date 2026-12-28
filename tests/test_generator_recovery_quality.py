from math import fsum
import unittest

from examples.generator_recovery_pacing import MARGIN
from examples.generator_recovery_quality import ARMS, BASE, FIXED, FROZEN, GRID
from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryQualityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = report(50)
        cls.prior = report(49)

    def test_menu_frozen_by_development_only(self):
        current = self.current
        self.assertEqual(current['identity'], self.prior['identity'])
        self.assertEqual(current['development_seeds'], self.prior['development_seeds'])
        self.assertFalse(set(current['test_seeds']) & set(current['development_seeds']))
        self.assertEqual(len(current['test']), 10 * len(current['test_seeds']))
        self.assertEqual(current['model_calls'], 0)
        self.assertIsNone(current['model_latency_ns'])
        self.assertIsNone(current['model_cost'])
        self.assertIn('C', current['missing_arms'])
        menu = current['menu']
        self.assertEqual(list(map(tuple, menu.values())), list(GRID))
        for row, old in zip(current['development'], self.prior['development'], strict=True):
            self.assertEqual(row['case'], old['case'])
            for name in ARMS:
                self.assertEqual(row['arms'][name], old['arms'][name])

        def score(name):
            rows = current['development']
            return (
                sum(self.passes(row, name) for row in rows),
                fsum(row['arms'][name]['net_contribution'] for row in rows),
            )

        self.assertEqual(current['selected'], max(menu, key=score))

    @staticmethod
    def passes(row, name):
        arm = row['arms'][name]
        return arm['hard_overrun'] == 0 and arm['impressions'] >= row['minimum_impressions']

    def check_trace(self, row, name, config):
        arm = row['arms'][name]
        ticks = trace(row, name)
        fixed = row['arms'][FIXED]
        self.assertEqual(arm['event'], fixed['event'])
        self.assertEqual(len(ticks), 48)
        event = arm['event']
        if event is None:
            self.assertNotEqual(row['case']['scenario'], 'landing_outage')
            self.assertEqual(ticks, trace(row, 'B'))
            self.assertEqual(arm['healthy_pause_ticks'], 0)
        else:
            start = event['step']
            fixed_trace = trace(row, FIXED)
            self.assertEqual(ticks[:start], fixed_trace[:start])
            self.assertEqual(ticks[start]['observation'], fixed_trace[start]['observation'])
            threshold, weak = config
            for tick in ticks[start:]:
                self.assertEqual(tick['health_action'], 'resume')
                obs = tick['observation']
                expected = weak if obs['mean_pvalue'] < threshold * event['mean_pvalue'] else 3.0
                self.assertEqual(tick['pacing_multiplier'], expected)
                self.assertEqual(tick['effective_ratio'], obs['proposed_ratio'] * expected)
            left, right = row['case']['window']
            self.assertAlmostEqual(arm['outage_spend'], fsum(t['settlement']['spend'] for t in ticks[left:right]))
            first = next((i for i in range(right, len(ticks)) if ticks[i]['settlement']['wins']), None)
            self.assertEqual(arm['recovery_delay_ticks'], None if first is None else first - right)
        self.assertEqual(arm['impressions'], sum(t['settlement']['wins'] for t in ticks))
        self.assertEqual(arm['mature_conversions'], sum(t['settlement']['conversions'] for t in ticks))
        self.assertAlmostEqual(arm['ad_spend'], fsum(t['settlement']['spend'] for t in ticks))
        self.assertAlmostEqual(arm['net_contribution'], MARGIN * arm['mature_conversions'] - arm['ad_spend'])
        self.assertLessEqual(arm['ad_spend'], arm['budget'])

    def test_trace_and_joint_holdout_gate(self):
        current = self.current
        rows = current['test']
        self.assertEqual({row['case']['seed'] for row in rows}, set(current['test_seeds']))
        menu = current['menu']
        for row in current['development']:
            for name, config in menu.items():
                self.check_trace(row, name, config)
        for row in rows:
            with self.subTest(case=row['case']):
                arms = row['arms']
                floor = (98 * max(arms[name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                self.check_trace(row, FROZEN, menu[current['selected']])

        summary = current['test_summary']
        net = {name: fsum(row['arms'][name]['net_contribution'] for row in rows) for name in (*ARMS, FROZEN)}
        strongest = max(ARMS, key=net.__getitem__)
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        self.assertAlmostEqual(summary['net_delta'], net[FROZEN] - net[strongest])
        self.assertEqual(summary['joint_gate_pass'],
                         all(self.passes(row, FROZEN) for row in rows) and net[FROZEN] > net[strongest])
        feasible_nets = [
            max(row['arms'][name]['net_contribution'] for name in (BASE, FIXED, FROZEN) if self.passes(row, name))
            for row in rows if any(self.passes(row, name) for name in (BASE, FIXED, FROZEN))
        ]
        bound = summary['hindsight_menu']
        self.assertEqual(bound['eligible_cases'], len(feasible_nets))
        events = sum(row['arms'][FIXED]['event'] is not None for row in rows)
        self.assertEqual(bound['recovery_events'], events)
        delta = fsum(feasible_nets) - net[strongest] if len(feasible_nets) == len(rows) else None
        self.assertEqual(bound['net_headroom_over_strongest_control'], delta)
        self.assertEqual(bound['optimistic_break_even_per_event'],
                         delta / events if delta is not None and delta > 0 else None)
