"""Compare two synthetic receipt clocks with the same active-retry rule."""

import json

from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .receipt_feedback import (
    ACTION_CONTRACT, FEEDBACK_VERSION, READY_LEAD_TICKS, ReceiptFeedbackEnvironment,
    summarize_receipts,
)
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_only import retry_only
from .staggered_receipts import (
    FEEDBACK_VERSION as STAGGERED_VERSION,
    READY_LEAD_BY_SLOT,
    StaggeredReceiptEnvironment,
)


SOURCES = [
    "https://arxiv.org/abs/2602.14257v2",
    "https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes-batching-concurrency.html",
]


def compare_clocks(split, case) -> dict:
    baseline, candidate = [
        evaluate_case(case, retry_only, policy_name=retry_only.__name__, environment_type=environment)
        for environment in (ReceiptFeedbackEnvironment, StaggeredReceiptEnvironment)
    ]
    before, after = baseline["trace"], candidate["trace"]
    differences = []
    for baseline_step, candidate_step, baseline_cohort, candidate_cohort in zip(
        before["steps"], after["steps"],
        before["settlement"]["report"]["cohorts"], after["settlement"]["report"]["cohorts"],
        strict=True,
    ):
        if (baseline_step["action"] != candidate_step["action"]
                or baseline_cohort != candidate_cohort):
            differences.append({
                "baseline": baseline_step,
                "candidate": candidate_step,
                "baseline_cohort": baseline_cohort,
                "candidate_cohort": candidate_cohort,
            })
    return {
        "split": split,
        "scenario": case.scenario,
        "seed": case.seed,
        "budget": case.budget,
        "events": baseline["events"],
        "outage_window": baseline["outage_window"],
        "recovery_window": baseline["recovery_window"],
        "baseline": summarize_receipts(baseline),
        "candidate": summarize_receipts(candidate),
        "decision_differences": differences,
    }


def main() -> None:
    print(json.dumps({
        "iteration": 15,
        "outcome": "experiment",
        "summary": "Matched replay of receipt clocks with per-tick decision and settlement evidence.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "policy": retry_only.__name__,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "baseline": {"feedback_version": FEEDBACK_VERSION, "read_lead_ticks": READY_LEAD_TICKS},
            "candidate": {"feedback_version": STAGGERED_VERSION, "read_lead_ticks": READY_LEAD_BY_SLOT},
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [
            compare_clocks(split, make_case(scenario, seed))
            for split, start in SPLIT_START.items()
            for scenario in SCENARIOS
            for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
        ],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
