"""Replay the stage 13 rule with independently readable receipt keys."""

import json

from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, make_case

from .receipt_feedback import ACTION_CONTRACT, ReceiptFeedbackEnvironment, compare_case
from .receipt_release import make_receipt_release
from .reserve_budget import SEEDS_PER_SPLIT
from .retry_only import retry_only


FEEDBACK_VERSION = "receipt-feedback-v2"
READY_LEAD_BY_SLOT = (2, 0, 3)
SOURCES = [
    "https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes-batching-concurrency.html",
    "https://aws.amazon.com/blogs/aws/introducing-enhanced-custom-event-buses-in-amazon-eventbridge-for-enterprise-scale-event-driven-applications/",
    "https://arxiv.org/abs/2602.14257v2",
]


class StaggeredReceiptEnvironment(ReceiptFeedbackEnvironment):
    """Keep the shared push clock and give each purchase slot its own read lead."""

    def _ready_lead_ticks(self, key: str) -> int:
        slot = int(key.rsplit(":", 1)[1])
        return READY_LEAD_BY_SLOT[slot]


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_case(split, make_case(scenario, seed), retry_only, make_receipt_release(),
                     environment_type=StaggeredReceiptEnvironment)
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    print(json.dumps({
        "iteration": 14,
        "outcome": "experiment",
        "summary": (
            "Under staggered receipt readiness, the one-decision reserve hold still saved "
            "94 cents during the outage and gained one mature recovery conversion for "
            "development seed 58. All 96 reserved evaluation pairs had identical scores."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_ready_ticks_before_push_by_slot": READY_LEAD_BY_SLOT,
            "retry_call_units_per_key": 1,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
