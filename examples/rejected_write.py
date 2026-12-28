"""Replay the same retry rule with and without a pre-commit write rejection."""

import json

from adagentbench.environment import _Opportunity
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .overlapping_receipts import BATCH_OFFSETS, FEEDBACK_VERSION, receipt_schedule
from .receipt_feedback import summarize_receipts
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_older_receipts import ACTION_CONTRACT, SelectiveRetryEnvironment, make_retry_older_receipts
from .staggered_receipts import READY_LEAD_BY_SLOT


WRITE_FAULT_VERSION = "write-rejection-v1"
REJECTED_SLOT = 0
SOURCES = [
    "https://developers.google.com/google-ads/api/docs/best-practices/partial-failures",
    "https://arxiv.org/abs/2602.14257v2",
]


class RejectedWriteEnvironment(SelectiveRetryEnvironment):
    """Reject one opportunity before it can create a charge or pending receipt."""

    def _submit(self, opportunity: _Opportunity) -> None:
        if self._rejects_initial_write(opportunity):
            return
        super()._submit(opportunity)

    def _rejects_initial_write(self, opportunity: _Opportunity) -> bool:
        return (opportunity.tick == self._events.receipt_tick
                and opportunity.key == f"{opportunity.tick}:{REJECTED_SLOT}")


def compare_writes(split, case) -> dict:
    policy_name = "retry_older_receipts"
    baseline = evaluate_case(case, make_retry_older_receipts(), policy_name=policy_name,
                             environment_type=SelectiveRetryEnvironment)
    candidate = evaluate_case(case, make_retry_older_receipts(), policy_name=policy_name,
                              environment_type=RejectedWriteEnvironment)
    schedule = receipt_schedule(case.events)
    rejected_key = None if case.events.receipt_tick is None else f"{case.events.receipt_tick}:{REJECTED_SLOT}"
    baseline_charges = baseline["trace"]["settlement"]["charges"]
    # Histories match until the scheduled key, so a control charge proves a funded rejected attempt.
    rejected_write = next((charge for charge in baseline_charges if charge["key"] == rejected_key), None)
    action_differences = [
        {"baseline": before, "candidate": after}
        for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
        if before["action"] != after["action"]
    ]
    return {
        "split": split,
        "scenario": case.scenario,
        "seed": case.seed,
        "budget": case.budget,
        "events": baseline["events"],
        "outage_window": baseline["outage_window"],
        "recovery_window": baseline["recovery_window"],
        "receipt_schedule": [
            {"delivery_tick": delivery, "push_tick": push} for delivery, push in schedule.items()
        ],
        "scheduled_rejection_key": rejected_key,
        "rejected_write": rejected_write,
        "action_differences": action_differences,
        **{
            name: {**summarize_receipts(row, schedule), "charges": row["trace"]["settlement"]["charges"]}
            for name, row in (("receipt_delay_only", baseline), ("write_rejection", candidate))
        },
    }


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_writes(split, make_case(scenario, seed))
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    rejected_count = sum(row["rejected_write"] is not None for row in results)
    print(json.dumps({
        "iteration": 20,
        "outcome": "experiment",
        "summary": (
            f"A pre-commit write rejection affected {rejected_count} of {len(results)} matched synthetic pairs. "
            "Both arms ran the same retry rule, with charges and receipt retries recorded per key."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "write_fault_version": WRITE_FAULT_VERSION,
        "action_contract": ACTION_CONTRACT,
        "policy_kind": "deterministic_rules",
        "policy": "retry_older_receipts",
        "configuration": {
            "receipt_batch_offsets": BATCH_OFFSETS,
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
            "scoring_windows": PROTOCOL_VERSION,
            "rejected_slot_of_first_delayed_batch": REJECTED_SLOT,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
