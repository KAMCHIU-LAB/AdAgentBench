from dataclasses import replace
import json
from math import fsum
from pathlib import Path
import unittest

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_preoutage_pulse import eligible_net
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from examples.generator_recovery_window import (
    BOOST_TICKS, CAP, CONTROL, MENU, STAGE_60, THRESHOLD, recovery_window,
)
from examples.generator_supervision import SupervisorObservation
from examples.generator_visible_routing import route


class GeneratorRecoveryWindowTest(unittest.TestCase):
    def test_boost_ends_four_ticks_after_first_resume(self):
        first = SupervisorObservation(34, 0.29, 320, 0.35, 8, 0.01, 300, 2, 0.3, 1, 'healthy', 'healthy')
        event = {'step': first.step}
        for offset in range(BOOST_TICKS):
            self.assertEqual(recovery_window(replace(first, step=first.step + offset), event, 600,
                                             ticks=BOOST_TICKS), CAP)
        for offset, ticks in ((0, 0), (BOOST_TICKS, BOOST_TICKS)):
            visible = replace(first, step=first.step + offset)
            self.assertEqual(recovery_window(visible, event, 600, ticks=ticks),
                             adaptive_pacing(visible, event, 600, threshold=THRESHOLD))

    def test_shared_prefix_scores_and_gate_recompute_from_ledger(self):
        archived = json.loads(STAGE_60.read_text())
        result = json.loads(Path('reports/iteration-76-generator.json').read_text())
        traces, nets = [], []
        for frozen, row in zip(archived['development'], result['development'], strict=True):
            self.assertEqual(row['case'], frozen['case'])
            arms = row['arms']
            self.assertEqual(row['minimum_impressions'], delivery_floor(arms['A'], arms['B']))
            base = frozen['arms'][CONTROL]['trace']
            trial = row['shared_control_prefix_ticks']
            paths = {CONTROL: base}
            for name, (probe, boost_ticks) in MENU.items():
                if name == CONTROL:
                    continue
                arm = arms[name]
                trace = base[:trial] + arm['trace']
                paths[name] = trace
                if trial == len(base):
                    self.assertEqual(arm['trace'], [])
                    self.assertEqual(arm['net_contribution'], arms[CONTROL]['net_contribution'])
                else:
                    self.assertEqual(trace[trial]['observation'], base[trial]['observation'])
                    self.assertEqual(trace[trial]['health_action'], 'probe')
                    self.assertEqual(trace[trial]['effective_ratio'],
                                     probe * trace[trial]['observation']['proposed_ratio'])
                    self.assertTrue(trace[trial + 1]['recovery_event'])
                    for tick in trace[trial + 1:trial + 1 + boost_ticks]:
                        self.assertEqual(tick['pacing_multiplier'], CAP)
                settled = [tick['settlement'] for tick in trace]
                self.assertEqual(sum(tick['wins'] for tick in settled), arm['impressions'])
                self.assertEqual(sum(tick['conversions'] for tick in settled), arm['mature_conversions'])
                self.assertAlmostEqual(fsum(tick['spend'] for tick in settled), arm['ad_spend'])
                self.assertAlmostEqual(arm['mature_conversions'] * MARGIN - arm['ad_spend'],
                                       arm['net_contribution'])
                self.assertLessEqual(arm['ad_spend'], arm['budget'])
            traces.append(paths)
            row_nets = {name: eligible_net(row, name) for name in MENU}
            self.assertEqual({name: net is not None for name, net in row_nets.items()}, row['case_gate_passes'])
            nets.append(row_nets)
        selected, _ = route(traces, nets)
        self.assertEqual([selected[i] for i in range(len(nets))],
                         [row['visible_history_selection'] for row in result['development']])
        self.assertEqual(sum(nets[i][name] is not None for i, name in selected.items()),
                         result['development_summary']['visible_history_menu']['per_case_gate_passes'])
