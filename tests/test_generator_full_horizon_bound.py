from itertools import combinations
from types import SimpleNamespace
import unittest

from examples.generator_full_horizon_bound import ENVELOPES, horizon_bounds
from examples.generator_recovery_pacing import MARGIN
from test_generator_recovery_capacity import report


class GeneratorFullHorizonBoundTest(unittest.TestCase):
    def test_nested_envelopes_against_exhaustive_purchases(self):
        batches = [
            SimpleNamespace(pvalues=[1] * len(items), clearing_prices=[price for price, _ in items],
                            conversions=[conversion for _, conversion in items])
            for items in ([(1, 0), (2, 1), (4, 1)], [(0.5, 0)], [(2, 1)], [(3, 0)])
        ]
        market = SimpleNamespace(batches=batches, cpas=[1] * 4, budgets=[5.5] * 4, opponent=None)
        control = {
            'budget': 5.5, 'event': {'step': 3},
            'trace': [{'health_action': action, 'settlement': {'step': step}}
                      for step, action in enumerate(('resume', 'pause', 'probe', 'resume'))],
        }
        bounds, ticks = horizon_bounds(market, control, 3, 1.0)
        pools = (
            [(1, 0), (2, 1), (3, 0)],
            [(1, 0), (2, 1), (3, 0), (2, 1)],
            [(1, 0), (2, 1), (3, 0), (2, 1), (4, 1)],
            [(1, 0), (2, 1), (3, 0), (2, 1), (4, 1), (0.5, 0)],
        )
        for name, pool in zip(ENVELOPES, pools, strict=True):
            with self.subTest(envelope=name):
                feasible = []
                for count in range(len(pool) + 1):
                    for subset in combinations(pool, count):
                        cost = sum(price for price, _ in subset)
                        if cost <= control['budget']:
                            feasible.append((count, MARGIN * sum(conv for _, conv in subset) - cost))
                result = bounds[name]
                self.assertEqual(result['eligible_opportunities'], len(pool))
                self.assertEqual(result['maximum_impressions'], max(count for count, _ in feasible))
                best = max((net for count, net in feasible if count >= 3), default=None)
                self.assertEqual(result['best_feasible']['net_contribution'] if best is not None
                                 else result['best_feasible'], best)
        self.assertEqual(ticks[1]['eligible_opportunities'], dict(zip(ENVELOPES, (0, 0, 0, 1), strict=True)))
        market.opponent = object()
        with self.assertRaisesRegex(ValueError, 'fixed clearing prices'):
            horizon_bounds(market, control, 3, 1.0)

    def test_report_preserves_comparisons_and_relaxations(self):
        replay, result = report(70), report(71)
        for previous, row in zip(replay['development'], result['development'], strict=True):
            self.assertEqual(previous['case'], row['case'])
            self.assertEqual(previous['minimum_impressions'], row['minimum_impressions'])
            self.assertEqual(previous['menu_impression_ceiling'], row['stage_70_menu_impressions'])
            volumes = [row['stage_70_menu_impressions']]
            for name in ENVELOPES:
                bound = row['bounds'][name]
                volumes.append(bound['maximum_impressions'])
                self.assertEqual(bound['eligible_opportunities'],
                                 sum(tick['eligible_opportunities'][name] for tick in row['eligibility_by_tick']))
                if (best := bound['best_feasible']) is not None:
                    self.assertGreaterEqual(best['impressions'], row['minimum_impressions'])
                    self.assertLessEqual(best['ad_spend'], row['arms']['A']['budget'] + 1e-9)
                    self.assertAlmostEqual(best['net_contribution'],
                                           MARGIN * best['mature_conversions'] - best['ad_spend'])
            self.assertEqual(volumes, sorted(volumes))
