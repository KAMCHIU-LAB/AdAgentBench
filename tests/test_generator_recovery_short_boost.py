from math import fsum
from types import SimpleNamespace
import unittest

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_pacing import MARGIN, cases, delivery_floor, fits_gate
from examples.generator_recovery_short_boost import (
    ADAPTIVE, ARMS, CANDIDATE, CAP, CONTROL, DEVELOPMENT, THRESHOLD, short_boost,
)
from test_generator_recovery_capacity import report


class GeneratorRecoveryShortBoostTest(unittest.TestCase):
    def test_boost_expires_and_uses_current_visible_load(self):
        event = {'step': 34}
        for offset, opportunities, boost in ((0, 75, True), (1, 74, True), (2, 74, False),
                                             (0, 76, False), (1, 0, False)):
            visible = SimpleNamespace(step=34 + offset, opportunities=opportunities,
                                      budget_left=1, time_left=0.25)
            expected = CAP if boost else adaptive_pacing(visible, event, 100, threshold=THRESHOLD)
            self.assertEqual(short_boost(visible, event, 100), expected)

    def test_frozen_pairs_reconcile_against_visible_actions_and_joint_gate(self):
        result = report(60)
        rows = result['development']
        expected = [(case.seed, case.scenario, case.window, case.traffic_stride, case.budget_fraction)
                    for case in cases(DEVELOPMENT)]
        actual = [(case['seed'], case['scenario'], tuple(case['window']) if case['window'] else None,
                   case['traffic_stride'], case['budget_fraction']) for case in (row['case'] for row in rows)]
        self.assertEqual(actual, expected)
        self.assertTrue(set(result['development_seeds']).isdisjoint(report(59)['development_seeds']))
        for row in [*result['anchors'], *rows]:
            arms = row['arms']
            self.assertEqual(set(arms), set(ARMS))
            self.assertEqual(row['minimum_impressions'], delivery_floor(arms['A'], arms['B']))
            base, candidate = arms[ADAPTIVE], arms[CANDIDATE]
            base_trace, trace = base['trace'], candidate['trace']
            event = base['event']
            self.assertEqual(candidate['event'], event)
            self.assertEqual(candidate['outage_spend'], base['outage_spend'])
            self.assertEqual(candidate['recovery_delay_ticks'], base['recovery_delay_ticks'])
            self.assertEqual([tick['health_action'] for tick in trace],
                             [tick['health_action'] for tick in base_trace])
            if event is None:
                self.assertEqual(candidate, base)
                self.assertTrue(all(tick['health_action'] == 'resume' for tick in trace))
                self.assertEqual(row['boost_steps'], [])
            else:
                step = event['step']
                self.assertEqual(trace[:step], base_trace[:step])
                resume_load = [tick['observation']['opportunities'] for tick in trace[:step]
                               if tick['health_action'] == 'resume']
                threshold = 0.75 * fsum(resume_load) / len(resume_load)
                expected_steps = [tick['observation']['step'] for tick in trace[step:step + 2]
                                  if 0 < tick['observation']['opportunities'] <= threshold]
                self.assertEqual(row['boost_steps'], expected_steps)
                self.assertEqual([tick['observation']['step'] for tick in trace[step:]
                                  if tick['pacing_multiplier'] == CAP], expected_steps)
            for arm in arms.values():
                ledger = [tick['settlement'] for tick in arm['trace']]
                self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                self.assertAlmostEqual(arm['ad_spend'], fsum(tick['spend'] for tick in ledger))
                self.assertAlmostEqual(arm['net_contribution'], MARGIN * arm['mature_conversions'] - arm['ad_spend'])
        stats = result['development_summary']
        passes = sum(fits_gate(row['arms'][CANDIDATE], row['minimum_impressions']) for row in rows)
        delta = fsum(row['arms'][CANDIDATE]['net_contribution'] for row in rows)
        delta -= fsum(row['arms'][CONTROL]['net_contribution'] for row in rows)
        self.assertEqual(stats['arms'][CANDIDATE]['delivery_passes'], passes)
        self.assertAlmostEqual(stats['net_delta_vs_strongest_control'], delta)
        self.assertEqual(stats['joint_gate_pass'], passes == len(rows) and delta > 0)
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
