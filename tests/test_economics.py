import unittest
from dataclasses import replace

from adagentbench.economics import Auction, Signal, evaluate, fixed_bid, market, replay


def auction(index, *, price=100, revenue=250, refund=0, cost=50, delay=2):
    return Auction(Signal(index, 2_000, 100), price, True, revenue, refund, cost, delay)


class EconomicsTest(unittest.TestCase):
    def test_clear_at_exact_bid_and_use_hard_budget(self):
        tape = tuple(auction(i) for i in range(4))
        result = replay(
            tape, 100, lambda obs: [0, 99, 100, 101][obs.signal.index], trace=True
        )
        self.assertEqual([row["impression"] for row in result["trace"]], [0, 0, 1, 0])
        self.assertEqual(result["bids"], 3)
        self.assertEqual(result["bid_changes"], 3)
        self.assertEqual(result["impressions"], 1)
        self.assertEqual(result["budget_blocks"], 1)
        self.assertEqual(result["spend_cents"], 100)
        self.assertEqual(result["conversions"], 1)
        self.assertEqual(result["net_contribution_cents"], 100)

    def test_report_hides_outcome_until_settled(self):
        tape = tuple(auction(i) for i in range(3))
        no_conversion = (replace(tape[0], converts=False), *tape[1:])
        won = replay(tape, 1_000, fixed_bid, trace=True)
        missed = replay(no_conversion, 1_000, fixed_bid, trace=True)
        a = [row["observation"] for row in won["trace"]]
        b = [row["observation"] for row in missed["trace"]]
        self.assertEqual(a[:2], b[:2])
        self.assertEqual(a[2]["reported_conversions"], 1)
        self.assertEqual(b[2]["reported_conversions"], 0)
        self.assertEqual(won["conversions"], 3)
        self.assertEqual(a[2]["reported_impressions"], 1)
        self.assertNotIn("clearing_price_cents", a[0])

    def test_more_conversions_can_make_less_money(self):
        tape = (auction(0), auction(1, price=160, revenue=300, refund=300, cost=80))
        fixed = replay(tape, 1_000, fixed_bid)
        high = replay(tape, 1_000, lambda _: 200)
        self.assertEqual((fixed["impressions"], high["impressions"]), (1, 2))
        self.assertEqual((fixed["conversions"], high["conversions"]), (1, 2))
        self.assertEqual(
            (fixed["net_contribution_cents"], high["net_contribution_cents"]),
            (100, -140),
        )
        self.assertEqual(high["net_revenue_cents"], 250)
        self.assertEqual(high["contribution_before_ads_cents"], 120)

    def test_zero_bid_and_invalid_policy_values(self):
        tape = (auction(0),)
        silent = replay(tape, 100, lambda _: 0)
        self.assertEqual(silent["impressions"], 0)
        self.assertEqual(silent["delivery_rate"], 0)
        for field in ("win_rate", "roas", "cpa_cents", "contribution_roi"):
            self.assertIsNone(silent[field])
        for bid in (True, 10.0, -1, 1001, None):
            with (
                self.subTest(bid=bid),
                self.assertRaisesRegex(ValueError, "integer cents"),
            ):
                replay(tape, 100, lambda _, value=bid: value)

    def test_paired_market_distinct_splits_and_candidate_report(self):
        self.assertEqual(market("healthy", 3), market("healthy", 3))
        dev = evaluate("dev", 3)
        eval_ = evaluate("eval", 3, fixed_bid)
        self.assertFalse(
            {r["seed"] for r in dev["results"]} & {r["seed"] for r in eval_["results"]}
        )
        self.assertEqual(len({r["budget_cents"] for r in eval_["results"]}), 3)
        paired = eval_["summary"]["paired"]["candidate"]
        self.assertEqual(paired["pairs"], 12)
        self.assertEqual(paired["equal_net_contribution"], 12)
        self.assertTrue(
            all(value == 0 for value in paired["total_delta_vs_fixed_115"].values())
        )


if __name__ == "__main__":
    unittest.main()
