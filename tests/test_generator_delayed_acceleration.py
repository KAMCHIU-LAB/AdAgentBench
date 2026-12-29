from math import fsum
import unittest

from examples.generator_delayed_acceleration import CHECKPOINTS, DELAYED, FIXED, history_bound
from examples.generator_recovery_pacing import delivery_floor, fits_gate
from test_generator_recovery_capacity import report


class GeneratorDelayedAccelerationTest(unittest.TestCase):
    def test_waiting_can_split_cases_only_when_visible_histories_diverge(self):
        switches = {0: [10, 1], 1: [9, None]}
        reserves = [None, 8]

        net, groups = history_bound([('same', 'left'), ('same', 'right')], switches, reserves, (0, 1))
        self.assertEqual(net, 17)
        self.assertEqual(groups[0], [{'case_indices': [0, 1], 'switch_net_at_floor': 11,
                                      'wait_net_at_floor': 17}])

        net, groups = history_bound([('same', 'same'), ('same', 'same')], switches, reserves, (0, 1))
        self.assertEqual(net, 11)
        self.assertIsNone(groups[0][0]['wait_net_at_floor'])

    def test_archived_arms_share_causal_prefix_and_reconcile_gate(self):
        stage52, phase, current = (report(stage) for stage in (52, 54, 57))
        scores = current['development_summary']
        base = phase['development_summary']['arms'][scores['strongest_frozen_control']]['net_contribution']
        self.assertEqual(current['decision_steps'], list(CHECKPOINTS))
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
        for step, name in DELAYED.items():
            outcomes = []
            passes = 0
            for original, prior, row in zip(stage52['development'], phase['development'],
                                            current['development'], strict=True):
                self.assertEqual(original['case'], row['case'])
                self.assertEqual(prior['case'], row['case'])
                floor = delivery_floor(original['arms']['A'], original['arms']['B'])
                self.assertEqual(row['minimum_impressions'], floor)
                arm = row['arms'][name]
                outcomes.append(arm['net_contribution'])
                passes += fits_gate(arm, floor)
                self.assertEqual(arm['shared_control_prefix_ticks'], step)
                control = prior['arms'][FIXED]['trace']
                self.assertEqual(arm['trace'][0]['observation'], control[step]['observation'])
                ticks = control[:step] + arm['trace']
                self.assertEqual([tick['health_action'] for tick in ticks],
                                 [tick['health_action'] for tick in control])
                self.assertEqual([tick['pacing_multiplier'] for tick in ticks[:16]],
                                 [0.8] * step + [1.25] * (16 - step))
                ledger = [tick['settlement'] for tick in ticks]
                self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                self.assertAlmostEqual(arm['net_contribution'], 10 * arm['mature_conversions'] - arm['ad_spend'])
            delta = fsum(outcomes) - base
            self.assertAlmostEqual(scores['net_delta_vs_strongest_control'][name], delta)
            self.assertEqual(scores['arms'][name]['delivery_passes'], passes)
            self.assertEqual(scores['joint_gate_pass'][name], passes == len(outcomes) and delta > 0)
