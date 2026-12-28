"""Run the frozen bid guard and a fixed bid calibrated on development spend."""

import json

from adagentbench.economics import evaluate, value_bid

MEASURES = ("impressions", "conversions", "spend_cents", "net_contribution_cents")


def volume_guard(observation):
    reserve = observation.requests_left * 45
    ceiling = 220 if observation.remaining_budget_cents >= reserve else 115
    return min(
        observation.remaining_budget_cents, ceiling, max(105, value_bid(observation))
    )


def fixed_133(_):
    return 133


def comparison(split):
    guard = evaluate(split, 24, volume_guard)
    matched = evaluate(split, 24, fixed_133)
    result = {}
    for scope in ("summary", "by_scenario", "by_budget_cents"):
        groups = {"all": guard[scope]} if scope == "summary" else guard[scope]
        for name, group in groups.items():
            reference = matched[scope] if scope == "summary" else matched[scope][name]
            totals = {
                "volume_guard": group["totals"]["candidate"],
                "fixed_115": group["totals"]["fixed_115"],
                "fixed_133": reference["totals"]["candidate"],
            }
            result[name] = {
                policy: {metric: row[metric] for metric in MEASURES}
                for policy, row in totals.items()
            }
            result[name]["delivery_floor_pass_vs_fixed_115"] = (
                100 * totals["volume_guard"]["impressions"]
                >= 98 * totals["fixed_115"]["impressions"]
            )
    return result


def main():
    dev = comparison("dev")
    evaluation = comparison("eval")
    print(
        json.dumps(
            {
                "schema": "adagentbench.volume-guard-experiment.v1",
                "source": "synthetic",
                "minimum_delivery_ratio_vs_fixed_115": 0.98,
                "admitted": all(
                    row["delivery_floor_pass_vs_fixed_115"]
                    for row in evaluation.values()
                ),
                "dev": dev,
                "eval": evaluation,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
