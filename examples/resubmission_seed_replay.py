"""Replay existing resubmission policies on new public stress-v1 seeds."""

import json

from adagentbench.stress import BOOTSTRAP_DRAWS, PROTOCOL_VERSION, _paired_summary, _policy_summary
from adagentbench.stress import evaluate_case, make_case

from .audit_resubmission_evidence import POLICY_FACTORIES, audit_resubmissions, coverage
from .overlapping_receipts import FEEDBACK_VERSION
from .reserve_budget import METRICS
from .resubmit_rejected_write import ResubmissionEnvironment


SCENARIOS = ("retry_timeout", "compound_failure")
SPLIT_START = {"dev": 64, "eval": 65}
SEEDS_PER_SCENARIO = 96
SOURCES = [
    "https://doi.org/10.6028/NIST.AI.800-2.ipd",
    "https://adsbench.ai/methodology/",
    "https://arxiv.org/abs/2602.14257v2",
]


def replay_group(scenario: str, split: str) -> tuple[list[dict], dict]:
    start = SPLIT_START[split]
    results = []
    scored_pairs = []
    for seed in range(start, start + 2 * SEEDS_PER_SCENARIO, 2):
        case = make_case(scenario, seed)
        pair = {"split": split, "scenario": scenario, "seed": seed, "budget": case.budget}
        baseline, candidate = (
            evaluate_case(case, factory(), policy_name=name, environment_type=ResubmissionEnvironment)
            for name, factory in POLICY_FACTORIES.items()
        )
        scored_pairs.append((baseline, candidate))
        first_difference = next((
            {"baseline": before, "candidate": after}
            for before, after in zip(baseline["trace"]["steps"], candidate["trace"]["steps"], strict=True)
            if before["action"] != after["action"]
        ), None)
        pair["first_action_difference"] = first_difference
        for row in (baseline, candidate):
            attempts = audit_resubmissions(row["trace"])
            for attempt in attempts:
                attempt["zero_pair_evidence"] = [
                    snapshot for snapshot in attempt.pop("later_observations")
                    if snapshot["tick"] in attempt["zero_pair_ticks"]
                ]
            pair[row["policy"]] = {
                **{field: row[field] for field in (*METRICS, "pause_tick", "post_recovery_spend")},
                "resubmissions": attempts,
            }
            if first_difference is not None:
                pair[row["policy"]]["trace"] = row["trace"]
        results.append(pair)
    summary = {
        "pairs": len(results),
        "action_differences": sum(row["first_action_difference"] is not None for row in results),
        "policies": {
            name: {**_policy_summary([pair[index] for pair in scored_pairs]), "coverage": coverage(results, name)}
            for index, name in enumerate(POLICY_FACTORIES)
        },
        "paired_deltas": _paired_summary(scenario, scored_pairs),
    }
    return results, summary


def main() -> None:
    results = []
    summary = {}
    for split in SPLIT_START:
        summary[split] = {}
        for scenario in SCENARIOS:
            rows, summary[split][scenario] = replay_group(scenario, split)
            results.extend(rows)
    action_differences = sum(group["action_differences"] for groups in summary.values() for group in groups.values())
    print(json.dumps({
        "iteration": 26,
        "outcome": "experiment",
        "summary": f"The original resubmission policies diverged in {action_differences} of {len(results)} "
                   "paired cases with unmodified seeded conversion opportunities.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "scenarios": SCENARIOS,
            "split_start": SPLIT_START,
            "seed_step": 2,
            "seeds_per_scenario_per_split": SEEDS_PER_SCENARIO,
            "uncertainty": {
                "method": "paired_budget_stratified_percentile_bootstrap",
                "draws": BOOTSTRAP_DRAWS,
                "delta": "confirm_resubmission_stop_minus_resubmit_rejected_write",
            },
        },
        "group_summary": summary,
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
