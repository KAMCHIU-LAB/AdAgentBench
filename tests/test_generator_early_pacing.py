from math import fsum
import unittest

from examples.generator_early_pacing import EARLY_TICKS, MENU
from examples.generator_recovery_economics import ARMS, FIXED
from examples.generator_recovery_pacing import MARGIN
from test_generator_recovery_capacity import report, trace


class GeneratorEarlyPacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = report(52)

    def test_early_actions_use_no_future_scenario_and_ledger_reproduces_scores(self):
        result = self.result
        rows = result['development']
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({str(row['case']) for row in rows}), len(rows))
        prior = report(50)
        self.assertFalse(set(result['development_seeds']) & set(prior['development_seeds'] + prior['test_seeds']))
        self.assertEqual({row['case']['seed'] for row in rows}, set(result['development_seeds']))
        early_prefixes = {}
        for row in rows + [result['anchor']]:
            case, arms = row['case'], row['arms']
            floor = (98 * max(arms[name]['impressions'] for name in ('A', 'B')) + 99) // 100
            self.assertEqual(row['minimum_impressions'], floor)
            fixed = trace(row, FIXED)
            for name, multiplier in result['menu'].items():
                arm = arms[name]
                ticks = trace(row, name)
                key = (case['seed'], case['budget_fraction'], name)
                first = ticks[:EARLY_TICKS]
                self.assertEqual(early_prefixes.setdefault(key, first), first)
                for step, (tick, control) in enumerate(zip(ticks, fixed, strict=True)):
                    action = tick['health_action']
                    self.assertEqual(action, control['health_action'])
                    self.assertEqual(tick['recovery_event'], control['recovery_event'])
                    pacing = multiplier if step < EARLY_TICKS else control['pacing_multiplier']
                    self.assertEqual(tick['pacing_multiplier'], pacing)
                    health_scale = {'pause': 0.0, 'probe': 3.0, 'resume': 1.0}[action]
                    self.assertEqual(tick['effective_ratio'], tick['observation']['proposed_ratio'] * health_scale * pacing)
                ledger = [tick['settlement'] for tick in ticks]
                wins = sum(item['wins'] for item in ledger)
                conversions = sum(item['conversions'] for item in ledger)
                spend = fsum(item['spend'] for item in ledger)
                self.assertEqual(arm['impressions'], wins)
                self.assertEqual(arm['mature_conversions'], conversions)
                self.assertAlmostEqual(arm['ad_spend'], spend)
                self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
                self.assertLessEqual(spend, arm['budget'] + 1e-9)
                if case['scenario'] == 'landing_outage':
                    start, end = case['window']
                    self.assertAlmostEqual(arm['outage_spend'], fsum(item['spend'] for item in ledger[start:end]))
                    first_win = next((item['step'] for item in ledger[end:] if item['wins']), None)
                    self.assertEqual(arm['recovery_delay_ticks'], None if first_win is None else first_win - end)
                else:
                    self.assertEqual(arm['healthy_pause_ticks'], 0)
                    self.assertTrue(all(tick['health_action'] == 'resume' for tick in ticks))
                    self.assertEqual(arm['outage_spend'], 0)
                    self.assertIsNone(arm['recovery_delay_ticks'])

    def test_frozen_anchor_bounds_and_pooled_gate(self):
        result, prior = self.result, report(51)
        self.assertEqual(result['identity'], prior['identity'])
        self.assertEqual(result['minimum_delivery_percent'], 98)
        self.assertEqual(result['anchor']['case'], prior['case'])
        anchor = result['anchor']
        self.assertEqual(trace(anchor, FIXED), prior['fixed']['trace'])
        self.assertEqual(result['anchor_bounds'][FIXED]['weight_cap_quotes'], prior['weight_cap_quotes'])
        for name, bounds in result['anchor_bounds'].items():
            arm = anchor['arms'][name]
            settled = bounds['settled_trial_prefix']
            prefix = trace(anchor, name)[:settled['prefix_ticks']]
            self.assertEqual(prefix[-1]['health_action'], 'probe')
            self.assertEqual(settled['prefix_impressions'], sum(tick['settlement']['wins'] for tick in prefix))
            self.assertAlmostEqual(settled['remaining_budget'],
                                   arm['budget'] - fsum(tick['settlement']['spend'] for tick in prefix))
            cap = bounds['weight_cap_quotes']
            self.assertLessEqual(arm['impressions'], settled['prefix_impressions'] + cap['maximum_impressions'])
            best = cap['best_feasible']
            self.assertEqual(best is not None, cap['maximum_impressions'] >= settled['required_suffix_impressions'])
            if best is not None:
                ceiling = (MARGIN * settled['prefix_mature_conversions'] - settled['prefix_spend']
                           + best['net_contribution'])
                self.assertAlmostEqual(bounds['weight_cap_case_net_ceiling_at_floor'], ceiling)
                reference = anchor['arms'][result['anchor_reference']]['net_contribution']
                self.assertAlmostEqual(bounds['net_headroom_vs_stage_51_control'], ceiling - reference)

        summary = result['development_summary']
        rows = result['development']
        pooled_net = {name: fsum(row['arms'][name]['net_contribution'] for row in rows) for name in (*ARMS, *MENU)}
        strongest = max(ARMS, key=pooled_net.__getitem__)
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        for name in MENU:
            eligible = sum(row['arms'][name]['hard_overrun'] == 0
                           and row['arms'][name]['impressions'] >= row['minimum_impressions'] for row in rows)
            self.assertEqual(summary['arms'][name]['delivery_passes'], eligible)
            delta = pooled_net[name] - pooled_net[strongest]
            self.assertAlmostEqual(summary['net_delta_vs_strongest_control'][name], delta)
            self.assertEqual(summary['joint_gate_pass'][name], eligible == len(rows) and delta > 0)
        self.assertEqual(result['model_calls'], 0)
        self.assertIsNone(result['model_latency_ns'])
        self.assertIsNone(result['model_cost'])
        self.assertIn('C', result['missing_arms'])
