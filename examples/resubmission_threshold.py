"""Replay controlled mature-zero evidence on either side of the suspension gate."""

import json
from dataclasses import replace

from adagentbench.stress import BUDGETS, PROTOCOL_VERSION, SPLIT_START, evaluate_case, make_case

from .audit_resubmission_evidence import POLICY_FACTORIES, audit_resubmissions
from .guard_sparse_stops import MIN_ZERO_SPEND
from .overlapping_receipts import FEEDBACK_VERSION
from .resubmit_rejected_write import ResubmissionEnvironment


FIXTURE_VERSION = "resubmission-threshold-v1"
REJECTED_TICK = 2
REJECTED_KEY = f"{REJECTED_TICK}:0"
ZERO_CONVERSION_TICK = 4
RECEIPT_AGES = (2, 3)
SOURCES = [
    "https://arxiv.org/abs/2604.06111v2",
    "https://arxiv.org/abs/2602.14257v2",
    "https://developers.google.com/google-ads/api/docs/conversions/reporting",
    "https://developers.google.com/google-ads/api/docs/release-notes",
]


class ThresholdEnvironment(ResubmissionEnvironment):
    """Keep seeded costs and prescribe the conversion outcomes of a constructed case."""

    def __init__(self, scenario, seed, *, budget, _events):
        super().__init__(scenario, seed, budget=budget, _events=_events)
        self._market = tuple(
            tuple(replace(opportunity, converts=opportunity.key != REJECTED_KEY and
                          opportunity.tick != ZERO_CONVERSION_TICK) for opportunity in batch)
            for batch in self._market
        )


def run_split(split: str) -> list[dict]:
    results = []
    for index, _ in enumerate(BUDGETS):
        original = make_case("retry_timeout", SPLIT_START[split] + 2 * index)
        for age in RECEIPT_AGES:
            events = replace(original.events, receipt_tick=REJECTED_TICK, receipt_age=age)
            case = replace(original, events=events, outage=range(REJECTED_TICK, REJECTED_TICK + age))
            pair = {"split": split, "scenario": case.scenario, "seed": case.seed,
                    "budget": case.budget, "receipt_age": age}
            for name, factory in POLICY_FACTORIES.items():
                row = evaluate_case(case, factory(), policy_name=name, environment_type=ThresholdEnvironment)
                pair[name] = {**row, "resubmissions": audit_resubmissions(row["trace"])}
            results.append(pair)
    return results


def main() -> None:
    results = [row for split in SPLIT_START for row in run_split(split)]
    print(json.dumps({
        "iteration": 25,
        "outcome": "experiment",
        "summary": "Controlled receipt timing exercises both sides of the mature-zero spend gate. "
                   "Three budget tiers expose cases where the second funded cohort is absent.",
        "sources": SOURCES,
        "protocol_version": PROTOCOL_VERSION,
        "feedback_version": FEEDBACK_VERSION,
        "action_contract": "write-resubmission-v1",
        "policy_kind": "deterministic_rules",
        "configuration": {
            "fixture_version": FIXTURE_VERSION,
            "receipt_ages": RECEIPT_AGES,
            "rejected_key": REJECTED_KEY,
            "zero_conversion_tick": ZERO_CONVERSION_TICK,
            "other_opportunities_convert": True,
            "min_zero_spend_cents": MIN_ZERO_SPEND,
        },
        "results": results,
    }, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
