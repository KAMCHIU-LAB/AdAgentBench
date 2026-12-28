from itertools import combinations
from math import fsum
import unittest

from examples.generator_recovery_economics import ARMS, BASE, FIXED, MARGIN, purchase_bound
from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryEconomicsTest(unittest.TestCase):
    def test_relaxation_matches_exhaustive_subsets(self):
        converting = [1, 4, 9]
        nonconverting = [0.5, 3, 4]
        opportunities = [(price, 1) for price in converting] + [(price, 0) for price in nonconverting]
        for floor in range(len(opportunities) + 2):
            for budget in (0, 1, 3.5, 8, 15, 40):
                with self.subTest(floor=floor, budget=budget):
                    subsets = [
                        (n, fsum(price for price, _ in subset), sum(value for _, value in subset))
                        for n in range(len(opportunities) + 1)
                        for subset in combinations(opportunities, n)
                    ]
                    actual = purchase_bound(converting, nonconverting, floor, budget)
                    self.assertEqual(actual['minimum_spend_at_floor'],
                                     min((spend for n, spend, _ in subsets if n == floor), default=None))
                    self.assertEqual(actual['maximum_impressions'],
                                     max(n for n, spend, _ in subsets if spend <= budget))
                    net = max((MARGIN * conv - spend for n, spend, conv in subsets
                               if n >= floor and spend <= budget), default=None)
                    best = actual['best_feasible']
                    self.assertEqual(None if best is None else best['net_contribution'], net)

    def test_common_prefix_and_reported_bounds(self):
        current, prior = report(49), report(48)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertFalse(set(current['development_seeds']) & set(prior['test_seeds']))
        self.assertEqual(current['model_calls'], 0)
        self.assertIsNone(current['model_cost'])
        self.assertIn('C', current['missing_arms'])
        summary = current['development_summary']
        rows = current['development']
        self.assertEqual(len(rows), summary['cases'])
        strongest = summary['strongest_frozen_control']
        self.assertEqual(strongest, max(ARMS, key=lambda name: fsum(
            row['arms'][name]['net_contribution'] for row in rows)))
        names = ('fixed_3x_quotes', 'unrestricted_quotes')
        gains = {name: [] for name in names}
        events = 0
        for row in rows:
            with self.subTest(case=row['case']):
                arms = row['arms']
                floor = (98 * max(arms[name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                fixed = arms[FIXED]
                ticks = trace(row, FIXED)
                self.assertEqual([tick['observation']['step'] for tick in ticks], list(range(48)))
                self.assertAlmostEqual(fixed['ad_spend'], fsum(tick['settlement']['spend'] for tick in ticks))
                self.assertEqual(fixed['mature_conversions'], sum(tick['settlement']['conversions'] for tick in ticks))
                self.assertEqual(fixed['impressions'], sum(tick['settlement']['wins'] for tick in ticks))
                self.assertLessEqual(fixed['ad_spend'], fixed['budget'])
                self.assertAlmostEqual(fixed['net_contribution'],
                                       MARGIN * fixed['mature_conversions'] - fixed['ad_spend'])
                audit = row['audit']
                if row['case']['scenario'] != 'landing_outage':
                    self.assertIsNone(audit)
                    self.assertEqual(ticks, trace(row, 'B'))
                    for name in names:
                        if fixed['impressions'] >= floor:
                            gains[name].append(fixed['net_contribution'] - arms[strongest]['net_contribution'])
                    continue
                events += 1
                step = audit['prefix_ticks']
                self.assertEqual(ticks[:step], trace(row, BASE)[:step])
                self.assertEqual(ticks[step]['observation'], trace(row, BASE)[step]['observation'])
                self.assertEqual(audit['prefix_impressions'], sum(tick['settlement']['wins'] for tick in ticks[:step]))
                self.assertEqual(audit['prefix_spend'], ticks[step - 1]['settlement']['cumulative_spend'])
                self.assertEqual(audit['required_suffix_impressions'], max(0, floor - audit['prefix_impressions']))
                capped, unrestricted = (audit[name] for name in names)
                self.assertLessEqual(capped['maximum_impressions'], unrestricted['maximum_impressions'])
                for name in names:
                    best = audit[name]['best_feasible']
                    if best is None:
                        self.assertLess(audit[name]['maximum_impressions'], audit['required_suffix_impressions'])
                        continue
                    self.assertGreaterEqual(best['impressions'] + audit['prefix_impressions'], floor)
                    self.assertLessEqual(best['ad_spend'], audit['remaining_budget'] + 1e-9)
                    self.assertLessEqual(audit[name]['minimum_spend_at_floor'], best['ad_spend'] + 1e-9)
                    net = best['net_contribution'] + MARGIN * audit['prefix_mature_conversions'] - audit['prefix_spend']
                    if fixed['impressions'] >= floor:
                        self.assertGreaterEqual(net + 1e-9, fixed['net_contribution'])
                    gains[name].append(net - arms[strongest]['net_contribution'])

        for name, deltas in gains.items():
            bound = summary['bounds'][name]
            self.assertEqual(bound['eligible_cases'], len(deltas))
            self.assertEqual(bound['recovery_events'], events)
            self.assertAlmostEqual(bound['covered_cases_delta'], fsum(deltas))
            if len(deltas) == len(rows):
                self.assertAlmostEqual(bound['pooled_delta'], fsum(deltas))
                self.assertAlmostEqual(bound['optimistic_break_even_per_event'], fsum(deltas) / events)
        anchor = current['anchor']
        old = next(row for row in prior['test'] if row['case'] == anchor['case'])
        self.assertEqual(anchor['fixed_impressions'], old['arms'][FIXED]['impressions'])
        self.assertEqual(anchor['minimum_impressions'], old['minimum_impressions'])
        self.assertIsNone(anchor['audit']['fixed_3x_quotes']['best_feasible'])
        add_on = anchor['audit']['keep_actual_wins']
        self.assertEqual(add_on['shortfall'], anchor['minimum_impressions'] - anchor['fixed_impressions'])
        self.assertEqual(anchor['audit']['lower_bound_purchases_outside_fixed_3x_quotes'], add_on['shortfall'])
        self.assertTrue(add_on['affordable_with_unrestricted_quotes'])
        self.assertLess(add_on['minimum_extra_spend'], add_on['unused_budget'])
