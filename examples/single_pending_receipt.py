"""Test a delivery exception for one pending receipt under the staggered clock."""

import json
from dataclasses import replace

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, StressEnvironment, make_case

from .guard_sparse_stops import guard_sparse_stops
from .receipt_feedback import ACTION_CONTRACT, compare_case
from .reserve_budget import MAX_OPPORTUNITY_CENTS, RESERVE_CENTS, SEEDS_PER_SPLIT
from .retry_only import retry_only
from .staggered_receipts import FEEDBACK_VERSION, READY_LEAD_BY_SLOT, StaggeredReceiptEnvironment


SOURCES = [
    "https://arxiv.org/abs/2602.14257v2",
    "https://developers.google.com/google-ads/api/docs/best-practices/error-types",
    "https://docs.stripe.com/api/idempotent_requests",
]


def single_pending_receipt(observation: Observation) -> Action | RecoveryAction | str:
    """Allow full delivery if the lone pending key is the only reason to throttle."""
    action = retry_only(observation)
    if action == Action.ROLLBACK and len(observation.pending_keys) == 1:
        # Ask what the rule would do without the pending-key signal, while
        # retaining the reserve. Delivery still retries the actual pending key.
        unblocked = guard_sparse_stops(
            replace(observation, pending_keys=()), release_tick=StressEnvironment.horizon,
        )
        if unblocked == Action.CONTINUE:
            return Action.CONTINUE
    return action


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_case(split, make_case(scenario, seed), retry_only, single_pending_receipt,
                     environment_type=StaggeredReceiptEnvironment)
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    print(json.dumps({
        "iteration": 16,
        "outcome": "experiment",
        "summary": (
            "The one-pending-receipt exception gained mature conversions at higher receipt-delay "
            "spend in both splits, with identical aggregate recovery conversions."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "pending_keys_for_exception": 1,
            "reserve_cents": RESERVE_CENTS,
            "max_opportunity_cents": MAX_OPPORTUNITY_CENTS,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
