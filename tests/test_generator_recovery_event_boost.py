from dataclasses import replace
from math import fsum
import unittest

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_event_boost import (
    BOOSTS, CONTROL, FIXED, PRIOR_ARMS, THRESHOLD, event_pacing,
)
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from examples.generator_supervision import SupervisorObservation
from test_generator_recovery_capacity import report


class GeneratorRecoveryEventBoostTest(unittest.TestCase):
    def test_boost_applies_only_at_resume_after_trial(self):
        visible = SupervisorObservation(34, 0.29, 320, 0.35, 8, 0.01, 300, 2, 0.3, 1, 'healthy', 'healthy')
        event = {'step': visible.step}
        later = replace(visible, step=35)
        for boost in BOOSTS.values():
            self.assertEqual(event_pacing(visible, event, 600, boost=boost), boost)
            self.assertEqual(event_pacing(later, event, 600, boost=boost),
                             adaptive_pacing(later, event, 600, threshold=THRESHOLD))

    def test_paired_suffix_and_menus_recompute_from_archived_ledger(self):
        prior, result = report(73), report(74)
        self.assertEqual(prior['identity'], result['identity'])
        self.assertEqual(prior['development_seeds'], result['development_seeds'])
        passing_nets = {name: [] for name in (*PRIOR_ARMS[2:], *BOOSTS)}
        for base, row in zip(prior['development'], result['development'], strict=True):
            self.assertEqual(base['case'], row['case'])
            arms = row['arms']
            self.assertEqual(row['minimum_impressions'], delivery_floor(arms['A'], arms['B']))
            reference = base['arms'][FIXED]
            step = row['shared_prefix_ticks']
            outage = row['case']['scenario'] == 'landing_outage'
            for name, boost in BOOSTS.items():
                arm = arms[name]
                trace = reference['trace'][:step] + arm['trace']
                self.assertEqual(arm['event'], reference['event'])
                self.assertEqual(arm['budget'], reference['budget'])
                ledger = [tick['settlement'] for tick in trace]
                spend = fsum(entry['spend'] for entry in ledger)
                conversions = sum(entry['conversions'] for entry in ledger)
                self.assertAlmostEqual(arm['ad_spend'], spend)
                self.assertEqual(arm['impressions'], sum(entry['wins'] for entry in ledger))
                self.assertEqual(arm['mature_conversions'], conversions)
                self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
                self.assertLessEqual(spend, arm['budget'] + 1e-9)
                for tick, original in zip(trace, reference['trace'], strict=True):
                    self.assertEqual(tick['health_action'], original['health_action'])
                    self.assertEqual(tick['observation']['opportunities'], original['observation']['opportunities'])
                if outage:
                    start, end = row['case']['window']
                    self.assertEqual(trace[step - 1]['health_action'], 'probe')
                    self.assertEqual(trace[step]['observation'], reference['trace'][step]['observation'])
                    self.assertEqual(trace[step]['pacing_multiplier'], boost)
                    self.assertTrue(trace[step]['recovery_event'])
                    self.assertAlmostEqual(arm['outage_spend'], fsum(entry['spend'] for entry in ledger[start:end]))
                    delay = next((entry['step'] - end for entry in ledger[end:] if entry['wins']), None)
                    self.assertEqual(arm['recovery_delay_ticks'], delay)
                else:
                    self.assertFalse(arm['trace'])
                    self.assertEqual(arm['net_contribution'], reference['net_contribution'])
                    self.assertTrue(all(tick['health_action'] == 'resume' for tick in trace))

            for name, nets in passing_nets.items():
                arm = arms[name]
                passes = (arm['impressions'] >= row['minimum_impressions'] and arm['hard_overrun'] == 0
                          and (outage or arm['net_contribution'] >= arms[CONTROL]['net_contribution']))
                nets.append(arm['net_contribution'] if passes else None)

        summary = result['development_summary']
        strong = fsum(row['arms'][CONTROL]['net_contribution'] for row in result['development'])
        for label, names in (('shared_prefix', (FIXED, *BOOSTS)), ('all_tested', tuple(passing_nets))):
            best = [max((net for net in options if net is not None), default=None)
                    for options in zip(*(passing_nets[name] for name in names), strict=True)]
            eligible = sum(net is not None for net in best)
            delta = fsum(best) - strong if eligible == len(best) else None
            self.assertEqual(summary['hindsight_menus'][label], {
                'eligible_cases': eligible, 'net_delta_at_floor': delta,
                'positive_inference_cost_upper_bound': 0.0 if delta is None else max(0.0, delta),
            })
        for name in BOOSTS:
            delta = fsum(row['arms'][name]['net_contribution'] for row in result['development']) - strong
            passes = sum(net is not None for net in passing_nets[name])
            self.assertEqual(summary['candidates'][name]['per_case_gate_passes'], passes)
            self.assertEqual(summary['candidates'][name]['net_delta_vs_strongest_control'], delta)
            self.assertEqual(summary['candidates'][name]['joint_gate_pass'], passes == len(best) and delta > 0)
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
