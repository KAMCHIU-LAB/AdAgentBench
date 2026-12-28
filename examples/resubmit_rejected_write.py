"""Compare one-tick resubmission against ordinary rollback on paired stress cases."""

import json
from dataclasses import replace

from adagentbench.environment import Action
from adagentbench.stress import Case, PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .overlapping_receipts import BATCH_OFFSETS, FEEDBACK_VERSION, receipt_schedule
from .receipt_feedback import summarize_receipts
from .rejected_write import REJECTED_SLOT
from .reserve_budget import MAX_OPPORTUNITY_CENTS, SEEDS_PER_SPLIT
from .retry_older_receipts import make_retry_older_receipts
from .staggered_receipts import READY_LEAD_BY_SLOT
from .write_rejection_receipts import WriteRejectionObservation, WriteRejectionReceiptEnvironment


RESUBMIT = "resubmit:"
SOURCES = [
    "https://developers.google.com/google-ads/api/docs/best-practices/error-types",
    "https://developers.google.com/google-ads/api/docs/best-practices/partial-failures",
    "https://arxiv.org/abs/2602.14257v2",
]


class ResubmissionEnvironment(WriteRejectionReceiptEnvironment):
    """In this contract, each visible rejection can be resubmitted on that tick."""

    def _delivery_action(self, current: WriteRejectionObservation, action: str) -> Action | None:
        if not action.startswith(RESUBMIT):
            return super()._delivery_action(current, action)
        key = action.removeprefix(RESUBMIT)
        if current.paused or current.suspended or key not in current.rejected_keys:
            return None
        original = self._market[current.tick - 1][REJECTED_SLOT]
        if key in self._ledger or self._spend + original.cost > current.budget:
            return None
        self._retry_pending()
        self._submit(replace(original, tick=current.tick))
        return Action.WAIT


def make_resubmit_rejected_write():
    baseline = make_retry_older_receipts()

    def resubmit_rejected_write(observation: WriteRejectionObservation) -> str:
        action = baseline(observation)
        if (action != Action.ROLLBACK or observation.paused or observation.suspended
                or not observation.rejected_keys or observation.report.as_of != observation.tick):
            return action
        available = observation.budget - sum(cohort.spend for cohort in observation.report.cohorts)
        if available >= MAX_OPPORTUNITY_CENTS:
            return RESUBMIT + observation.rejected_keys[0]
        return action

    return resubmit_rejected_write


def compare_resubmission(
    split: str, case: Case, *,
    baseline_factory=make_retry_older_receipts,
    candidate_factory=make_resubmit_rejected_write,
) -> dict:
    baseline, candidate = (
        evaluate_case(case, policy, policy_name=policy.__name__, environment_type=ResubmissionEnvironment)
        for policy in (baseline_factory(), candidate_factory())
    )
    schedule = receipt_schedule(case.events)
    results = {}
    for row in (baseline, candidate):
        steps = row["trace"]["steps"]
        settled = row["trace"]["settlement"]
        results[row["policy"]] = {
            **summarize_receipts(row, schedule),
            "resubmission_call_units": sum(step["action"].startswith(RESUBMIT) for step in steps),
            "charges": settled["charges"],
            "settled_cohorts": settled["report"]["cohorts"],
        }
    return {
        "split": split,
        "scenario": case.scenario,
        "seed": case.seed,
        "budget": case.budget,
        "events": baseline["events"],
        "outage_window": baseline["outage_window"],
        "recovery_window": baseline["recovery_window"],
        "decision_evidence": [
            {"baseline": before, "candidate": after}
            for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
            if before["observation"]["rejected_keys"] or before["action"] != after["action"]
        ],
        **results,
    }


def run_split(
    split: str, *,
    baseline_factory=make_retry_older_receipts,
    candidate_factory=make_resubmit_rejected_write,
) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_resubmission(
            split, make_case(scenario, seed),
            baseline_factory=baseline_factory, candidate_factory=candidate_factory,
        )
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    count = sum(row["resubmit_rejected_write"]["resubmission_call_units"] for row in results)
    print(json.dumps({
        "iteration": 22,
        "outcome": "experiment",
        "summary": (
            f"A one-tick resubmission replaced ordinary rollback in {count} of {len(results)} "
            "matched synthetic pairs. Both delivery scores and per-key call counts are reported."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "write_fault_version": "transient-write-rejection-v1",
        "observation_contract": "transient-write-rejection-receipt-v1",
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_batch_offsets": BATCH_OFFSETS,
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "resubmission_call_units_per_write": 1,
            "resubmission_window_ticks": 1,
            "minimum_visible_headroom_cents": MAX_OPPORTUNITY_CENTS,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
            "scoring_windows": PROTOCOL_VERSION,
            "rejected_slot_of_first_delayed_batch": REJECTED_SLOT,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
