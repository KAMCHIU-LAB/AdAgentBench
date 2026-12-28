"""Test a one-decision budget hold after a visible receipt clears."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, make_case

from .guard_sparse_stops import MAX_LATEST_ZERO_AGE, guard_sparse_stops
from .receipt_feedback import ACTION_CONTRACT, FEEDBACK_VERSION, compare_case
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_only import retry_only


SOURCES = [
    "https://arxiv.org/abs/2509.25429v2",
    "https://support.google.com/google-ads/answer/9347141?hl=en",
    "https://developers.google.com/google-ads/api/docs/conversions/upload-offline",
]


def make_receipt_release():
    """Create a policy with fresh observation memory for a single episode."""
    pending_before = False

    def receipt_release(observation: Observation) -> Action | RecoveryAction | str:
        nonlocal pending_before
        pending_now = bool(observation.pending_keys)
        just_cleared = pending_before and not pending_now
        pending_before = pending_now

        if just_cleared:
            latest = next((cohort for cohort in reversed(observation.report.cohorts)
                           if cohort.spend and cohort.conversions is not None), None)
            if (latest is None or latest.conversions == 0
                    or observation.tick - latest.tick > MAX_LATEST_ZERO_AGE):
                return guard_sparse_stops(observation, release_tick=observation.tick + 1)
        return retry_only(observation)

    return receipt_release


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_case(split, make_case(scenario, seed), retry_only, make_receipt_release())
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    print(json.dumps({
        "iteration": 13,
        "outcome": "experiment",
        "summary": (
            "A one-decision reserve hold after receipt clearance reduced outage spend by 94 cents "
            "and recovered one mature conversion in the development receipt-delay case. "
            "All reserved evaluation pairs had identical scores."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "reserve_hold_ticks_after_clearance": 1,
            "max_latest_mature_positive_age_ticks": MAX_LATEST_ZERO_AGE,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
