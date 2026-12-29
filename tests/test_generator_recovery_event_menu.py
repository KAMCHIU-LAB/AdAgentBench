from math import fsum
import unittest

from examples.generator_recovery_event_menu import CANDIDATE, CONTROL, FIXED, SWITCH_STEP, event_bound
from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate
from test_generator_recovery_capacity import report


class GeneratorRecoveryEventMenuTest(unittest.TestCase):
    def test_event_route_cannot_choose_different_arms_for_one_history(self):
        nets = [{CONTROL: 5, CANDIDATE: None}, {CONTROL: 2, CANDIDATE: 10}]
        net, groups = event_bound(['same', 'same'], nets)
        self.assertEqual(net, 7)
        self.assertIsNone(groups[0]['net_at_floor_by_arm'][CANDIDATE])
        self.assertEqual(event_bound(['one', 'two'], nets)[0], 15)
        self.assertIsNone(event_bound(['same', 'same'], [{CONTROL: None, CANDIDATE: 1}, nets[0]])[0])

    def test_archived_suffix_reconciles_with_shared_prefix_and_frozen_gate(self):
        original, phase, prior, current = (report(stage) for stage in (52, 54, 57, 58))
        scores = current['development_summary']
        candidate_nets, passes = [], 0
        paired = zip(*(archive['development'] for archive in (original, phase, prior, current)), strict=True)
        for initial, shared, fixed, row in paired:
            floor = delivery_floor(initial['arms']['A'], initial['arms']['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            self.assertEqual([archive['case'] for archive in (initial, shared, fixed)], [row['case']] * 3)
            arm = row['arms'][CANDIDATE]
            control = shared['arms'][FIXED]['trace'][:SWITCH_STEP] + fixed['arms'][CONTROL]['trace']
            step = row['recovery_choice_step']
            prefix = arm['shared_control_prefix_ticks']
            if row['case']['scenario'] == 'landing_outage':
                start, end = row['case']['window']
                self.assertEqual(row['first_degraded_step'], start + 1)
                self.assertEqual(step, end + 2)
                self.assertEqual(prefix, step)
                self.assertEqual(control[step - 1]['health_action'], 'probe')
                self.assertEqual(arm['trace'][0]['observation'], control[step]['observation'])
                self.assertEqual(arm['recovery_delay_ticks'], 1)
            else:
                self.assertIsNone(step)
                self.assertEqual(prefix, len(control))
                self.assertFalse(arm['trace'])
                self.assertTrue(all(tick['health_action'] == 'resume' for tick in control))
            replay = control[:prefix] + arm['trace']
            self.assertEqual([tick['health_action'] for tick in replay], [tick['health_action'] for tick in control])
            ledger = [tick['settlement'] for tick in replay]
            self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
            self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
            self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
            self.assertAlmostEqual(arm['net_contribution'], MARGIN * arm['mature_conversions'] - arm['ad_spend'])
            self.assertEqual(arm['hard_overrun'], 0)
            candidate_nets.append(arm['net_contribution'])
            passes += fits_gate(arm, floor)
        strongest = phase['development_summary']['arms'][scores['strongest_frozen_control']]['net_contribution']
        delta = fsum(candidate_nets) - strongest
        self.assertAlmostEqual(scores['net_delta_vs_strongest_control'], delta)
        self.assertEqual(scores['arms'][CANDIDATE]['delivery_passes'], passes)
        self.assertEqual(scores['joint_gate_pass'], passes == len(candidate_nets) and delta > 0)
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
