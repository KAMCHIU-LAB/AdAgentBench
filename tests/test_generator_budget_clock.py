from dataclasses import replace
from math import fsum
import unittest

from examples.generator_budget_clock import ARMS, CANDIDATES, CLOCK, CONTROL, FIXED, budget_clock
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from examples.generator_supervision import SupervisorObservation
from test_generator_recovery_capacity import report


class GeneratorBudgetClockTest(unittest.TestCase):
    def test_clock_uses_settled_budget_and_the_frozen_early_window(self):
        observation = SupervisorObservation(12, 0.75, 100, 0.75, 8, 0.01, 100, 2, 0.3, 1, 'healthy', 'healthy')
        self.assertEqual(budget_clock(observation), 1.5)
        self.assertEqual(budget_clock(replace(observation, budget_left=0.74)), 0.8)
        self.assertEqual(budget_clock(replace(observation, step=16, time_left=2 / 3)), 1.0)

    def test_settlement_actions_and_joint_gates_recompute_from_the_report(self):
        archive, prior, result = (report(stage) for stage in (60, 72, 73))
        eligible = {name: [] for name in ARMS[2:]}
        for original, bound, row in zip(archive['development'], prior['development'],
                                        result['development'], strict=True):
            self.assertEqual(row['case'], original['case'])
            self.assertEqual(row['case'], bound['case'])
            arms = row['arms']
            floor = delivery_floor(arms['A'], arms['B'])
            self.assertEqual(row['minimum_impressions'], floor)
            for name in ARMS:
                arm = arms[name]
                if name in CANDIDATES:
                    self.audit_arm(row['case'], name, arm, original['arms'][CONTROL])
                    self.assertLessEqual(arm['impressions'], row['stage_72_impression_ceiling'])
                else:
                    self.assertEqual(arm, bound['arms'][name])
                if name in eligible:
                    healthy_ok = (row['case']['scenario'] == 'landing_outage'
                                  or arm['net_contribution'] >= arms[CONTROL]['net_contribution'])
                    eligible[name].append(arm['impressions'] >= floor and not arm['hard_overrun'] and healthy_ok)
        summary = result['development_summary']
        for name in CANDIDATES:
            passes = eligible[name]
            delta = fsum(row['arms'][name]['net_contribution'] for row in result['development']) - (
                fsum(row['arms'][CONTROL]['net_contribution'] for row in result['development'])
            )
            self.assertEqual(summary['candidates'][name], {
                'net_delta_vs_strongest_control': delta,
                'per_case_gate_passes': sum(passes),
                'joint_gate_pass': all(passes) and delta > 0,
            })
        self.assertEqual(summary['hindsight_menu']['eligible_cases'],
                         sum(any(options) for options in zip(*eligible.values(), strict=True)))
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])

    def audit_arm(self, case, name, arm, control):
        trace = arm['trace']
        budget = control['budget']
        self.assertEqual(arm['budget'], budget)
        start, end = case['window'] if case['scenario'] == 'landing_outage' else (0, 0)
        ledger = [tick['settlement'] for tick in trace]
        spend = fsum(entry['spend'] for entry in ledger)
        conversions = sum(entry['conversions'] for entry in ledger)
        self.assertAlmostEqual(arm['ad_spend'], spend)
        self.assertEqual(arm['impressions'], sum(entry['wins'] for entry in ledger))
        self.assertEqual(arm['mature_conversions'], conversions)
        self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
        self.assertAlmostEqual(arm['outage_spend'], fsum(entry['spend'] for entry in ledger[start:end]))
        first_recovery = next((entry['step'] - end for entry in ledger[end:] if entry['wins']), None) if end else None
        self.assertEqual(arm['recovery_delay_ticks'], first_recovery)
        self.assertLessEqual(spend, budget + 1e-9)
        settled = 0.0
        for step, (tick, reference) in enumerate(zip(trace, control['trace'], strict=True)):
            observation = tick['observation']
            self.assertAlmostEqual(observation['budget_left'], max(0.0, 1 - settled / budget))
            self.assertEqual(tick['health_action'], reference['health_action'])
            self.assertEqual(tick['recovery_event'], reference['recovery_event'])
            if step < 16 and tick['health_action'] == 'resume':
                boost = name == FIXED or observation['budget_left'] >= observation['time_left']
                self.assertEqual(tick['pacing_multiplier'], 1.5 if boost else 0.8)
            settled += tick['settlement']['spend']
