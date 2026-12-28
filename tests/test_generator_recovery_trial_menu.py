from math import fsum
import unittest

from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryTrialMenuTest(unittest.TestCase):
    def test_preserved_prefix_and_trial_response(self):
        current, prior = report(47), report(46)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertEqual(current['gate'], prior['gate'])
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
        anchor = current['anchor']
        old = next(row for row in prior['test'] if row['case'] == anchor['case'])
        for name in prior['test_summary']['arms']:
            self.assertEqual(anchor['arms'][name], old['arms'][name])
        for split in ('development', 'test'):
            new_seeds = set(current[f'{split}_seeds'])
            self.assertEqual(new_seeds, {row['case']['seed'] for row in current[split]})
            self.assertFalse(new_seeds & set(prior['development_seeds'] + prior['test_seeds']))
        self.assertFalse(set(current['development_seeds']) & set(current['test_seeds']))

        menu = current['trial_menu']
        economics = current['synthetic_per_conversion']
        margin = economics['revenue'] - economics['refunds'] - economics['direct_cost']
        for row in (anchor, *current['development'], *current['test']):
            with self.subTest(case=row['case']):
                arms = row['arms']
                floor = (98 * max(arms['A']['impressions'], arms['B']['impressions']) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                base = trace(row, 'no_reserve')
                if row['case']['scenario'] != 'landing_outage':
                    self.assertIsNone(row['trial_response'])
                    for name in menu:
                        self.assertEqual(trace(row, name), base)
                    continue
                start, end = row['case']['window']
                step = end + 1
                for name, multiplier in menu.items():
                    arm = arms[name]
                    ticks = trace(row, name)
                    ledger = [tick['settlement'] for tick in ticks]
                    self.assertEqual([item['step'] for item in ledger], list(range(48)))
                    self.assertEqual(ticks[:step], base[:step])
                    trial = ticks[step]
                    self.assertEqual(trial['observation'], base[step]['observation'])
                    self.assertEqual(trial['health_action'], 'probe')
                    self.assertEqual(trial['observation']['landing_health'], 'healthy')
                    self.assertEqual(trial['observation']['previous_health'], 'degraded')
                    self.assertEqual(trial['effective_ratio'], trial['observation']['proposed_ratio'] * multiplier)
                    self.assertEqual(arm['impressions'], sum(item['wins'] for item in ledger))
                    self.assertEqual(arm['mature_conversions'], sum(item['conversions'] for item in ledger))
                    self.assertAlmostEqual(arm['ad_spend'], fsum(item['spend'] for item in ledger))
                    self.assertAlmostEqual(arm['outage_spend'], fsum(item['spend'] for item in ledger[start:end]))
                    self.assertAlmostEqual(arm['net_contribution'],
                                           arm['mature_conversions'] * margin - arm['ad_spend'])
                    self.assertEqual(arm['budget'], arms['A']['budget'])
                    self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
                    self.assertEqual(arm['hard_overrun'], 0)
                    observed_delay = next((item['step'] - end for item in ledger[end:] if item['wins']), None)
                    self.assertEqual(arm['recovery_delay_ticks'], observed_delay)
                    response = row['trial_response'][name]
                    bound = row['bounds'][name]['after_trial']
                    self.assertEqual(bound['prefix_impressions'], sum(item['wins'] for item in ledger[:step + 1]))
                    self.assertEqual(response, {
                        'step': step, 'opportunities': trial['observation']['opportunities'],
                        'price_eligible': ledger[step]['wins'] + ledger[step]['budget_blocked_wins'],
                        'budget_blocked': ledger[step]['budget_blocked_wins'],
                        'impressions': ledger[step]['wins'], 'ad_spend': ledger[step]['spend'],
                        'mature_conversions': ledger[step]['conversions'],
                        'actual_shortfall': max(0, floor - arm['impressions']),
                        'post_trial_ceiling_shortfall': max(0, floor - bound['maximum_impressions']),
                    })

    def test_frozen_selection_joint_gate_and_hindsight_cost(self):
        current = report(47)
        menu, controls = current['trial_menu'], current['controls']

        def delivery_pass(row, name):
            arm = row['arms'][name]
            return arm['hard_overrun'] == 0 and arm['impressions'] >= row['minimum_impressions']

        def score(rows, name):
            return (sum(delivery_pass(row, name) for row in rows),
                    fsum(row['arms'][name]['net_contribution'] for row in rows))

        self.assertFalse(set(current['candidates']) & set(controls))
        selected = max(current['candidates'], key=lambda name: score(current['development'], name))
        self.assertEqual(current['selected_rule'], selected)
        rows = current['test']
        summary = current['test_summary']
        self.assertEqual(len(rows), 30)
        control = max(controls, key=lambda name: score(rows, name)[1])
        self.assertEqual(summary['strongest_frozen_control'], control)
        for name in (*controls, 'trial_2x', 'trial_3x'):
            passes, net = score(rows, name)
            self.assertEqual(summary['arms'][name]['delivery_passes'], passes)
            self.assertAlmostEqual(summary['arms'][name]['net_contribution'], net)
        passes, net = score(rows, selected)
        delta = net - score(rows, control)[1]
        self.assertAlmostEqual(summary['selected_net_delta'], delta)
        self.assertEqual(summary['positive_gate'], passes == len(rows) and delta > 0)

        choices = []
        for row in rows:
            names = menu if row['trial_response'] else ('no_reserve',)
            eligible = [name for name in names if delivery_pass(row, name)]
            choices.append(max(eligible, key=lambda name: row['arms'][name]['net_contribution'], default=None))
        bound = summary['routing_bound']
        covered = sum(name is not None for name in choices)
        self.assertEqual(bound['choices_in_case_order'], choices)
        self.assertEqual(bound['eligible_cases'], covered)
        self.assertEqual(bound['recovery_events'], 24)
        best_rule = max((*controls, *current['candidates']), key=lambda name: score(rows, name)[1])
        self.assertEqual(bound['best_pooled_fixed_rule'], best_rule)
        eligible = [(row, name) for row, name in zip(rows, choices, strict=True) if name is not None]
        covered_delta = (fsum(row['arms'][name]['net_contribution'] for row, name in eligible)
                         - fsum(row['arms'][best_rule]['net_contribution'] for row, _ in eligible))
        self.assertEqual(bound['covered_cases_delta_over_best_fixed_rule'], covered_delta if eligible else None)
        expected = covered_delta if covered == len(rows) else None
        self.assertEqual(bound['net_headroom_over_best_fixed_rule'], expected)
        self.assertEqual(bound['optimistic_break_even_per_recovery'],
                         expected / 24 if expected is not None and expected > 0 else None)
