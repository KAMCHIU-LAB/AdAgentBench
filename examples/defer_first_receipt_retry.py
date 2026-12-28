"""Measure the cost of waiting one tick before an independent receipt retry."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, make_case

from .receipt_feedback import ACTION_CONTRACT, compare_case
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_only import RETRY_ONLY
from .single_pending_receipt import single_pending_receipt
from .staggered_receipts import FEEDBACK_VERSION, READY_LEAD_BY_SLOT, StaggeredReceiptEnvironment


SOURCES = [
    "https://aws.amazon.com/blogs/developer/updated-default-retry-behavior-for-aws-sdks-and-tools/",
    "https://docs.aws.amazon.com/sdkref/latest/guide/feature-retry-behavior.html",
    "https://arxiv.org/abs/2602.14257v2",
]


def make_defer_first_receipt_retry():
    """Give newly observed keys one tick to clear while delivery is idle."""
    previous_keys: frozenset[str] = frozenset()

    def defer_first_receipt_retry(observation: Observation) -> Action | RecoveryAction | str:
        nonlocal previous_keys
        pending_keys = frozenset(observation.pending_keys)
        has_older_key = not pending_keys.isdisjoint(previous_keys)
        previous_keys = pending_keys

        action = single_pending_receipt(observation)
        if action == RETRY_ONLY and not has_older_key:
            return Action.WAIT
        return action

    return defer_first_receipt_retry


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_case(split, make_case(scenario, seed),
                     single_pending_receipt, make_defer_first_receipt_retry(),
                     environment_type=StaggeredReceiptEnvironment)
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    results = [row for split in ("dev", "eval") for row in run_split(split)]
    units_saved = sum(row["single_pending_receipt"]["retry_call_units"]
                      - row["defer_first_receipt_retry"]["retry_call_units"] for row in results)
    print(json.dumps({
        "iteration": 17,
        "outcome": "experiment",
        "summary": (
            f"One tick of waiting before independent retries saved {units_saved} synthetic "
            "per-key retry units. The paired traces record the cost in confirmation time."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "wait_ticks_on_first_visibility": 1,
            "wait_scope": "retry_only_when_all_keys_are_new",
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
