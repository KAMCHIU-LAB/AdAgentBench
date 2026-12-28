"""Paired auction replay with integer bids and mature contribution accounting."""

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from importlib import import_module
from random import Random

SCENARIOS = ("healthy", "late_reporting", "landing_outage", "margin_pressure")
BUDGETS = (3_600, 5_400, 7_200)
SPLIT_START = {"dev": 0, "eval": 10_000}
REQUESTS = 72
MAX_BID = 1_000
SCORE_FIELDS = ("impressions", "conversions", "spend_cents", "net_contribution_cents")


@dataclass(frozen=True)
class Signal:
    index: int
    conversion_probability_bps: int
    expected_margin_per_conversion_cents: int


@dataclass(frozen=True)
class Observation:
    signal: Signal
    remaining_budget_cents: int
    requests_left: int
    reported_impressions: int
    reported_conversions: int


@dataclass(frozen=True)
class Auction:
    signal: Signal
    clearing_price_cents: int
    converts: bool
    revenue_cents: int
    refund_cents: int
    direct_cost_cents: int
    report_delay: int


def market(scenario, seed):
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario}")
    rng = Random(seed)
    tape = []
    for index in range(REQUESTS):
        probability = rng.randrange(900, 5_800)
        revenue = rng.randrange(580, 1_450)
        margin_rate = rng.randrange(2_500, 7_000)
        price = rng.randrange(24, 208)
        margin = revenue * margin_rate // 10_000
        if scenario == "margin_pressure" and index % 3 != 0:
            margin = margin * 35 // 100
            price += 25
        outage = scenario == "landing_outage" and 24 <= index < 40
        converts = rng.randrange(10_000) < probability and not outage
        refund = revenue if rng.randrange(20) == 0 else 0
        fuzz = rng.randrange(-280, 281)
        expected_probability = max(0, probability + fuzz)
        expected_refund = revenue // 20
        signal = Signal(index, expected_probability, margin - expected_refund)
        delay = 14 if scenario == "late_reporting" else 4
        tape.append(
            Auction(signal, price, converts, revenue, refund, revenue - margin, delay)
        )
    return tuple(tape)


def ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def business_metrics(
    spend_cents, revenue_cents, refund_cents, direct_cost_cents, conversions
):
    net_revenue = revenue_cents - refund_cents
    margin = net_revenue - direct_cost_cents
    contribution = margin - spend_cents
    return {
        "net_revenue_cents": net_revenue,
        "contribution_before_ads_cents": margin,
        "net_contribution_cents": contribution,
        "roas": ratio(net_revenue, spend_cents),
        "contribution_roi": ratio(contribution, spend_cents),
        "cpa_cents": ratio(spend_cents, conversions),
    }


def replay(tape, budget_cents, policy, *, trace=False):
    """Run a trusted Python policy. Zero skips the request; invalid bids fail the run."""
    if type(budget_cents) is not int or budget_cents <= 0:
        raise ValueError("budget must be positive integer cents")
    remaining = budget_cents
    future = Counter()
    reported_impressions = reported_conversions = 0
    totals = dict.fromkeys(
        (
            "bids",
            "bid_changes",
            "impressions",
            "budget_blocks",
            "conversions",
            "spend_cents",
            "revenue_cents",
            "refund_cents",
            "direct_cost_cents",
        ),
        0,
    )
    rows = []
    previous_bid = None
    for index, auction in enumerate(tape):
        reported_impressions += future[index, "impressions"]
        reported_conversions += future[index, "conversions"]
        observation = Observation(
            auction.signal,
            remaining,
            len(tape) - index,
            reported_impressions,
            reported_conversions,
        )
        bid = policy(observation)
        if type(bid) is not int or not 0 <= bid <= MAX_BID:
            raise ValueError(
                f"request {index}: bid must be integer cents in [0, {MAX_BID}]"
            )
        totals["bids"] += bid > 0
        totals["bid_changes"] += previous_bid is not None and bid != previous_bid
        previous_bid = bid
        price = auction.clearing_price_cents
        eligible = bid > 0 and bid >= price
        win = eligible and remaining >= price
        spend = price if win else 0
        conversion = int(win and auction.converts)
        revenue = auction.revenue_cents if conversion else 0
        refund = auction.refund_cents if conversion else 0
        direct_cost = auction.direct_cost_cents if conversion else 0
        remaining -= spend
        reached_at = index + auction.report_delay
        future[reached_at, "impressions"] += int(win)
        future[reached_at, "conversions"] += conversion
        totals["impressions"] += int(win)
        totals["budget_blocks"] += eligible and not win
        totals["conversions"] += conversion
        totals["spend_cents"] += spend
        totals["revenue_cents"] += revenue
        totals["refund_cents"] += refund
        totals["direct_cost_cents"] += direct_cost
        if trace:
            rows.append(
                {
                    "observation": asdict(observation),
                    "bid_cents": bid,
                    "clearing_price_cents": price,
                    "impression": int(win),
                    "reported_at": reached_at,
                    "conversions": conversion,
                    "spend_cents": spend,
                    "revenue_cents": revenue,
                    "refund_cents": refund,
                    "direct_cost_cents": direct_cost,
                }
            )
    return {
        "requests": len(tape),
        "budget_cents": budget_cents,
        **totals,
        "budget_utilization": ratio(totals["spend_cents"], budget_cents),
        "win_rate": ratio(totals["impressions"], totals["bids"]),
        "delivery_rate": ratio(totals["impressions"], len(tape)),
        **business_metrics(
            *(
                totals[field]
                for field in (
                    "spend_cents",
                    "revenue_cents",
                    "refund_cents",
                    "direct_cost_cents",
                    "conversions",
                )
            )
        ),
        **({"trace": rows} if trace else {}),
    }


def fixed_bid(_):
    return 115


def maximum_bid(_):
    return MAX_BID


def no_bid(_):
    return 0


def value_bid(observation):
    signal = observation.signal
    expected_value = (
        signal.conversion_probability_bps * signal.expected_margin_per_conversion_cents
    )
    bid = max(0, expected_value * 85 // 1_000_000)
    return min(bid, MAX_BID, observation.remaining_budget_cents)


BASELINES = {
    "no_bid": no_bid,
    "fixed_115": fixed_bid,
    "maximum_bid": maximum_bid,
    "margin_value": value_bid,
}


def pair_summary(results, names):
    fields = (
        "requests",
        "bids",
        "impressions",
        "conversions",
        "spend_cents",
        "revenue_cents",
        "refund_cents",
        "direct_cost_cents",
        "net_contribution_cents",
    )
    summary = {}
    for name in names:
        own = [row for row in results if row["policy"] == name]
        totals = {key: sum(row[key] for row in own) for key in fields}
        summary[name] = {
            **totals,
            **business_metrics(
                *(
                    totals[field]
                    for field in (
                        "spend_cents",
                        "revenue_cents",
                        "refund_cents",
                        "direct_cost_cents",
                        "conversions",
                    )
                )
            ),
            "win_rate": ratio(totals["impressions"], totals["bids"]),
            "delivery_rate": ratio(totals["impressions"], totals["requests"]),
        }
    fixed = {
        (row["scenario"], row["seed"]): row
        for row in results
        if row["policy"] == "fixed_115"
    }
    comparisons = {}
    for name in names:
        if name == "fixed_115":
            continue
        pairs = []
        for row in results:
            if row["policy"] == name:
                control = fixed[row["scenario"], row["seed"]]
                pairs.append({key: row[key] - control[key] for key in SCORE_FIELDS})
        profit = [diff["net_contribution_cents"] for diff in pairs]
        comparisons[name] = {
            "pairs": len(pairs),
            "total_delta_vs_fixed_115": {
                k: sum(pair[k] for pair in pairs) for k in SCORE_FIELDS
            },
            "higher_net_contribution": sum(x > 0 for x in profit),
            "equal_net_contribution": sum(x == 0 for x in profit),
            "lower_net_contribution": sum(x < 0 for x in profit),
            "more_conversions_lower_net_contribution": sum(
                pair["conversions"] > 0 and pair["net_contribution_cents"] < 0
                for pair in pairs
            ),
        }
    return {"totals": summary, "paired": comparisons}


def evaluate(split="eval", seeds=24, candidate=None, *, trace=False):
    if not 1 <= seeds <= 500:
        raise ValueError("seeds must be between 1 and 500")
    start = SPLIT_START[split]
    policies = dict(BASELINES)
    if candidate:
        policies["candidate"] = candidate
    results = []
    for scenario in SCENARIOS:
        for offset in range(seeds):
            seed = start + offset
            tape = market(scenario, seed)
            budget = BUDGETS[offset % len(BUDGETS)]
            for name, policy in policies.items():
                results.append(
                    {
                        "scenario": scenario,
                        "seed": seed,
                        "policy": name,
                        **replay(tape, budget, policy, trace=trace),
                    }
                )
    return {
        "schema": "adagentbench.economics.v1",
        "source": "synthetic",
        "split": split,
        "summary": pair_summary(results, policies),
        "by_scenario": {
            scenario: pair_summary(
                [row for row in results if row["scenario"] == scenario],
                policies,
            )
            for scenario in SCENARIOS
        },
        "by_budget_cents": {
            str(budget): pair_summary(
                [row for row in results if row["budget_cents"] == budget],
                policies,
            )
            for budget in BUDGETS
            if any(row["budget_cents"] == budget for row in results)
        },
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON (the default)")
    parser.add_argument("--split", choices=SPLIT_START, default="eval")
    parser.add_argument("--seeds", type=int, default=24)
    parser.add_argument(
        "--trace", action="store_true", help="include per-request audit rows"
    )
    parser.add_argument(
        "--candidate",
        metavar="MODULE:FUNCTION",
        help="run a trusted local Python policy",
    )
    args = parser.parse_args()
    candidate = None
    if args.candidate:
        try:
            module, name = args.candidate.split(":", 1)
            candidate = getattr(import_module(module), name)
            if not callable(candidate):
                raise TypeError("candidate must be callable")
        except (ImportError, AttributeError, TypeError, ValueError) as exc:
            parser.error(str(exc))
    try:
        report = evaluate(args.split, args.seeds, candidate, trace=args.trace)
    except ValueError as exc:
        parser.error(str(exc))
    if candidate:
        report["candidate"] = args.candidate
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
