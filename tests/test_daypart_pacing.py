import unittest
from collections import Counter

from adagentbench.economics import Observation
from examples import daypart_pacing as experiment


class DaypartPacingTest(unittest.TestCase):
    def test_pairing_and_mature_economics_reconcile(self):
        seeds = {}
        for split in ("dev", "eval"):
            report = experiment.evaluate(split)
            rows = report["results"]
            cases = {(row["scenario"], row["seed"], row["budget_cents"]) for row in rows}
            self.assertEqual(len(cases), len(rows))
            self.assertEqual(len(rows), 144)
            seeds[split] = {row["seed"] for row in rows}

            for row in rows:
                budget = row["budget_cents"]
                tape = experiment.market(row["scenario"], row["seed"])
                for name, policy in experiment.policies(budget).items():
                    ledger = []
                    for index, auction in enumerate(tape):
                        visible = [item for expiry, item in ledger if expiry <= index]
                        balance = budget - sum(item.clearing_price_cents for _, item in ledger)
                        bid = policy(Observation(
                            auction.signal, balance, len(tape) - index,
                            len(visible), sum(item.converts for item in visible),
                        ))
                        if 0 < auction.clearing_price_cents <= min(bid, balance):
                            ledger.append((index + auction.report_delay, auction))

                    wins = [item for _, item in ledger]
                    mature = [item for item in wins if item.converts]
                    spend = sum(item.clearing_price_cents for item in wins)
                    revenue = sum(item.revenue_cents for item in mature)
                    refunds = sum(item.refund_cents for item in mature)
                    direct_cost = sum(item.direct_cost_cents for item in mature)
                    self.assertLessEqual(spend, budget)
                    self.assertEqual(row["policies"][name], {
                        "impressions": len(wins),
                        "conversions": len(mature),
                        "spend_cents": spend,
                        "revenue_cents": revenue,
                        "refund_cents": refunds,
                        "direct_cost_cents": direct_cost,
                        "net_contribution_cents": revenue - refunds - direct_cost - spend,
                    })
            intersections = Counter((row["scenario"], row["budget_cents"]) for row in rows)
            self.assertEqual(len(intersections), 12)
            for (scenario, budget), count in intersections.items():
                self.assertEqual(count, 12)
                group = report["by_scenario_and_budget_cents"][scenario][str(budget)]
                self.assertEqual(group["pairs"], count)
            against_uniform = report["overall"]["paired"]["uniform_pacing"]
            self.assertFalse(against_uniform["delivery_floor_pass"])
            self.assertGreater(against_uniform["more_conversions_lower_net_contribution"], 0)
            self.assertFalse(report["admitted"])

        self.assertFalse(seeds["dev"] & seeds["eval"])
