"""Replay the stage 17 rules with two independently scheduled receipt batches."""

import json
from collections import defaultdict

from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, make_case

from .defer_first_receipt_retry import make_defer_first_receipt_retry
from .receipt_feedback import ACTION_CONTRACT, compare_case
from .reserve_budget import SEEDS_PER_SPLIT
from .single_pending_receipt import single_pending_receipt
from .staggered_receipts import READY_LEAD_BY_SLOT, StaggeredReceiptEnvironment


FEEDBACK_VERSION = "receipt-feedback-v3"
BATCH_OFFSETS = (0, 1)
SOURCES = [
    "https://docs.cloud.google.com/pubsub/docs/subscription-retry-policy",
    "https://arxiv.org/abs/2602.14257v2",
]


def receipt_schedule(events) -> dict[int, int]:
    if events.receipt_tick is None:
        return {}
    batches = [events.receipt_tick + offset for offset in BATCH_OFFSETS]
    return {tick: tick + events.receipt_age for tick in batches}


class OverlappingReceiptEnvironment(StaggeredReceiptEnvironment):
    def __init__(self, scenario, seed, *, budget, _events):
        super().__init__(scenario, seed, budget=budget, _events=_events)
        self._receipt_schedule = receipt_schedule(_events)

    def _receipt_push_tick(self, tick: int) -> int | None:
        return self._receipt_schedule.get(tick)


def overlap_ticks(receipts: list[dict]) -> list[int]:
    batches_by_tick = defaultdict(set)
    for receipt in receipts:
        batch = int(receipt["key"].split(":", 1)[0])
        for tick in receipt["visible_pending_ticks"]:
            batches_by_tick[tick].add(batch)
    return sorted(tick for tick, batches in batches_by_tick.items() if len(batches) > 1)


def run_split(split: str) -> list[dict]:
    results = []
    start = SPLIT_START[split]
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            schedule = receipt_schedule(case.events)
            baseline = single_pending_receipt
            candidate = make_defer_first_receipt_retry()
            row = compare_case(split, case, baseline, candidate,
                               environment_type=OverlappingReceiptEnvironment, push_ticks=schedule)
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
    overlapping_pairs = sum(any(row["overlap_ticks"].values()) for row in results)
    print(json.dumps({
        "iteration": 18,
        "outcome": "experiment",
        "summary": (
            f"An adjacent delayed receipt batch exposed cross-batch pending keys in {overlapping_pairs} "
            f"of {len(results)} matched synthetic pairs. The prior retry rules share the same clock."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_batch_offsets": BATCH_OFFSETS,
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
            "scoring_windows": "stress-v1",
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
