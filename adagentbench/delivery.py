"""Audit mature, paired-arm delivery exports without accessing an ad account."""

import argparse
import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path
from statistics import variance

from .economics import business_metrics, ratio

ARMS = ("control", "treatment")
MEASURES = (
    "impressions",
    "conversions",
    "spend_cents",
    "revenue_cents",
    "refund_cents",
    "direct_cost_cents",
)
IDENTIFIERS = ("unit_id", "arm", "assigned_date")


def analyze(path, *, source, currency, as_of, maturity_days):
    """Treat every assignment unit as eligible for the intent-to-treat comparison."""
    if source not in ("synthetic", "historical"):
        raise ValueError("source must be synthetic or historical")
    if (
        len(currency) != 3
        or not currency.isascii()
        or not currency.isalpha()
        or not currency.isupper()
    ):
        raise ValueError("currency must be an uppercase three-letter code")
    if not 1 <= maturity_days <= 365:
        raise ValueError("maturity days must be between 1 and 365")
    cutoff = as_of - timedelta(days=maturity_days)
    units = set()
    rows = {arm: [] for arm in ARMS}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        expected = set(IDENTIFIERS + MEASURES)
        if (
            reader.fieldnames is None
            or set(reader.fieldnames) != expected
            or len(reader.fieldnames) != len(expected)
        ):
            raise ValueError("CSV header must contain exactly the documented fields")
        for record in reader:
            line = reader.line_num
            if None in record or None in record.values():
                raise ValueError(f"line {line}: invalid column count")
            unit = record["unit_id"].strip()
            arm = record["arm"]
            if not unit or unit in units:
                raise ValueError(f"line {line}: missing or duplicate assignment unit")
            if arm not in ARMS:
                raise ValueError(f"line {line}: invalid arm")
            try:
                assigned = date.fromisoformat(record["assigned_date"])
                if assigned.isoformat() != record["assigned_date"]:
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"line {line}: assigned_date must be YYYY-MM-DD"
                ) from None
            if assigned > cutoff:
                raise ValueError(
                    f"line {line}: assignment has an immature outcome window"
                )
            values = {}
            for key in MEASURES:
                raw = record[key]
                if not raw.isascii() or not raw.isdecimal():
                    raise ValueError(
                        f"line {line}: {key} must be a nonnegative integer"
                    )
                values[key] = int(raw)
            if values["refund_cents"] > values["revenue_cents"]:
                raise ValueError(
                    f"line {line}: refunds exceed the same unit's gross revenue"
                )
            values["net_contribution_cents"] = (
                values["revenue_cents"]
                - values["refund_cents"]
                - values["direct_cost_cents"]
                - values["spend_cents"]
            )
            units.add(unit)
            rows[arm].append(values)
    if any(not rows[arm] for arm in ARMS):
        raise ValueError("both control and treatment must have assignment units")

    summaries = {}
    for arm, records in rows.items():
        totals = {key: sum(entry[key] for entry in records) for key in MEASURES}
        eligible = len(records)
        reached = sum(entry["impressions"] > 0 for entry in records)
        summaries[arm] = {
            "assigned_units": eligible,
            "units_with_delivery": reached,
            "delivery_rate_per_assigned_unit": ratio(reached, eligible),
            **totals,
            **business_metrics(
                *(
                    totals[field]
                    for field in (
                        "spend_cents",
                        "revenue_cents",
                        "refund_cents",
                        "direct_cost_cents",
                        "conversions",
                    )
                )
            ),
        }

    deltas = {}
    for key in (*MEASURES, "net_contribution_cents"):
        control, treatment = ([row[key] for row in rows[arm]] for arm in ARMS)
        delta = sum(treatment) / len(treatment) - sum(control) / len(control)
        interval = None
        if len(control) >= 2 and len(treatment) >= 2:
            width = 1.96 * math.sqrt(
                variance(control) / len(control) + variance(treatment) / len(treatment)
            )
            interval = [round(delta - width, 6), round(delta + width, 6)]
        deltas[key] = {"difference": round(delta, 6), "normal_95pct_interval": interval}
    return {
        "schema": "adagentbench.delivery.v1",
        "source": source,
        "currency": currency,
        "as_of": as_of.isoformat(),
        "maturity_days": maturity_days,
        "causal_effect_verified": False,
        "interval_assumption": "independent assignment units; normal approximation",
        "arms": summaries,
        "treatment_minus_control_per_assigned_unit": deltas,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--source", required=True, choices=("synthetic", "historical"))
    parser.add_argument("--currency", required=True)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--maturity-days", required=True, type=int)
    parser.add_argument("--json", action="store_true", help="emit JSON (the default)")
    args = parser.parse_args()
    try:
        report = analyze(
            args.input,
            source=args.source,
            currency=args.currency,
            as_of=args.as_of,
            maturity_days=args.maturity_days,
        )
    except (ValueError, OverflowError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
