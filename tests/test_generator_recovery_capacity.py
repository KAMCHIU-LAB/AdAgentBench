import json
from math import fsum
from pathlib import Path
import unittest


def report(stage):
    path = Path(__file__).resolve().parents[1] / 'reports' / f'iteration-{stage}-generator.json'
    return json.loads(path.read_text())


def trace(row, name):
    arm = row['arms'][name]
    return row['arms']['B']['trace'][:arm.get('shared_B_prefix_ticks', 0)] + arm['trace']


class GeneratorRecoveryCapacityTest(unittest.TestCase):
    def test_stage_42_misses_replayed_and_seeds_separated(self):
        current, prior = report(43), report(42)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertEqual(current['minimum_delivery_percent'], 98)
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
        self.assertEqual(len(current['diagnostics']), 2)
        for row in current['diagnostics']:
            original = next(item for item in prior['test'] if item['case'] == row['case'])
            self.assertEqual(row['minimum_impressions'], original['minimum_impressions'])
            for name, arm in original['arms'].items():
                self.assertEqual(row['arms'][name], arm)
            for name, bounds in original['relaxed_delivery_ceilings'].items():
                self.assertEqual(row['relaxed_delivery_ceilings'][name], bounds)
            audit = row['recovery_attribution']['early_full']
            self.assertGreater(audit['delivery_shortfall'], 0)
            self.assertEqual(audit['later_ticks_at_stage_42_cap'], audit['later_ticks'])
            self.assertEqual(audit['post_signal_budget_blocked_wins'], 0)
        seeds = set(current['test_seeds'])
        for stage in (40, 41, 42):
            previous = report(stage)
            self.assertFalse(seeds & set(previous['development_seeds'] + previous['test_seeds']))

    def test_common_prefix_actions_and_gate(self):
        current = report(43)
        rules = current['fixed_rule_identity']
        economics = current['synthetic_per_conversion']
        margin = economics['revenue'] - economics['refunds'] - economics['direct_cost']
        passes = dict.fromkeys(rules, 0)
        for row in [*current['diagnostics'], *current['test']]:
            arms = row['arms']
            floor = (98 * max(arms['A']['impressions'], arms['B']['impressions']) + 99) // 100
            self.assertEqual(row['minimum_impressions'], floor)
            for name, rule in rules.items():
                with self.subTest(case=row['case'], arm=name):
                    arm = arms[name]
                    ticks = trace(row, name)
                    ledger = [tick['settlement'] for tick in ticks]
                    self.assertEqual(len(ticks), 48)
                    self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                    self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                    self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                    self.assertAlmostEqual(arm['net_contribution'],
                                           margin * arm['mature_conversions'] - arm['ad_spend'])
                    self.assertEqual(arm['hard_overrun'], 0)
                    self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
                    if row['case']['scenario'] != 'landing_outage':
                        self.assertEqual(ticks, trace(row, 'B'))
                        self.assertEqual(arm['outage_spend'], 0)
                        self.assertEqual(arm['healthy_pause_ticks'], 0)
                    else:
                        start, end = row['case']['window']
                        trial = end + 1
                        ref = 'B' if name == 'standard_at_cap' else 'early_full'
                        self.assertEqual(arm['healthy_pause_ticks'], arms['B']['healthy_pause_ticks'])
                        self.assertEqual(ticks[end]['health_action'], 'pause')
                        self.assertEqual(ticks[:trial + 1], trace(row, ref)[:trial + 1])
                        self.assertEqual(ticks[trial]['effective_ratio'],
                                         ticks[trial]['observation']['proposed_ratio'] *
                                         rule['trial_multiplier'])
                        self.assertTrue(ticks[trial + 1]['recovery_event'])
                        self.assertAlmostEqual(arm['outage_spend'],
                                               fsum(tick['spend'] for tick in ledger[start:end]))
                        recovered = next((tick['step'] for tick in ledger[end:] if tick['wins']), None)
                        self.assertEqual(arm['recovery_delay_ticks'],
                                         None if recovered is None else recovered - end)
                        for tick in ticks[trial + 1:]:
                            self.assertEqual(tick['pacing_multiplier'], rule['post_trial_multiplier'])
                            self.assertEqual(tick['settlement']['ratio'],
                                             tick['observation']['proposed_ratio'] *
                                             rule['post_trial_multiplier'])
                    if 'recovery_attribution' not in row:
                        passes[name] += arm['impressions'] >= floor
        summary = current['test_summary']
        strongest_net = max(summary['arms'][name]['net_contribution']
                            for name in current['frozen_stage_42_arms'])
        self.assertEqual(strongest_net, summary['arms'][summary['strongest_frozen_control']]['net_contribution'])
        for name in rules:
            self.assertEqual(summary['arms'][name]['delivery_passes'], passes[name])
            self.assertEqual(summary['positive_gate'][name], passes[name] == len(current['test']) and
                             summary['arms'][name]['net_contribution'] > strongest_net)

        routing = summary['routing_bound']
        best_eligible = []
        for row in current['test']:
            arms = row['arms']
            event = arms['early_full']['event']
            options = routing['options'] if event else ('early_full',)
            eligible = [arms[name]['net_contribution'] for name in options
                        if arms[name]['hard_overrun'] == 0 and
                        arms[name]['impressions'] >= row['minimum_impressions']]
            if eligible:
                best_eligible.append(max(eligible))
        self.assertEqual(routing['eligible_cases'], len(best_eligible))
        self.assertEqual(len(best_eligible), len(current['test']))
        headroom = fsum(best_eligible) - strongest_net
        self.assertAlmostEqual(routing['net_headroom_over_strongest_control'], headroom)
        self.assertLess(headroom, 0)
        self.assertIsNone(routing['optimistic_break_even_per_event'])
