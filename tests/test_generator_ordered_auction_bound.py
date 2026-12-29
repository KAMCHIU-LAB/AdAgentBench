from itertools import product
from math import inf, nextafter
from types import SimpleNamespace
import unittest

from examples.generator_ordered_auction_bound import cutoff, dual_bound, tick_offers, tick_score
from examples.generator_recovery_pacing import MARGIN
from test_generator_recovery_capacity import report


class GeneratorOrderedAuctionBoundTest(unittest.TestCase):
    def test_duplicate_cutoffs_enter_together_and_wins_keep_auction_order(self):
        threshold = cutoff(0.17, 0.3)
        self.assertLess(nextafter(threshold, -inf) * 0.3, 0.17)
        self.assertGreaterEqual(threshold * 0.3, 0.17)
        batch = SimpleNamespace(pvalues=[2.0, 1.0, 1.0, 1.0], clearing_prices=[2.0, 1.0, 3.0, 6.0],
                                conversions=[0, 1, 0, 1])
        offers, groups = tick_offers(batch, 3)
        self.assertEqual(offers, ((2.0, 0), (1.0, 1), (3.0, 0)))
        self.assertEqual(groups, ((0, 1), (2,)))
        # The profitable tied win must follow the first win, even on a clipped quote.
        self.assertEqual(tick_score(offers, groups, 0, 10, 2), (4.0, 4.0, 8.0))
        self.assertEqual(tick_offers(batch, 0), ((), ()))

    def test_dual_covers_exhaustive_settlement_including_later_spend_after_block(self):
        ticks = (
            (((4, 1), (3, 0), (2, 1)), ((0,), (2,), (1,))),
            (((1, 1), (2, 0), (3, 0)), ((2,), (0, 1))),
            (((1, 1),), ((0,),)),
        )
        feasible = []
        clipped_then_bought = False
        budget = 6
        for path in product(*(range(len(groups) + 1) for _, groups in ticks)):
            spend = wins = conversions = 0
            blocked = False
            for (offers, groups), count in zip(ticks, path, strict=True):
                activated = sorted(index for group in groups[:count] for index in group)
                for index in activated:
                    price, conversion = offers[index]
                    if spend + price > budget:
                        blocked = True
                        break
                    clipped_then_bought |= blocked
                    spend += price
                    wins += 1
                    conversions += conversion
            feasible.append((wins, MARGIN * conversions - spend))
        self.assertTrue(clipped_then_bought)
        for floor, budget_price, floor_price in product(range(1, 4), (0, 0.2, 1.5), (0, 1, 2)):
            with self.subTest(floor=floor, budget_price=budget_price, floor_price=floor_price):
                delivery = dual_bound(ticks, budget, floor, delivery=True, budget_price=budget_price, floor_price=0)
                net = dual_bound(ticks, budget, floor, delivery=False,
                                 budget_price=budget_price, floor_price=floor_price)
                self.assertGreaterEqual(delivery, max(wins for wins, _ in feasible))
                self.assertGreaterEqual(net, max(value for wins, value in feasible if wins >= floor))

    def test_report_bounds_preserve_menu_scores_and_tighten_relaxation(self):
        prior, current = report(71), report(72)
        tightened = 0
        for before, after in zip(prior['development'], current['development'], strict=True):
            self.assertEqual(after['case'], before['case'])
            self.assertEqual(after['arms'], before['arms'])
            self.assertEqual(after['minimum_impressions'], before['minimum_impressions'])
            relaxed = before['bounds']['phase_cap']
            ordered = after['ordered_bound']
            ceiling = ordered['maximum_impressions_upper_bound']
            self.assertGreaterEqual(ceiling, before['stage_70_menu_impressions'])
            self.assertLessEqual(ceiling, relaxed['maximum_impressions'])
            tightened += ceiling < relaxed['maximum_impressions']
            if ordered['net_at_floor'] is not None:
                self.assertGreaterEqual(ceiling, after['minimum_impressions'])
                self.assertAlmostEqual(
                    ordered['net_at_floor']['upper_bound'],
                    min(ordered['net_at_floor']['ordered_dual_bound'], relaxed['best_feasible']['net_contribution']),
                    places=6,
                )
        self.assertGreater(tightened, 0)
        self.assertEqual(current['model_calls'], 0)
        self.assertIsNone(current['model_cost'])
        self.assertIsNone(current['model_latency_ns'])
        self.assertIn('C', current['missing_arms'])
