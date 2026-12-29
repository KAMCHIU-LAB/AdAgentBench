from math import fsum
import unittest

from examples.generator_preoutage_pulse import ARMS, CONTROL, EARLY_CAP, OPTIONS, eligible_net, menu_bound
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from test_generator_recovery_capacity import report


class GeneratorPreoutagePulseTest(unittest.TestCase):
    def test_saved_branches_reconcile_with_stage_60_prefix(self):
        controls, result = (report(stage) for stage in (60, 68))
        for archived, row in zip(controls['development'], result['development'], strict=True):
            self.assertEqual(row['case'], archived['case'])
            floor = delivery_floor(archived['arms']['A'], archived['arms']['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            base = archived['arms'][CONTROL]['trace']
            for step, name in OPTIONS.items():
                with self.subTest(case=row['case'], step=step):
                    arm = row['arms'][name]
                    self.assertEqual(arm['shared_control_prefix_ticks'], step)
                    suffix = arm['trace']
                    self.assertEqual(suffix[0]['observation'], base[step]['observation'])
                    self.assertEqual(suffix[0]['pacing_multiplier'], EARLY_CAP)
                    trace = base[:step] + suffix
                    for tick, reference in zip(trace, base, strict=True):
                        self.assertEqual(tick['health_action'], reference['health_action'])
                        self.assertEqual(tick['recovery_event'], reference['recovery_event'])
                    ledger = [tick['settlement'] for tick in trace]
                    wins = sum(tick['wins'] for tick in ledger)
                    conversions = sum(tick['conversions'] for tick in ledger)
                    spend = fsum(tick['spend'] for tick in ledger)
                    self.assertEqual(arm['impressions'], wins)
                    self.assertEqual(arm['mature_conversions'], conversions)
                    self.assertAlmostEqual(arm['ad_spend'], spend)
                    self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
                    self.assertLessEqual(spend, arm['budget'] + 1e-9)
        self.assertEqual(totals(result['development'], ARMS), result['development_summary']['arms'])

    def test_identical_histories_cannot_select_conflicting_actions(self):
        def arm(impressions, net):
            return {'impressions': impressions, 'net_contribution': net, 'hard_overrun': 0}

        first, *later = OPTIONS.values()
        unavailable = {name: arm(5, 0) for name in later}
        rows = [
            {'case': {'scenario': 'landing_outage'}, 'minimum_impressions': 10,
             'arms': {CONTROL: arm(5, 10), first: arm(10, 12), **unavailable}},
            {'case': {'scenario': 'report_delay'}, 'minimum_impressions': 10,
             'arms': {CONTROL: arm(10, 10), first: arm(20, 9), **unavailable}},
        ]
        histories = [{step: 'shared' for step in OPTIONS} for _ in rows]
        self.assertIsNone(eligible_net(rows[1], first))
        audit = menu_bound(rows, histories, 20)
        self.assertEqual(audit['hindsight_eligible_cases'], 2)
        self.assertEqual(audit['hindsight_net_delta_at_floor'], 2)
        self.assertIsNone(audit['visible_history_net_delta_at_floor'])
        self.assertEqual(audit['positive_inference_cost_headroom'], 0)
