import unittest
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

from adagentbench.delivery import analyze

FIXTURE = Path(__file__).resolve().parents[1] / "examples/delivery_fixture.csv"


def run(path, *, source="synthetic", as_of=date(2026, 12, 20)):
    return analyze(path, source=source, as_of=as_of, currency="CNY", maturity_days=30)


def run_csv(text):
    source = Mock(spec=Path)
    source.open.return_value = StringIO(text)
    return run(source)


class DeliveryTest(unittest.TestCase):
    def test_reconciles_units_with_no_delivery_and_unprofitable_volume(self):
        report = run(FIXTURE)
        self.assertFalse(report["causal_effect_verified"])
        control, treatment = (report["arms"][key] for key in ("control", "treatment"))
        self.assertEqual(control["assigned_units"], 3)
        self.assertEqual(control["units_with_delivery"], 2)
        self.assertEqual(control["delivery_rate_per_assigned_unit"], 0.666667)
        self.assertEqual((control["impressions"], treatment["impressions"]), (5, 8))
        self.assertEqual(
            (control["net_contribution_cents"], treatment["net_contribution_cents"]),
            (465, -190),
        )
        deltas = report["treatment_minus_control_per_assigned_unit"]
        self.assertEqual(deltas["impressions"]["difference"], 1)
        self.assertEqual(deltas["net_contribution_cents"]["difference"], -218.333333)
        lo, hi = deltas["net_contribution_cents"]["normal_95pct_interval"]
        self.assertLess(lo, hi)

    def test_marks_historical_as_unverified_and_refuses_immature_rows(self):
        self.assertEqual(run(FIXTURE, source="historical")["source"], "historical")
        with self.assertRaisesRegex(ValueError, "immature"):
            run(FIXTURE, as_of=date(2026, 11, 30))

    def test_rejects_duplicate_units_bad_amounts_and_incomplete_comparison(self):
        source = FIXTURE.read_text(encoding="utf-8")
        changes = (
            (
                source.replace("treatment-01,treatment", "control-01,treatment"),
                "duplicate",
            ),
            (source.replace(",220,900,", ",22.0,900,"), "nonnegative integer"),
            (source.replace(",220,900,0,", ",220,900,901,"), "refunds exceed"),
            ("\n".join(source.splitlines()[:4]), "both control and treatment"),
            (source.replace("unit_id,arm", "unit_id,unit_id"), "header"),
            (source.replace(",0,420\n", ",0\n"), "column count"),
        )
        for data, error in changes:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                run_csv(data)

    def test_single_unit_per_arm_has_no_normal_interval(self):
        header, control, _, _, treatment, *_ = FIXTURE.read_text(
            encoding="utf-8"
        ).splitlines()
        report = run_csv(f"{header}\n{control}\n{treatment}")
        self.assertIsNone(
            report["treatment_minus_control_per_assigned_unit"][
                "net_contribution_cents"
            ]["normal_95pct_interval"]
        )


if __name__ == "__main__":
    unittest.main()
