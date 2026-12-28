from math import fsum
import unittest

from examples.generator_combined_early_pacing import CANDIDATES, CONTROLS
from examples.generator_recovery_phase_pacing import OPTIONS, REFERENCE
from examples.generator_supervision import ACTIONS
from test_generator_recovery_capacity import report


class GeneratorRecoveryPhasePacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage52, cls.stage53, cls.current = (report(stage) for stage in (52, 53, 54))

    def test_trial_suffix_and_ledger(self):
        economy = self.current['synthetic_per_conversion']
        margin = economy['revenue'] - economy['refunds'] - economy['direct_cost']
        events = 0
        for row, control, previous in zip(self.current['development'], self.stage52['development'],
                                          self.stage53['development'], strict=True):
            with self.subTest(case=row['case']):
                reference = row['arms'][REFERENCE]
                self.assertEqual(reference, previous['arms'][REFERENCE])
                self.assertEqual(row['case'], control['case'])
                floor = (98 * max(control['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                case = row['case']
                trial = row['trial_step']
                if case['scenario'] != 'landing_outage':
                    self.assertIsNone(trial)
                    self.assertEqual(row['phases'], {})
                    self.assertTrue(all(arm == reference for arm in row['arms'].values()))
                    self.assertTrue(all(tick['health_action'] == 'resume' for tick in reference['trace']))
                    continue
                events += 1
                start, end = case['window']
                self.assertEqual(trial, end + 1)
                reference_trace = reference['trace']
                for name, (probe, suffix) in OPTIONS.items():
                    arm = row['arms'][name]
                    ticks = arm['trace']
                    self.assertEqual(ticks[:trial], reference_trace[:trial])
                    visible = ticks[trial]['observation']
                    self.assertEqual(visible, reference_trace[trial]['observation'])
                    self.assertEqual((visible['previous_health'], visible['landing_health']), ('degraded', 'healthy'))
                    self.assertEqual(ticks[trial]['health_action'], 'probe')
                    self.assertEqual(ticks[trial]['effective_ratio'], visible['proposed_ratio'] * probe)
                    self.assertEqual(arm['event']['step'], trial + 1)
                    for tick in ticks[trial + 1:]:
                        multiplier = tick['pacing_multiplier']
                        if suffix == 'fixed':
                            self.assertEqual(multiplier, 3.0)
                        else:
                            self.assertIn(multiplier, (1.0, 1.25, 1.5, 2.0))
                        self.assertEqual(tick['effective_ratio'],
                                         tick['observation']['proposed_ratio'] * ACTIONS['resume'] * multiplier)
                    ledger = [tick['settlement'] for tick in ticks]
                    spend = fsum(entry['spend'] for entry in ledger)
                    conversions = sum(entry['conversions'] for entry in ledger)
                    self.assertAlmostEqual(arm['ad_spend'], spend)
                    self.assertEqual(arm['budget'], control['arms']['A']['budget'])
                    self.assertLessEqual(spend, arm['budget'] + 1e-9)
                    self.assertEqual(arm['impressions'], sum(entry['wins'] for entry in ledger))
                    self.assertEqual(arm['mature_conversions'], conversions)
                    self.assertAlmostEqual(arm['net_contribution'], margin * conversions - spend)
                    self.assertAlmostEqual(arm['outage_spend'], fsum(entry['spend'] for entry in ledger[start:end]))
                    first = next((entry['step'] for entry in ledger[end:] if entry['wins']), None)
                    self.assertEqual(arm['recovery_delay_ticks'], None if first is None else first - end)
                    for phase, entries in (('trial', ledger[trial:trial + 1]), ('suffix', ledger[trial + 1:])):
                        outcome = row['phases'][name][phase]
                        self.assertEqual(outcome['impressions'], sum(entry['wins'] for entry in entries))
                        mature = sum(entry['conversions'] for entry in entries)
                        self.assertEqual(outcome['mature_conversions'], mature)
                        fee = fsum(entry['spend'] for entry in entries)
                        self.assertAlmostEqual(outcome['ad_spend'], fee)
                        self.assertAlmostEqual(outcome['net_contribution'], margin * mature - fee)
        self.assertEqual(self.current['development_summary']['menu_hindsight']['trial_events'], events)

    def test_joint_gate_and_menu_headroom(self):
        rows = self.current['development']
        self.assertEqual(len(rows), 20)
        controls = (*CONTROLS, *CANDIDATES)
        all_arms = [{**control['arms'], **previous['arms'], **row['arms']}
                    for control, previous, row in zip(self.stage52['development'], self.stage53['development'],
                                                      rows, strict=True)]
        net = {name: fsum(arms[name]['net_contribution'] for arms in all_arms) for name in (*controls, *OPTIONS)}
        strongest = max(controls, key=net.__getitem__)
        summary = self.current['development_summary']
        self.assertEqual(summary['strongest_frozen_control'], strongest)
        counts = dict.fromkeys(OPTIONS, 0)
        menu_net = []
        for row in rows:
            eligible = [name for name, arm in row['arms'].items()
                        if arm['impressions'] >= row['minimum_impressions'] and arm['hard_overrun'] == 0]
            for name in eligible:
                counts[name] += 1
            best = max(eligible, key=lambda name: row['arms'][name]['net_contribution'], default=None)
            self.assertEqual(row['best_feasible_menu_arm'], best)
            if best is not None:
                menu_net.append(row['arms'][best]['net_contribution'])
        for name, count in counts.items():
            gain = net[name] - net[strongest]
            self.assertEqual(summary['arms'][name]['delivery_passes'], count)
            self.assertAlmostEqual(summary['net_delta_vs_strongest_control'][name], gain)
            self.assertEqual(summary['joint_gate_pass'][name], count == len(rows) and gain > 0)
        menu = summary['menu_hindsight']
        self.assertEqual(menu['delivery_cases'], len(menu_net))
        if len(menu_net) == len(rows):
            gain = fsum(menu_net) - net[strongest]
            self.assertAlmostEqual(menu['pooled_delta_at_floor'], gain)
            expected = gain / menu['trial_events'] if gain > 0 and menu['trial_events'] else None
            self.assertEqual(menu['optimistic_break_even_per_event'], expected)
        else:
            self.assertIsNone(menu['pooled_delta_at_floor'])
            self.assertIsNone(menu['optimistic_break_even_per_event'])
        self.assertEqual(self.current['model_calls'], 0)
        self.assertIsNone(self.current['model_latency_ns'])
        self.assertIsNone(self.current['model_cost'])
        self.assertIn('C', self.current['missing_arms'])
