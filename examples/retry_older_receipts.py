"""Compare all-key and selective independent retries on the overlapping receipt clock."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryObservation
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, make_case

from .defer_first_receipt_retry import make_defer_first_receipt_retry
from .overlapping_receipts import (
    BATCH_OFFSETS, FEEDBACK_VERSION, OverlappingReceiptEnvironment, overlap_ticks, receipt_schedule,
)
from .receipt_feedback import compare_case
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_only import RETRY_ONLY
from .staggered_receipts import READY_LEAD_BY_SLOT


ACTION_CONTRACT = "receipt-retry-v2"
SELECTIVE_RETRY = "retry_only:"
SOURCES = [
    "https://docs.cloud.google.com/pubsub/docs/subscription-retry-policy",
    "https://arxiv.org/abs/2602.14257v2",
]


class SelectiveRetryEnvironment(OverlappingReceiptEnvironment):
    """Accept a list of visible keys for an independent retry."""

    def _delivery_action(self, current: RecoveryObservation, action: str) -> Action | None:
        if not action.startswith(SELECTIVE_RETRY):
            return super()._delivery_action(current, action)
        keys = tuple(action.removeprefix(SELECTIVE_RETRY).split(","))
        if current.paused or len(set(keys)) != len(keys) or not set(keys).issubset(current.pending_keys):
            return None
        self._retry_pending(keys)
        return Action.WAIT


def make_retry_older_receipts():
    baseline = make_defer_first_receipt_retry()
    previous_keys: frozenset[str] = frozenset()

    def retry_older_receipts(observation: Observation) -> str:
        nonlocal previous_keys
        pending = observation.pending_keys
        older = tuple(key for key in pending if key in previous_keys)
        previous_keys = frozenset(pending)
        action = baseline(observation)
        if action == RETRY_ONLY and 0 < len(older) < len(pending):
            return SELECTIVE_RETRY + ",".join(older)
        return action

    return retry_older_receipts


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    results = []
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            schedule = receipt_schedule(case.events)
            baseline, candidate = make_defer_first_receipt_retry(), make_retry_older_receipts()
            row = compare_case(split, case, baseline, candidate,
                               environment_type=SelectiveRetryEnvironment, push_ticks=schedule)
            row["receipt_schedule"] = [
                {"delivery_tick": delivery, "push_tick": push} for delivery, push in schedule.items()
            ]
            row["overlap_ticks"] = {
                name: overlap_ticks(row[name]["receipts"]) for name in (baseline.__name__, candidate.__name__)
            }
            results.append(row)
    return results


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    print(json.dumps({
        "iteration": 19,
        "outcome": "experiment",
        "summary": "Matched synthetic replays compare all-key independent retries with retries limited "
                   "to keys already visible one tick earlier when both new and old keys are pending.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": ACTION_CONTRACT,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_batch_offsets": BATCH_OFFSETS,
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
            "scoring_windows": PROTOCOL_VERSION,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
