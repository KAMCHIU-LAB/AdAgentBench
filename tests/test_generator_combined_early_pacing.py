from math import fsum
import unittest

from examples.generator_combined_early_pacing import CANDIDATES, CONTROL, CONTROLS
from examples.generator_early_pacing import EARLY_TICKS
from examples.generator_recovery_pacing import MARGIN
from examples.generator_recovery_reserve import reserve_pacing
from examples.generator_recovery_routing import PROBE, RESERVE
from examples.generator_supervision import ACTIONS, SupervisorObservation
from test_generator_recovery_capacity import report, trace


class GeneratorCombinedEarlyPacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior = report(52)
        cls.current = report(53)

    def test_visible_actions_and_final_ledger(self):
        self.assertEqual(self.current['identity'], self.prior['identity'])
        self.assertEqual(self.current['development_seeds'], self.prior['development_seeds'])
        self.assertEqual(self.current['minimum_delivery_percent'], 98)
        prefixes = {}
        for row, prior in zip(self.current['development'] + [self.current['anchor']],
                              self.prior['development'] + [self.prior['anchor']], strict=True):
            self.assertEqual(row['case'], prior['case'])
            reference = prior['arms']
            floor = (98 * max(reference[name]['impressions'] for name in ('A', 'B')) + 99) // 100
            self.assertEqual(row['minimum_impressions'], floor)
            case = row['case']
            for name, multiplier in CANDIDATES.items():
                arm = row['arms'][name]
                ticks = arm['trace']
                prefix = ticks[:EARLY_TICKS]
                key = (case['seed'], case['budget_fraction'], name)
                self.assertEqual(prefixes.setdefault(key, prefix), prefix)
                for step, (tick, ref) in enumerate(zip(ticks, trace(prior, CONTROL), strict=True)):
                    action = tick['health_action']
                    visible = SupervisorObservation(**tick['observation'])
                    self.assertEqual(action, ref['health_action'])
                    self.assertEqual(tick['recovery_event'], ref['recovery_event'])
                    if action == 'resume' and (arm['event'] is None or step < arm['event']['step']):
                        expected = multiplier if step < EARLY_TICKS else reserve_pacing(visible, target=RESERVE)
                        self.assertEqual(tick['pacing_multiplier'], expected)
                    scale = PROBE if action == 'probe' else ACTIONS[action]
                    self.assertEqual(tick['effective_ratio'], visible.proposed_ratio * scale * tick['pacing_multiplier'])
                ledger = [tick['settlement'] for tick in ticks]
                spend = fsum(entry['spend'] for entry in ledger)
                conversions = sum(entry['conversions'] for entry in ledger)
                self.assertEqual(arm['budget'], reference['A']['budget'])
                self.assertLessEqual(spend, arm['budget'] + 1e-9)
                self.assertAlmostEqual(arm['ad_spend'], spend)
                self.assertEqual(arm['impressions'], sum(entry['wins'] for entry in ledger))
                self.assertEqual(arm['mature_conversions'], conversions)
                self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
                if case['scenario'] == 'landing_outage':
                    start, end = case['window']
                    self.assertAlmostEqual(arm['outage_spend'], fsum(entry['spend'] for entry in ledger[start:end]))
                    first = next((entry['step'] for entry in ledger[end:] if entry['wins']), None)
                    self.assertEqual(arm['recovery_delay_ticks'], None if first is None else first - end)
                else:
                    self.assertTrue(all(tick['health_action'] == 'resume' for tick in ticks))
                    self.assertEqual(arm['outage_spend'], 0)
                    self.assertIsNone(arm['recovery_delay_ticks'])

    def test_joint_gate_and_hindsight_coverage(self):
        rows = self.current['development']
        self.assertEqual(len(rows), 20)
        arms = [{**prior['arms'], **row['arms']}
                for row, prior in zip(rows, self.prior['development'], strict=True)]
        net = {name: fsum(group[name]['net_contribution'] for group in arms) for name in (*CONTROLS, *CANDIDATES)}
        strongest = max(CONTROLS, key=net.__getitem__)
        summary = self.current['development_summary']
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        eligible = {name: [outcomes[name]['impressions'] >= row['minimum_impressions']
                           and outcomes[name]['hard_overrun'] == 0
                           for row, outcomes in zip(rows, arms, strict=True)] for name in (CONTROL, *CANDIDATES)}
        for name in CANDIDATES:
            delta = net[name] - net[strongest]
            self.assertAlmostEqual(summary['net_delta_vs_strongest_control'][name], delta)
            self.assertEqual(summary['arms'][name]['delivery_passes'], sum(eligible[name]))
            self.assertEqual(summary['joint_gate_pass'][name], all(eligible[name]) and delta > 0)
        covered = [i for i in range(len(rows)) if any(passes[i] for passes in eligible.values())]
        hindsight = summary['combined_menu_hindsight']
        self.assertEqual(hindsight['delivery_cases'], len(covered))
        if len(covered) == len(rows):
            best_net = fsum(max(arms[i][name]['net_contribution'] for name in eligible if eligible[name][i])
                            for i in covered)
            self.assertAlmostEqual(hindsight['pooled_delta_at_floor'], best_net - net[strongest])
        else:
            self.assertIsNone(hindsight['pooled_delta_at_floor'])
        self.assertEqual(self.current['model_calls'], 0)
        self.assertIsNone(self.current['model_latency_ns'])
        self.assertIsNone(self.current['model_cost'])
        self.assertIn('C', self.current['missing_arms'])
