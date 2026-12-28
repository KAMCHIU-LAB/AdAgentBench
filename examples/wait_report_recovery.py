"""Compare limited delivery with waiting on the same report recovery evidence."""

import json

from adagentbench.stress import PROTOCOL_VERSION, make_case

from .confirm_report_recovery import compare_case, make_confirm_report_recovery
from .overlapping_receipts import FEEDBACK_VERSION
from .prolonged_landing_failure import prolong_landing
from .resubmission_seed_replay import SEEDS_PER_SCENARIO


SPLIT_START = {"dev": 64, "eval": 641}
SOURCES = [
    "https://resilience4j.readme.io/docs/retry",
    "https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0",
    "https://developers.google.com/google-ads/api/docs/best-practices/error-types",
    "https://doi.org/10.6028/NIST.AI.800-2.ipd",
]


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    results = []
    for seed in range(start, start + 2 * SEEDS_PER_SCENARIO, 2):
        compound = make_case("compound_failure", seed)
        for variant, case in (
            ("reporting_gap", make_case("reporting_gap", seed)),
            ("original", compound),
            ("prolonged_landing", prolong_landing(compound)),
        ):
            policies = {
                "confirm_report_recovery": make_confirm_report_recovery(),
                "wait_for_report_recovery": make_confirm_report_recovery(allow_delivery=False),
            }
            results.append({"variant": variant, **compare_case(split, case, policies)})
    return results


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    changed = sum(row["first_action_difference"] is not None for row in results)
    print(json.dumps({
        "iteration": 29,
        "outcome": "experiment",
        "summary": f"Waiting with receipt retries in place of limited delivery changed {changed} of "
                   f"{len(results)} paired trajectories at the same report recovery gate.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "split_start": SPLIT_START,
            "seed_step": 2,
            "seeds_per_scenario_per_split": SEEDS_PER_SCENARIO,
            "prolonged_fixture": "prolonged-landing-v1",
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
