"""Stage 10 receipt-aware budget reserve on the frozen stress-v1 cases."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, StressEnvironment, evaluate_case, make_case

from .guard_sparse_stops import MAX_LATEST_ZERO_AGE, MIN_ZERO_SPEND, guard_sparse_stops
from .reserve_budget import MAX_OPPORTUNITY_CENTS, METRICS, RELEASE_TICK, RESERVE_CENTS, SEEDS_PER_SPLIT


SOURCES = [
    "https://arxiv.org/abs/2509.25429v2",
    "https://developers.google.com/google-ads/api/docs/best-practices/understand-api-errors",
    "https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/",
]


def hold_receipt_reserve(observation: Observation) -> Action | RecoveryAction:
    """Keep the ordinary delivery reserve while visible receipt keys are pending."""
    release_tick = StressEnvironment.horizon if observation.pending_keys else RELEASE_TICK
    return guard_sparse_stops(observation, release_tick=release_tick)


def run_split(split: str) -> list[dict]:
    results = []
    start = SPLIT_START[split]
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            baseline, candidate = (
                evaluate_case(case, policy, policy_name=policy.__name__)
                for policy in (guard_sparse_stops, hold_receipt_reserve)
            )
            first_difference = next((
                {"observation": before["observation"], "guard_sparse_stops": before["action"],
                 "hold_receipt_reserve": after["action"]}
                for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
                if before["action"] != after["action"]
            ), None)
            results.append({
                "split": split, "scenario": scenario, "seed": seed, "budget": case.budget,
                "outage_window": baseline["outage_window"],
                "recovery_window": baseline["recovery_window"],
                **{row["policy"]: {key: row[key] for key in METRICS} for row in (baseline, candidate)},
                "first_action_difference": first_difference,
            })
    return results


def main() -> None:
    print(json.dumps({
        "iteration": 10,
        "outcome": "experiment",
        "summary": (
            "Holding the reserve on pending receipts recovered delivery in the development retry case. "
            "Compound cases lost recovery conversions in both splits, so the rule remains experimental."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "reserve_cents": RESERVE_CENTS,
            "max_opportunity_cents": MAX_OPPORTUNITY_CENTS,
            "release_tick": RELEASE_TICK,
            "hold_reserve_while_receipts_pending": True,
            "min_zero_spend": MIN_ZERO_SPEND,
            "max_latest_zero_age": MAX_LATEST_ZERO_AGE,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
