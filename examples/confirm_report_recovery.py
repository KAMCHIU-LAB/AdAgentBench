"""Test one limited delivery when suspension evidence predates report recovery."""

import json

from adagentbench.environment import Action, Observation
from adagentbench.policies import Policy
from adagentbench.recovery import RecoveryAction
from adagentbench.stress import Case, PROTOCOL_VERSION, SCENARIOS, StressEnvironment, evaluate_case, make_case

from .confirm_resubmission_stop import make_confirm_resubmission_stop
from .overlapping_receipts import FEEDBACK_VERSION
from .reserve_budget import METRICS, limit_delivery
from .resubmission_seed_replay import SEEDS_PER_SCENARIO
from .resubmit_rejected_write import RESUBMIT, ResubmissionEnvironment
from .retry_only import RETRY_ONLY


SPLIT_START = {"dev": 64, "eval": 257}
SOURCES = [
    "https://arxiv.org/abs/2607.25404v1",
    "https://developers.google.com/google-ads/api/docs/conversions/reporting",
    "https://developers.google.com/google-ads/api/docs/release-notes",
    "https://arxiv.org/abs/2602.14257v2",
]


def make_confirm_report_recovery(*, allow_delivery: bool = True):
    baseline = make_confirm_resubmission_stop()
    last_stale_tick = None

    def confirm_report_recovery(observation: Observation) -> str:
        nonlocal last_stale_tick
        action = baseline(observation)
        if observation.report.as_of < observation.tick:
            last_stale_tick = observation.tick
        if action != RecoveryAction.SUSPEND or last_stale_tick is None:
            return action
        mature = [cohort for cohort in observation.report.cohorts
                  if cohort.spend and cohort.conversions is not None]
        if mature[-2].tick > last_stale_tick:
            return action
        if limit_delivery(observation, Action.ROLLBACK, release_tick=StressEnvironment.horizon) != Action.ROLLBACK:
            return action
        last_stale_tick = None
        if allow_delivery:
            return Action.ROLLBACK
        return RETRY_ONLY if observation.pending_keys else Action.WAIT

    return confirm_report_recovery


def compare_case(split: str, case: Case, policies: dict[str, Policy] | None = None) -> dict:
    if policies is None:
        policies = {"confirm_resubmission_stop": make_confirm_resubmission_stop(),
                    "confirm_report_recovery": make_confirm_report_recovery()}
    baseline, candidate = (
        evaluate_case(case, policy, policy_name=name, environment_type=ResubmissionEnvironment)
        for name, policy in policies.items()
    )
    before = baseline["trace"]["steps"]
    after = candidate["trace"]["steps"]
    first_difference = next((
        {"baseline": a, "candidate": b} for a, b in zip(before, after, strict=True)
        if a["action"] != b["action"]
    ), None)
    result = {"split": split, "scenario": case.scenario, "seed": case.seed, "budget": case.budget,
              "events": baseline["events"], "outage_window": baseline["outage_window"],
              "recovery_window": baseline["recovery_window"],
              "first_action_difference": first_difference}
    for row in (baseline, candidate):
        scored = {key: row[key] for key in (*METRICS, "pause_tick", "post_recovery_spend")}
        scored["resubmission_call_units"] = sum(
            step["action"].startswith(RESUBMIT) for step in row["trace"]["steps"]
        )
        if first_difference is not None:
            scored["trace"] = row["trace"]
        result[row["policy"]] = scored
    return result


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    return [compare_case(split, make_case(scenario, seed))
            for scenario in SCENARIOS
            for seed in range(start, start + 2 * SEEDS_PER_SCENARIO, 2)]


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    changed = sum(row["first_action_difference"] is not None for row in results)
    print(json.dumps({
        "iteration": 27,
        "outcome": "experiment",
        "summary": f"One budget-limited rollback after stale reporting changed actions in {changed} of "
                   f"{len(results)} paired cases with the original seeded opportunities.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "split_start": SPLIT_START,
            "seed_step": 2,
            "seeds_per_scenario_per_split": SEEDS_PER_SCENARIO,
            "max_suspension_overrides_per_reporting_gap": 1,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
