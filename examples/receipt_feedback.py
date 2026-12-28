"""Compare active retries with waiting under a shared synthetic receipt clock."""

import json

from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .hold_receipt_reserve import hold_receipt_reserve
from .reserve_budget import METRICS, SEEDS_PER_SPLIT
from .retry_only import ACTION_CONTRACT, RetryOnlyEnvironment, retry_only


FEEDBACK_VERSION = "receipt-feedback-v1"
READY_LEAD_TICKS = 2
SOURCES = [
    "https://aws.amazon.com/blogs/developer/announcing-updated-retry-behavior-for-aws-sdks-and-tools/",
    "https://google.aip.dev/155",
    "https://arxiv.org/abs/2602.14257v2",
]


class ReceiptFeedbackEnvironment(RetryOnlyEnvironment):
    """Let a retry retrieve an already committed receipt before its push arrives."""

    def _ready_lead_ticks(self, key: str) -> int:
        return READY_LEAD_TICKS

    def _retry_pending(self, keys: tuple[str, ...] | None = None) -> None:
        super()._retry_pending(keys)
        tick = self.observation.tick
        for key in tuple(self._pending) if keys is None else keys:
            if tick >= self._pending[key][1] - self._ready_lead_ticks(key):
                del self._pending[key]


def summarize_receipts(row: dict, push_ticks: dict[int, int] | None = None) -> dict:
    trace = row["trace"]
    observations = [step["observation"] for step in trace["steps"]] + [trace["final_observation"]]
    pending_ticks = {}
    for observation in observations:
        for key in observation["pending_keys"]:
            pending_ticks.setdefault(key, []).append(observation["tick"])

    retries = trace["settlement"]["retries"]
    if push_ticks is None:
        receipt_tick = row["events"]["receipt_tick"]
        push_ticks = {} if receipt_tick is None else {receipt_tick: receipt_tick + row["events"]["receipt_age"]}
    final_tick = observations[-1]["tick"]
    delivery_ticks = {charge["key"]: charge["tick"] for charge in trace["settlement"]["charges"]}
    receipts = []
    for key, ticks in pending_ticks.items():
        push_tick = push_ticks[delivery_ticks[key]]
        last_pending = ticks[-1]
        confirmed_tick = last_pending + 1 if last_pending < final_tick else None
        receipts.append({
            "key": key,
            "visible_pending_ticks": ticks,
            "confirmed_tick": confirmed_tick,
            "ticks_saved_vs_push": push_tick - confirmed_tick if confirmed_tick is not None else None,
        })
    return {
        **{key: row[key] for key in METRICS},
        "retry_call_units": len(retries),
        "retries": retries,
        "receipts": receipts,
    }


def compare_case(split, case, baseline_policy, candidate_policy, *,
                 environment_type=ReceiptFeedbackEnvironment, push_ticks=None) -> dict:
    baseline, candidate = (
        evaluate_case(case, policy, policy_name=policy.__name__,
                      environment_type=environment_type)
        for policy in (baseline_policy, candidate_policy)
    )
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
        "action_differences": action_differences,
        **{row["policy"]: summarize_receipts(row, push_ticks) for row in (baseline, candidate)},
    }


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [
        compare_case(split, make_case(scenario, seed), hold_receipt_reserve, retry_only)
        for scenario in SCENARIOS
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2)
    ]


def main() -> None:
    print(json.dumps({
        "iteration": 12,
        "outcome": "experiment",
        "summary": (
            "Active retries advanced more receipt confirmations under the shared early-read model. "
            "The reserved compound cases gained recovery conversions, while development receipt-delay "
            "cases spent more during the outage and lost one recovery conversion."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "feedback_version": FEEDBACK_VERSION,
        "policy_kind": "deterministic_rules",
        "configuration": {
            "receipt_ready_ticks_before_push": READY_LEAD_TICKS,
            "retry_call_units_per_key": 1,
            "seeds_per_scenario_per_split": SEEDS_PER_SPLIT,
        },
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
