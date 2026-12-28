"""Audit when resubmitted delivery becomes visible as suspension evidence."""

import json

from adagentbench.recovery import RecoveryAction
from adagentbench.stress import PROTOCOL_VERSION, SCENARIOS, SPLIT_START, evaluate_case, make_case

from .confirm_resubmission_stop import make_confirm_resubmission_stop
from .overlapping_receipts import FEEDBACK_VERSION
from .reserve_budget import METRICS, SEEDS_PER_SPLIT
from .resubmit_rejected_write import RESUBMIT, ResubmissionEnvironment, make_resubmit_rejected_write


SOURCES = [
    "https://arxiv.org/abs/2607.25404v1",
    "https://arxiv.org/abs/2602.14257v2",
    "https://developers.google.com/google-ads/api/docs/conversions/reporting",
    "https://developers.google.com/google-ads/api/docs/release-notes",
]
POLICY_FACTORIES = {
    "resubmit_rejected_write": make_resubmit_rejected_write,
    "confirm_resubmission_stop": make_confirm_resubmission_stop,
}


def audit_resubmissions(trace: dict) -> list[dict]:
    settlement = trace["settlement"]
    charges = {charge["key"]: charge for charge in settlement["charges"]}
    settled_cohorts = {row["tick"]: row for row in settlement["report"]["cohorts"]}
    attempts = []
    for index, step in enumerate(trace["steps"]):
        if not step["action"].startswith(RESUBMIT):
            continue
        key = step["action"].removeprefix(RESUBMIT)
        tick = step["observation"]["tick"]
        charge = charges.get(key)
        accepted = charge is not None and charge["tick"] == tick
        observations = []
        for later in trace["steps"][index + 1:]:
            observation = later["observation"]
            report = observation["report"]
            funded = [cohort for cohort in report["cohorts"] if cohort["spend"]]
            observations.append({
                "tick": observation["tick"],
                "report_as_of": report["as_of"],
                "action": later["action"],
                "resubmission_cohort": next((row for row in funded if row["tick"] == tick), None),
                "latest_two_mature": [row for row in funded if row["conversions"] is not None][-2:],
            })
        first_mature_tick = None
        zero_pair_ticks = []
        supported_suspension_ticks = []
        if accepted:
            for snapshot in observations:
                cohort = snapshot["resubmission_cohort"]
                if first_mature_tick is None and cohort and cohort["conversions"] is not None:
                    first_mature_tick = snapshot["tick"]
                pair = snapshot["latest_two_mature"]
                if [row["conversions"] for row in pair] == [0, 0] and any(row["tick"] == tick for row in pair):
                    zero_pair_ticks.append(snapshot["tick"])
                    if snapshot["action"] == RecoveryAction.SUSPEND:
                        supported_suspension_ticks.append(snapshot["tick"])
        attempts.append({
            "submission": step,
            "charge": charge if accepted else None,
            "settled_cohort": settled_cohorts[tick] if accepted else None,
            "first_mature_tick": first_mature_tick,
            "zero_pair_ticks": zero_pair_ticks,
            "supported_suspension_ticks": supported_suspension_ticks,
            "later_observations": observations,
        })
    return attempts


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    results = []
    for scenario in SCENARIOS:
        for seed in range(start, start + 2 * SEEDS_PER_SPLIT, 2):
            case = make_case(scenario, seed)
            pair = {"split": split, "scenario": scenario, "seed": seed, "budget": case.budget}
            for name, factory in POLICY_FACTORIES.items():
                row = evaluate_case(case, factory(), policy_name=name, environment_type=ResubmissionEnvironment)
                pair[name] = {
                    **{metric: row[metric] for metric in METRICS},
                    "pause_tick": row["pause_tick"],
                    "resubmissions": audit_resubmissions(row["trace"]),
                }
            results.append(pair)
    return results


def coverage(rows: list[dict], policy: str) -> dict:
    attempts = [attempt for row in rows for attempt in row[policy]["resubmissions"]]
    return {
        "episodes": len(rows),
        "resubmission_attempts": len(attempts),
        "charged_resubmissions": sum(attempt["charge"] is not None for attempt in attempts),
        "visible_mature_resubmissions": sum(attempt["first_mature_tick"] is not None for attempt in attempts),
        "resubmissions_in_visible_zero_pairs": sum(bool(attempt["zero_pair_ticks"]) for attempt in attempts),
        "resubmissions_supporting_suspension": sum(bool(attempt["supported_suspension_ticks"]) for attempt in attempts),
    }


def main() -> None:
    splits = {split: run_split(split) for split in SPLIT_START}
    counts = {split: {name: coverage(rows, name) for name in POLICY_FACTORIES}
              for split, rows in splits.items()}
    baseline = [policies["resubmit_rejected_write"] for policies in counts.values()]
    zero_pairs = sum(row["resubmissions_in_visible_zero_pairs"] for row in baseline)
    suspensions = sum(row["resubmissions_supporting_suspension"] for row in baseline)
    print(json.dumps({
        "iteration": 24,
        "outcome": "experiment",
        "summary": (
            f"Resubmitted cohorts entered visible mature zero pairs in {zero_pairs} baseline cases. "
            f"{suspensions} supported an actual baseline suspension across both public splits."
        ),
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "evidence_contract": "resubmission-evidence-v1",
        "coverage": counts,
        "results": [row for rows in splits.values() for row in rows],
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
