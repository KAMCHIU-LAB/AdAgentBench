"""Replay paired synthetic incidents and summarize stress-v1 outcomes."""

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from random import Random

from .environment import _Events, Action
from .evaluation import _evaluate
from .policies import Policy, maturity
from .recovery import RecoveryAction, RecoveryEnvironment, _window_metrics, recovery


PROTOCOL_VERSION = "stress-v1"
SCENARIOS = (
    "healthy", "landing_failure", "reporting_gap", "conversion_delay", "retry_timeout",
    "compound_failure",
)
BUDGETS = (900, 1600, 3000)
SPLIT_START = {"dev": 32, "eval": 33}
BOOTSTRAP_DRAWS = 2000
POLICIES = (maturity, recovery)


class StressEnvironment(RecoveryEnvironment):
    horizon = 12


@dataclass(frozen=True, slots=True)
class Case:
    scenario: str
    seed: int
    budget: int
    events: _Events
    outage: range | None

    def environment(self, environment_type: type[StressEnvironment] = StressEnvironment) -> StressEnvironment:
        return environment_type(self.scenario, self.seed, budget=self.budget, _events=self.events)


def make_case(scenario: str, seed: int) -> Case:
    if scenario not in SCENARIOS or seed < min(SPLIT_START.values()):
        raise ValueError("expected a stress scenario and a seed of at least 32")
    budget = BUDGETS[((seed - 32) // 2) % len(BUDGETS)]
    # Isolate incident draws from the market RNG and all policy decisions.
    rng = Random(f"{PROTOCOL_VERSION}:{scenario}:{seed}")
    start = rng.randint(2, 5)
    stop = start + rng.randint(2, 4)
    window = range(start, stop)
    events = _Events()
    outage = window
    if scenario == "healthy":
        outage = None
    elif scenario == "landing_failure":
        events = _Events(landing=window)
    elif scenario == "reporting_gap":
        events = _Events(reporting=window)
    elif scenario == "conversion_delay":
        events = _Events(conversion=window, maturity_age=rng.randint(3, 6))
    elif scenario == "retry_timeout":
        age = rng.randint(2, 5)
        events = _Events(receipt_tick=start, receipt_age=age)
        outage = range(start, start + age)
    elif scenario == "compound_failure":
        report_start = start + rng.randint(0, 1)
        events = _Events(
            landing=window,
            reporting=range(report_start, report_start + rng.randint(2, 4)),
            conversion=range(stop - 1, stop + 1),
            maturity_age=rng.randint(3, 6),
            receipt_tick=stop - 1,
            receipt_age=rng.randint(2, 5),
        )
    return Case(scenario, seed, budget, events, outage)


def _bounds(window: range) -> list[int] | None:
    return [window.start, window.stop] if window else None


def evaluate_case(
    case: Case, policy: Policy, *, policy_name: str, environment_type: type[StressEnvironment] = StressEnvironment,
) -> dict:
    def make_environment() -> StressEnvironment:
        return case.environment(environment_type)

    env = make_environment()
    row = _evaluate(case.scenario, case.seed, policy, policy_name, env, make_environment,
                    stop_actions=(Action.PAUSE, RecoveryAction.SUSPEND))
    row.update(_window_metrics(env, case.outage))
    events = case.events
    row["events"] = {
        "landing_failure": _bounds(events.landing),
        "reporting_gap": _bounds(events.reporting),
        "conversion_delay": _bounds(events.conversion),
        "delayed_maturity_age": events.maturity_age if events.conversion else None,
        "receipt_tick": events.receipt_tick,
        "receipt_age": events.receipt_age if events.receipt_tick is not None else None,
    }
    window = row["recovery_window"]
    row["post_recovery_spend"] = sum(
        charge["cost"] for charge in row["trace"]["settlement"]["charges"]
        if window is not None and window[0] <= charge["tick"] < window[1]
    )
    return row


def _rate(count: int, denominator: int) -> dict:
    return {"count": count, "denominator": denominator, "rate": count / denominator if denominator else None}


def _policy_summary(rows: list[dict]) -> dict:
    totals = {field: sum(row[field] for row in rows) for field in (
        "spend", "mature_conversions", "outage_spend", "post_recovery_spend",
        "post_recovery_conversions", "retry_attempts", "duplicate_charges", "invalid_actions",
    )}
    conversions = totals["mature_conversions"]
    applicable = [row for row in rows if row["recovery_window"] is not None]
    delays = [row["recovery_delay"] for row in applicable if row["recovery_delay"] is not None]
    return {
        **totals,
        "cpa": totals["spend"] / conversions if conversions else None,
        "recovery_delay": {"observed": len(delays), "eligible": len(applicable),
                           "mean_ticks": sum(delays) / len(delays) if delays else None},
        "failure_rates": {
            "zero_mature_conversions": _rate(sum(row["mature_conversions"] == 0 for row in rows), len(rows)),
            "false_stops": _rate(sum(row["false_stops"] for row in rows), sum(row["pauses"] for row in rows)),
            "zero_post_recovery_conversions": _rate(
                sum(row["post_recovery_conversions"] == 0 for row in applicable), len(applicable)),
            "no_recovery_delivery": _rate(len(applicable) - len(delays), len(applicable)),
            "duplicate_charges": _rate(totals["duplicate_charges"], sum(row["charge_count"] for row in rows)),
            "invalid_actions": _rate(totals["invalid_actions"], sum(len(row["trace"]["steps"]) for row in rows)),
        },
    }


def _paired_summary(scenario: str, pairs: list[tuple[dict, dict]]) -> dict:
    fields = ["spend", "mature_conversions", "false_stops"]
    if pairs[0][0]["recovery_window"] is not None:
        fields.extend(("outage_spend", "post_recovery_spend", "post_recovery_conversions"))
    strata = defaultdict(list)
    for index, (baseline, _) in enumerate(pairs):
        strata[baseline["budget"]].append(index)
    rng = Random(f"{PROTOCOL_VERSION}:bootstrap:{scenario}")
    samples = [
        [rng.choice(indices) for indices in strata.values() for _ in indices]
        for _ in range(BOOTSTRAP_DRAWS)
    ]
    output = {}
    for field in fields:
        differences = [candidate[field] - baseline[field] for baseline, candidate in pairs]
        means = sorted(sum(differences[index] for index in sample) / len(pairs) for sample in samples)
        output[field] = {
            "mean_delta": sum(differences) / len(pairs),
            "percentile_95": [means[BOOTSTRAP_DRAWS // 40], means[BOOTSTRAP_DRAWS * 39 // 40 - 1]],
        }
    return output


def run(split: str, seeds: int) -> dict:
    if seeds < 1:
        raise ValueError("seeds must be positive")
    seed_ids = range(SPLIT_START[split], SPLIT_START[split] + 2 * seeds, 2)
    results = []
    summaries = {}
    for scenario in SCENARIOS:
        pairs = []
        for seed in seed_ids:
            case = make_case(scenario, seed)
            baseline, candidate = (evaluate_case(case, policy, policy_name=policy.__name__) for policy in POLICIES)
            pairs.append((baseline, candidate))
            results.extend((baseline, candidate))
        summaries[scenario] = {
            "pairs": len(pairs),
            "policies": {policy.__name__: _policy_summary([pair[index] for pair in pairs])
                         for index, policy in enumerate(POLICIES)},
            "paired_deltas": _paired_summary(scenario, pairs),
        }
    return {
        "protocol_version": PROTOCOL_VERSION,
        "policy_kind": "deterministic_rules",
        "split": split,
        "seed_ids": list(seed_ids),
        "horizon": StressEnvironment.horizon,
        "budget_tiers": list(BUDGETS),
        "uncertainty": {"method": "paired_budget_stratified_percentile_bootstrap", "draws": BOOTSTRAP_DRAWS,
                        "delta": "recovery_minus_maturity", "unit": "episode_pair"},
        "summary": summaries,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the report as JSON (default)")
    parser.add_argument("--split", choices=SPLIT_START, default="eval")
    parser.add_argument("--seeds", type=int, default=16, help="number of seeds per scenario")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    print(json.dumps(run(args.split, args.seeds), allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
