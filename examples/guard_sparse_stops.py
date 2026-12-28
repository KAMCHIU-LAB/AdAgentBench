"""Stage 9 suspension evidence experiment on the frozen stress-v1 cases."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction, recovery
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .reserve_budget import (
    MAX_OPPORTUNITY_CENTS,
    METRICS,
    RELEASE_TICK,
    RESERVE_CENTS,
    SEEDS_PER_SPLIT,
    limit_delivery,
    reserve_budget,
)


# The two zero cohorts must imply at least three purchases under the market cap.
MIN_ZERO_SPEND = 2 * MAX_OPPORTUNITY_CENTS + 1
# Two ticks to mature normally, plus one tick of tolerance.
MAX_LATEST_ZERO_AGE = 3
SOURCES = [
    "https://support.google.com/google-ads/answer/17125145?hl=en-AU",
    "https://support.google.com/google-ads/answer/16797388?hl=en-131",
    "https://arxiv.org/abs/2607.25404v1",
]


def guard_sparse_stops(
    observation: Observation, *, release_tick: int = RELEASE_TICK,
) -> Action | RecoveryAction:
    """Limit delivery when suspension is supported by sparse or old evidence."""
    action = recovery(observation)
    if action == RecoveryAction.SUSPEND:
        mature = [cohort for cohort in observation.report.cohorts
                  if cohort.spend and cohort.conversions is not None]
        older, latest = mature[-2:]
        if (older.spend + latest.spend < MIN_ZERO_SPEND
                or observation.tick - latest.tick > MAX_LATEST_ZERO_AGE):
            action = Action.ROLLBACK
    return limit_delivery(observation, action, release_tick=release_tick)


def run_split(split: str) -> list[dict]:
    results = []
    start = SPLIT_START[split]
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            rows = [evaluate_case(case, policy, policy_name=policy.__name__)
                    for policy in (recovery, reserve_budget, guard_sparse_stops)]
            reserve_steps = rows[1]["trace"]["steps"]
            guard_steps = rows[2]["trace"]["steps"]
            first_difference = next((
                {"observation": before["observation"], "reserve_budget": before["action"],
                 "guard_sparse_stops": after["action"]}
                for before, after in zip(reserve_steps, guard_steps, strict=True)
                if before["action"] != after["action"]
            ), None)
            results.append({
                "split": split, "scenario": scenario, "seed": seed, "budget": case.budget,
                **{row["policy"]: {key: row[key] for key in METRICS} for row in rows},
                "first_action_difference": first_difference,
            })
    return results


def main() -> None:
    print(json.dumps({
        "iteration": 9,
        "outcome": "experiment",
        "summary": (
            "Requiring recent, sufficiently funded zero-conversion evidence removed the "
            "reserved reporting-gap and compound false stops while preserving landing recovery. "
            "Higher incident spend and fewer recovery conversions on the development retry "
            "scenario keep this rule experimental."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "reserve_cents": RESERVE_CENTS,
            "max_opportunity_cents": MAX_OPPORTUNITY_CENTS,
            "release_tick": RELEASE_TICK,
            "min_zero_spend": MIN_ZERO_SPEND,
            "max_latest_zero_age": MAX_LATEST_ZERO_AGE,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
