"""Stage 11 experiment separating receipt retries from new delivery."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.recovery import RecoveryAction, RecoveryObservation
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, StressEnvironment, evaluate_case, make_case

from .hold_receipt_reserve import hold_receipt_reserve
from .reserve_budget import METRICS, SEEDS_PER_SPLIT


ACTION_CONTRACT = "receipt-retry-v1"
RETRY_ONLY = "retry_only"
SOURCES = [
    "https://developers.google.com/google-ads/api/docs/best-practices/error-types",
    "https://google.aip.dev/155",
    "https://arxiv.org/abs/2602.14257v2",
]


class RetryOnlyEnvironment(StressEnvironment):
    """Allow pending keys to be retried independently of new delivery."""

    def _delivery_action(self, current: RecoveryObservation, action: str) -> Action | None:
        if action == RETRY_ONLY:
            if current.paused or not current.pending_keys:
                return None
            self._retry_pending()
            return Action.WAIT
        return super()._delivery_action(current, action)


def retry_only(observation: Observation) -> Action | RecoveryAction | str:
    action = hold_receipt_reserve(observation)
    if action == Action.WAIT and observation.pending_keys and not observation.paused:
        return RETRY_ONLY
    return action


def run_split(split: str) -> list[dict]:
    results = []
    start = SPLIT_START[split]
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            baseline = evaluate_case(case, hold_receipt_reserve, policy_name="hold_receipt_reserve")
            candidate = evaluate_case(case, retry_only, policy_name="retry_only",
                                      environment_type=RetryOnlyEnvironment)
            differences = [
                {"observation": before["observation"], "baseline_action": before["action"],
                 "candidate_action": after["action"]}
                for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
                if before["action"] != after["action"]
            ]
            retry_ticks = {step["observation"]["tick"] for step in differences}
            results.append({
                "split": split, "scenario": scenario, "seed": seed, "budget": case.budget,
                "outage_window": baseline["outage_window"], "recovery_window": baseline["recovery_window"],
                **{row["policy"]: {key: row[key] for key in METRICS} for row in (baseline, candidate)},
                "action_differences": differences,
                "receipt_retries_at_changed_ticks": [
                    retry for retry in candidate["trace"]["settlement"]["retries"]
                    if retry["tick"] in retry_ticks
                ],
            })
    return results


def main() -> None:
    print(json.dumps({
        "iteration": 11,
        "outcome": "experiment",
        "summary": (
            "The retry-only action exercised pending keys without buying new delivery. "
            "Receipts still clear on the fixed schedule, leaving delivery and recovery scores unchanged."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "action_contract": ACTION_CONTRACT,
        "policy_kind": "deterministic_rules",
        "results": [row for split in SPLIT_START for row in run_split(split)],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
