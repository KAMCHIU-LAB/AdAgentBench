from math import fsum
import unittest

from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryTrialTest(unittest.TestCase):
    def test_trial_ablation_has_paired_observations_and_reconciled_scores(self):
        current = report(46)
        prior = report(45)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
        self.assertFalse(set(current['development_seeds']) & set(current['test_seeds']))
        self.assertFalse(set(current['test_seeds']) & set(prior['test_seeds']))
        old_anchor = next(row for row in prior['test'] if row['case'] == current['anchor']['case'])
        self.assertEqual(current['anchor']['bounds']['combined']['after_trial'],
                         old_anchor['bounds']['combined_after_trial'])
        scores = current['development_trial_scores']
        trial = current['frozen_trial_multiplier']
        best = max(scores, key=lambda score: (score['delivery_passes'], score['net_contribution']))
        self.assertEqual(trial, best['trial'])

        for row in [current['anchor'], *current['development'], *current['test']]:
            with self.subTest(case=row['case']):
                self.check_case(row, trial, current['standard_trial_multiplier'])

    def check_case(self, row, trial, standard_trial):
        arms = row['arms']
        case = row['case']
        outage = case['window'] if case['scenario'] == 'landing_outage' else None
        floor = (98 * max(arms['A']['impressions'], arms['B']['impressions']) + 99) // 100
        self.assertEqual(row['minimum_impressions'], floor)
        for name, arm in arms.items():
            ticks = trace(row, name)
            ledger = [tick['settlement'] for tick in ticks]
            self.assertEqual([item['step'] for item in ledger], list(range(48)))
            self.assertEqual(arm['budget'], arms['A']['budget'])
            self.assertEqual(arm['hard_overrun'], 0)
            self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
            self.assertEqual(arm['impressions'], sum(item['wins'] for item in ledger))
            self.assertEqual(arm['mature_conversions'], sum(item['conversions'] for item in ledger))
            self.assertAlmostEqual(arm['ad_spend'], fsum(item['spend'] for item in ledger))
            self.assertAlmostEqual(arm['net_contribution'], arm['mature_conversions'] * 10 - arm['ad_spend'])
            self.assertAlmostEqual(arm['outage_spend'], fsum(
                item['spend'] for item in ledger if outage and outage[0] <= item['step'] < outage[1]))
            delay = next((item['step'] - outage[1] for item in ledger
                          if outage and item['step'] >= outage[1] and item['wins']), None)
            self.assertEqual(arm['recovery_delay_ticks'], delay)
            if not outage:
                self.assertTrue(all(tick['health_action'] == 'resume' for tick in ticks))
            if row['bounds'].get(name):
                bound = row['bounds'][name]
                step = outage[1] + 1
                self.assertEqual(ticks[step]['health_action'], 'probe')
                self.assertEqual(ticks[step]['observation']['landing_health'], 'healthy')
                self.assertEqual(ticks[step]['observation']['previous_health'], 'degraded')
                multiplier = trial if name in ('larger_trial', 'both') else standard_trial
                self.assertEqual(ticks[step]['effective_ratio'],
                                 ticks[step]['observation']['proposed_ratio'] * multiplier)
                self.assertEqual(bound['trial_impressions'], ledger[step]['wins'])
                self.assertEqual(bound['trial_spend'], ledger[step]['spend'])
                for side, stop in (('before_trial', step), ('after_trial', step + 1)):
                    self.assertEqual(bound[side]['step'], stop)
                    self.assertEqual(bound[side]['prefix_impressions'], sum(item['wins'] for item in ledger[:stop]))
                    self.assertAlmostEqual(bound[side]['remaining_budget'],
                                           arm['budget'] - fsum(item['spend'] for item in ledger[:stop]))
                    self.assertGreaterEqual(bound[side]['maximum_impressions'], arm['impressions'])
        for left, right in (('expanded', 'larger_trial'), ('no_reserve', 'both')):
            a, b = trace(row, left), trace(row, right)
            if outage:
                step = outage[1] + 1
                self.assertEqual(a[:step], b[:step])
                self.assertEqual(a[step]['observation'], b[step]['observation'])
                self.assertEqual(row['bounds'][left]['before_trial'], row['bounds'][right]['before_trial'])
            else:
                self.assertEqual(a, b)

    def test_reserved_panel_gate_and_trial_routing_cost(self):
        current = report(46)
        rows = current['test']
        summary = current['test_summary']
        self.assertEqual(len(rows), 30)
        totals = {name: fsum(row['arms'][name]['net_contribution'] for row in rows)
                  for name in (*current['controls'], *current['candidates'])}
        strongest = max(current['controls'], key=totals.get)
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        for name in current['candidates']:
            passes = sum(row['arms'][name]['impressions'] >= row['minimum_impressions'] for row in rows)
            self.assertEqual(summary['arms'][name]['delivery_passes'], passes)
            delta = totals[name] - totals[strongest]
            self.assertAlmostEqual(summary['candidate_net_delta'][name], delta)
            self.assertEqual(summary['positive_gate'][name], passes == len(rows) and delta > 0)

        eligible = []
        for row in rows:
            values = [row['arms'][name]['net_contribution'] for name in ('expanded', 'larger_trial')
                      if row['arms'][name]['impressions'] >= row['minimum_impressions']]
            if values:
                eligible.append(max(values))
        bound = summary['trial_routing_bound']
        self.assertEqual(bound['eligible_cases'], len(eligible))
        self.assertEqual(bound['recovery_events'], 24)
        headroom = fsum(eligible) - max(totals.values()) if len(eligible) == len(rows) else None
        self.assertEqual(bound['net_headroom_over_best_rule'], headroom)
        self.assertEqual(bound['optimistic_break_even_per_recovery'],
                         headroom / 24 if headroom and headroom > 0 else None)
