"""Stage 8 budget-reserve experiment on the frozen stress-v1 cases."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction, recovery
from adagentbench.stress import SCENARIOS, SPLIT_START, StressEnvironment, evaluate_case, make_case


RESERVE_CENTS = 200
MAX_OPPORTUNITY_CENTS = 100
RELEASE_TICK = StressEnvironment.horizon * 2 // 3
SEEDS_PER_SPLIT = 16
SOURCES = [
    "https://arxiv.org/abs/2607.25404v1",
    "https://resilience4j.readme.io/docs/circuitbreaker",
    "https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0",
    "https://arxiv.org/abs/2412.10798",
]
METRICS = (
    "spend", "mature_conversions", "cpa", "outage_spend",
    "post_recovery_spend", "post_recovery_conversions", "recovery_delay",
    "false_stops", "pauses", "retry_attempts", "duplicate_charges", "invalid_actions",
)


def reserve_budget(observation: Observation) -> Action | RecoveryAction:
    """Hold a budget reserve during ordinary delivery in the first eight ticks."""
    return limit_delivery(observation, recovery(observation))


def limit_delivery(
    observation: Observation, action: Action | RecoveryAction, *, release_tick: int = RELEASE_TICK,
) -> Action | RecoveryAction:
    """Apply the reserve to ordinary delivery actions before its release tick."""
    if observation.tick >= release_tick or action not in (Action.CONTINUE, Action.ROLLBACK):
        return action

    # For ordinary delivery, recovery requires a current report. Retries
    # have already been charged, so only new opportunities need headroom.
    available = observation.budget - sum(cohort.spend for cohort in observation.report.cohorts)
    if available < RESERVE_CENTS + MAX_OPPORTUNITY_CENTS:
        return Action.WAIT
    if available < RESERVE_CENTS + 3 * MAX_OPPORTUNITY_CENTS:
        return Action.ROLLBACK
    return action


def run_split(split: str) -> list[dict]:
    results = []
    start = SPLIT_START[split]
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            pair = {}
            for policy in (recovery, reserve_budget):
                row = evaluate_case(case, policy, policy_name=policy.__name__)
                pair[policy.__name__] = {key: row[key] for key in METRICS}
            results.append({
                "split": split, "scenario": scenario, "seed": seed, "budget": case.budget, **pair,
            })
    return results


def main() -> None:
    print(json.dumps({
        "iteration": 8,
        "outcome": "experiment",
        "summary": (
            "A temporary budget reserve improved landing-outage recovery in both splits. "
            "Additional false stops in the reserved split limited the rule to an experiment."
        ),
        "sources": SOURCES,
        "protocol_version": "stress-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "reserve_cents": RESERVE_CENTS,
            "max_opportunity_cents": MAX_OPPORTUNITY_CENTS,
            "release_tick": RELEASE_TICK,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
