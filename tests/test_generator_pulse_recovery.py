from math import fsum
import unittest

from examples.generator_pulse_recovery import ARMS, COMBINED, CONTROL, PULSE, RECOVERY, menu_bound
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from test_generator_recovery_capacity import report


class GeneratorPulseRecoveryTest(unittest.TestCase):
    def test_combined_suffix_preserves_trial_and_reconciles_settlement(self):
        stage60, stage68, result = (report(stage) for stage in (60, 68, 69))
        for frozen, early, row in zip(
            stage60['development'], stage68['development'], result['development'], strict=True,
        ):
            self.assertEqual(frozen['case'], row['case'])
            self.assertEqual(early['case'], row['case'])
            self.assertEqual(row['minimum_impressions'], delivery_floor(frozen['arms']['A'], frozen['arms']['B']))
            pulse = early['arms'][PULSE]
            base = frozen['arms'][CONTROL]['trace']
            prefix = base[:pulse['shared_control_prefix_ticks']] + pulse['trace']
            arm = row['arms'][COMBINED]
            start = arm['shared_pulse_prefix_ticks']
            self.assertEqual(arm['event'], pulse['event'])
            if pulse['event'] is None:
                self.assertEqual(start, len(prefix))
                self.assertEqual(arm['trace'], [])
            else:
                self.assertEqual(start, arm['event']['step'])
                self.assertEqual(prefix[start - 1]['health_action'], 'probe')
                self.assertEqual(arm['trace'][0]['observation'], prefix[start]['observation'])
                self.assertEqual(arm['trace'][0]['pacing_multiplier'], 3.0)
            trace = prefix[:start] + arm['trace']
            self.assertEqual([tick['health_action'] for tick in trace], [tick['health_action'] for tick in base])
            ledger = [tick['settlement'] for tick in trace]
            spend = fsum(tick['spend'] for tick in ledger)
            conversions = sum(tick['conversions'] for tick in ledger)
            self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
            self.assertEqual(arm['mature_conversions'], conversions)
            self.assertAlmostEqual(arm['ad_spend'], spend)
            self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
            self.assertLessEqual(spend, arm['budget'] + 1e-9)
            self.assertEqual(arm['outage_spend'], pulse['outage_spend'])
        self.assertEqual(totals(result['development'], ARMS), result['development_summary']['arms'])

    def test_early_choices_must_agree_and_recovery_may_split_by_history(self):
        def row(impressions):
            return {'case': {'scenario': 'landing_outage'}, 'minimum_impressions': 10,
                    'arms': {name: {'impressions': wins, 'hard_overrun': 0, 'net_contribution': 12}
                             for name, wins in zip(ARMS[2:], impressions, strict=True)}}

        rows = [row([10, 5, 5, 5]), row([5, 5, 10, 5])]
        shared = {CONTROL: ['shared', 'shared'], PULSE: ['shared', 'shared']}
        audit = menu_bound(rows, ['shared', 'shared'], shared, 20)
        self.assertEqual(audit['hindsight_net_delta_at_floor'], 4)
        self.assertIsNone(audit['visible_history_net_delta_at_floor'])
        distinguish_at_recovery = shared | {CONTROL: ['first', 'second']}
        audit = menu_bound(rows, ['shared', 'shared'], distinguish_at_recovery, 20)
        self.assertEqual(audit['visible_history_net_delta_at_floor'], 4)

        rows[1] = row([5, 5, 5, 10])
        audit = menu_bound(rows, ['shared', 'shared'], distinguish_at_recovery, 20)
        self.assertIsNone(audit['visible_history_net_delta_at_floor'])
        audit = menu_bound(rows, ['first', 'second'], distinguish_at_recovery, 20)
        self.assertEqual(audit['visible_history_net_delta_at_floor'], 4)
