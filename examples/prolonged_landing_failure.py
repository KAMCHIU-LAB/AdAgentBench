"""Measure rollback cost when the landing outage continues after reporting recovers."""

import json
from dataclasses import replace

from adagentbench.stress import Case, PROTOCOL_VERSION, StressEnvironment, make_case

from .confirm_report_recovery import compare_case
from .overlapping_receipts import FEEDBACK_VERSION
from .resubmission_seed_replay import SEEDS_PER_SCENARIO


SPLIT_START = {"dev": 64, "eval": 449}
REPORT_RECOVERY_MARGIN = 3
SOURCES = [
    "https://resilience4j.readme.io/docs/circuitbreaker",
    "https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0",
    "https://developers.google.com/google-ads/api/docs/conversions/reporting",
    "https://arxiv.org/abs/2602.14257v2",
]


def prolong_landing(case: Case) -> Case:
    events = case.events
    stop = max(events.landing.stop, min(
        events.reporting.stop + REPORT_RECOVERY_MARGIN, StressEnvironment.horizon - 1,
    ))
    landing = range(events.landing.start, stop)
    return replace(case, events=replace(events, landing=landing), outage=landing)


def run_split(split: str) -> list[dict]:
    start = SPLIT_START[split]
    results = []
    for seed in range(start, start + 2 * SEEDS_PER_SCENARIO, 2):
        case = make_case("compound_failure", seed)
        for variant, fixture in (("original", case), ("prolonged_landing", prolong_landing(case))):
            results.append({"variant": variant, **compare_case(split, fixture)})
    return results


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    prolonged = [row for row in results if row["variant"] == "prolonged_landing"]
    additional_spend = sum(
        row["confirm_report_recovery"]["outage_spend"] - row["confirm_resubmission_stop"]["outage_spend"]
        for row in prolonged
    )
    print(json.dumps({
        "iteration": 28,
        "outcome": "experiment",
        "summary": f"The prolonged landing outage changed the net outage spend of the reporting "
                   f"recovery rule by {additional_spend:+d} cents across {len(prolonged)} pairs.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "fixture_version": "prolonged-landing-v1",
            "split_start": SPLIT_START,
            "seed_step": 2,
            "seeds_per_scenario_per_split": SEEDS_PER_SCENARIO,
            "post_reporting_landing_outage_ticks": REPORT_RECOVERY_MARGIN,
            "minimum_recovery_window_ticks": 1,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
