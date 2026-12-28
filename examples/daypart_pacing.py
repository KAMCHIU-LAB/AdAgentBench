"""Compare two pacing curves on an independent synthetic auction panel."""

import argparse
import json
from random import Random

from adagentbench.economics import Auction, BUDGETS, Signal, fixed_bid, replay, value_bid
from examples.volume_guard_bid import fixed_133

SCENARIOS = ("late_value", "early_value", "margin_pressure", "late_competition")
REQUESTS = 72
SEED_START = {"dev": 12_000, "eval": 22_000}
SEED_COUNT = 12
MINIMUM_DELIVERY_PERCENT = 98
METRICS = (
    "impressions", "conversions", "spend_cents", "revenue_cents", "refund_cents",
    "direct_cost_cents", "net_contribution_cents",
)
CANDIDATE = "late_weighted_pacing"
CONTROLS = ("fixed_115", "fixed_133", "uniform_pacing")
ADMISSION_CONTROLS = ("fixed_115", "uniform_pacing")
EARLY_SPEND_PERCENT = {"uniform_pacing": 50, CANDIDATE: 40}


def policies(budget):
    return {
        "fixed_115": fixed_bid,
        "fixed_133": fixed_133,
        **{name: pacer(budget, share) for name, share in EARLY_SPEND_PERCENT.items()},
    }


def market(scenario, seed):
    rng = Random(f"daypart-pacing-v1:{scenario}:{seed}")
    tape = []
    for index in range(REQUESTS):
        late = index >= REQUESTS // 2
        probability = rng.randrange(1_200, 4_500)
        if late != (scenario == "early_value"):
            probability += 1_300
        price = rng.randrange(35, 195)
        if late and scenario == "late_competition":
            price += 45
        revenue = rng.randrange(650, 1_450)
        cost = revenue * rng.randrange(4_000, 7_000) // 10_000
        if scenario == "margin_pressure":
            cost += (revenue - cost) // 2
        converts = rng.randrange(10_000) < probability
        refund = revenue if rng.randrange(15) == 0 else 0
        signal = Signal(
            index,
            probability + rng.randrange(-300, 301),
            revenue - cost - revenue // 15,
        )
        tape.append(Auction(signal, price, converts, revenue, refund, cost, 4))
    return tuple(tape)


def pacer(budget, early_share):
    """Vary only the cumulative spend target between pacing arms."""
    half = REQUESTS // 2

    def bid(observation):
        step = observation.signal.index + 1
        target = budget * (
            min(step, half) * early_share
            + max(0, step - half) * (100 - early_share)
        ) // (100 * half)
        spent = budget - observation.remaining_budget_cents
        # Each percentage point of budget error changes the multiplier by four points.
        multiplier = max(65, min(135, 100 + (target - spent) * 400 // budget))
        anchor = max(fixed_bid(observation), value_bid(observation))
        return min(observation.remaining_budget_cents, anchor * multiplier // 100)

    return bid


def summarize(rows):
    totals = {
        policy: {field: sum(row["policies"][policy][field] for row in rows)
                 for field in METRICS}
        for policy in (*CONTROLS, CANDIDATE)
    }
    paired = {}
    for control in CONTROLS:
        delta = [
            {key: row["policies"][CANDIDATE][key] - row["policies"][control][key]
             for key in METRICS}
            for row in rows
        ]
        paired[control] = {
            "delivery_floor_pass": (
                100 * totals[CANDIDATE]["impressions"]
                >= MINIMUM_DELIVERY_PERCENT * totals[control]["impressions"]
            ),
            "total_delta": {key: sum(row[key] for row in delta) for key in METRICS},
            "lower_net_contribution": sum(row["net_contribution_cents"] < 0 for row in delta),
            "more_conversions_lower_net_contribution": sum(
                row["conversions"] > 0 and row["net_contribution_cents"] < 0
                for row in delta
            ),
        }
    return {"pairs": len(rows), "totals": totals, "paired": paired}


def evaluate(split):
    rows = []
    for scenario in SCENARIOS:
        for seed in range(SEED_START[split], SEED_START[split] + SEED_COUNT):
            tape = market(scenario, seed)
            for budget in BUDGETS:
                scores = {}
                for name, policy in policies(budget).items():
                    score = replay(tape, budget, policy)
                    scores[name] = {field: score[field] for field in METRICS}
                rows.append({
                    "scenario": scenario, "seed": seed, "budget_cents": budget,
                    "policies": scores,
                })
    overall = summarize(rows)
    by_scenario = {
        scenario: summarize([row for row in rows if row["scenario"] == scenario])
        for scenario in SCENARIOS
    }
    by_budget = {
        str(budget): summarize([row for row in rows if row["budget_cents"] == budget])
        for budget in BUDGETS
    }
    by_scenario_and_budget = {
        scenario: {
            str(budget): summarize([
                row for row in rows
                if row["scenario"] == scenario and row["budget_cents"] == budget
            ])
            for budget in BUDGETS
        }
        for scenario in SCENARIOS
    }
    groups = (
        overall, *by_scenario.values(), *by_budget.values(),
        *(group for scenario in by_scenario_and_budget.values() for group in scenario.values()),
    )
    return {
        "split": split,
        "admitted": all(
            overall["paired"][control]["total_delta"]["net_contribution_cents"] > 0
            and all(group["paired"][control]["delivery_floor_pass"] for group in groups)
            for control in ADMISSION_CONTROLS
        ),
        "overall": overall,
        "by_scenario": by_scenario,
        "by_budget_cents": by_budget,
        "by_scenario_and_budget_cents": by_scenario_and_budget,
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=(*SEED_START, "both"), default="both")
    args = parser.parse_args()
    splits = SEED_START if args.split == "both" else (args.split,)
    print(json.dumps({
        "schema": "adagentbench.daypart-pacing.v1",
        "source": "synthetic",
        "requests_per_market": REQUESTS,
        "minimum_delivery_percent": MINIMUM_DELIVERY_PERCENT,
        "admission_controls": ADMISSION_CONTROLS,
        "first_half_target_spend_percent": EARLY_SPEND_PERCENT,
        "splits": {split: evaluate(split) for split in splits},
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
