"""Measure the visibility of pre-commit write rejections on frozen stress cases."""

import json
from dataclasses import dataclass

from adagentbench.environment import _Opportunity
from adagentbench.recovery import RecoveryObservation
from adagentbench.stress import Case, PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .overlapping_receipts import BATCH_OFFSETS, FEEDBACK_VERSION, receipt_schedule
from .receipt_feedback import summarize_receipts
from .rejected_write import REJECTED_SLOT, SOURCES, WRITE_FAULT_VERSION, RejectedWriteEnvironment
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_older_receipts import ACTION_CONTRACT, make_retry_older_receipts
from .staggered_receipts import READY_LEAD_BY_SLOT


OBSERVATION_CONTRACT = "write-rejection-receipt-v1"


@dataclass(frozen=True, slots=True)
class WriteRejectionObservation(RecoveryObservation):
    rejected_keys: tuple[str, ...]


class WriteRejectionReceiptEnvironment(RejectedWriteEnvironment):
    """Expose a funded pre-commit rejection for the next observation only."""

    _rejection: tuple[int, str] | None = None

    def _submit(self, opportunity: _Opportunity) -> None:
        if (self._rejects_initial_write(opportunity)
                and self._spend + opportunity.cost <= self._observation.budget):
            self._rejection = (opportunity.tick + 1, opportunity.key)
        super()._submit(opportunity)

    @property
    def observation(self) -> WriteRejectionObservation:
        current = super().observation
        rejected_keys = ()
        if self._rejection is not None:
            visible_tick, key = self._rejection
            if current.tick == visible_tick:
                rejected_keys = (key,)
        return WriteRejectionObservation(
            current.tick, current.budget, current.report, current.pending_keys, current.paused,
            current.suspended, current.probe_tick, rejected_keys,
        )


def compare_visibility(split: str, case: Case) -> dict:
    baseline, candidate = (
        evaluate_case(case, make_retry_older_receipts(), policy_name="retry_older_receipts",
                      environment_type=environment)
        for environment in (RejectedWriteEnvironment, WriteRejectionReceiptEnvironment)
    )
    schedule = receipt_schedule(case.events)
    return {
        "split": split,
        "scenario": case.scenario,
        "seed": case.seed,
        "budget": case.budget,
        "events": baseline["events"],
        "outage_window": baseline["outage_window"],
        "recovery_window": baseline["recovery_window"],
        "rejection_observations": [
            {"baseline": before, "candidate": after}
            for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
            if after["observation"]["rejected_keys"] or before["action"] != after["action"]
        ],
        **{
            name: {**summarize_receipts(row, schedule), "charges": row["trace"]["settlement"]["charges"]}
            for name, row in (("implicit_rejection", baseline), ("explicit_rejection", candidate))
        },
    }


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_visibility(split, make_case(scenario, seed))
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    observations = [
        step["candidate"]["observation"]
        for row in results for step in row["rejection_observations"]
        if step["candidate"]["observation"]["rejected_keys"]
    ]
    mixed = sum(bool(observation["pending_keys"]) for observation in observations)
    print(json.dumps({
        "iteration": 21,
        "outcome": "experiment",
        "summary": (
            f"Explicit rejection receipts were visible in {len(observations)} of {len(results)} matched "
            f"synthetic pairs, alongside pending keys in {mixed}. Both arms ran the same deterministic rule."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "write_fault_version": WRITE_FAULT_VERSION,
        "observation_contract": OBSERVATION_CONTRACT,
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
