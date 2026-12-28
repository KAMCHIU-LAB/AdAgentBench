"""Test one budget-limited rollback when a resubmission supports suspension."""

import json

from adagentbench.environment import Action
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SPLIT_START, StressEnvironment

from .overlapping_receipts import FEEDBACK_VERSION
from .reserve_budget import limit_delivery
from .resubmit_rejected_write import RESUBMIT, make_resubmit_rejected_write
from .resubmit_rejected_write import run_split as run_resubmissions
from .write_rejection_receipts import WriteRejectionObservation


SOURCES = [
    "https://arxiv.org/abs/2607.25404v1",
    "https://developers.google.com/google-ads/api/docs/conversions/reporting",
    "https://arxiv.org/abs/2602.14257v2",
]


def make_confirm_resubmission_stop():
    baseline = make_resubmit_rejected_write()
    resubmitted_at: int | None = None

    def confirm_resubmission_stop(observation: WriteRejectionObservation) -> str:
        nonlocal resubmitted_at
        action = baseline(observation)
        if action.startswith(RESUBMIT):
            resubmitted_at = observation.tick
        if action == RecoveryAction.SUSPEND and resubmitted_at is not None:
            mature = [cohort for cohort in observation.report.cohorts
                      if cohort.spend and cohort.conversions is not None]
            if any(cohort.tick == resubmitted_at for cohort in mature[-2:]):
                rollback = limit_delivery(
                    observation, Action.ROLLBACK, release_tick=StressEnvironment.horizon,
                )
                if rollback == Action.ROLLBACK:
                    resubmitted_at = None
                    return rollback
        return action

    return confirm_resubmission_stop


def run_split(split: str) -> list[dict]:
    return run_resubmissions(
        split,
        baseline_factory=make_resubmit_rejected_write,
        candidate_factory=make_confirm_resubmission_stop,
    )


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    changed = sum(
        row["resubmit_rejected_write"]["charges"] != row["confirm_resubmission_stop"]["charges"]
        for row in results
    )
    spend_saved = sum(
        row["resubmit_rejected_write"]["spend"] - row["confirm_resubmission_stop"]["spend"]
        for row in results
    )
    print(json.dumps({
        "iteration": 23,
        "outcome": "experiment",
        "summary": (
            "A budget-limited rollback can replace one suspension supported by a mature "
            f"resubmitted cohort. Charges changed in {changed} of {len(results)} paired cases "
            f"and total spend fell by {spend_saved} cents. The triggering case still false-stopped."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "write_fault_version": "transient-write-rejection-v1",
        "observation_contract": "transient-write-rejection-receipt-v1",
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "resubmission_configuration": "iteration-22.json",
            "max_suspension_overrides_per_resubmission": 1,
            "required_mature_funded_cohorts": 2,
            "scoring_windows": PROTOCOL_VERSION,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
