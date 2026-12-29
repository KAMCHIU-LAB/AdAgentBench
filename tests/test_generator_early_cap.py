from math import fsum
import unittest

from examples.generator_early_cap import BOUNDS, CANDIDATE, CONTROL, EARLY_CAP, EARLY_TICKS, REFERENCE
from examples.generator_recovery_pacing import MARGIN, delivery_floor, fits_gate
from test_generator_recovery_capacity import report


class GeneratorEarlyCapTest(unittest.TestCase):
    def test_candidate_changes_early_pacing_on_the_same_cases(self):
        previous, result = report(62), report(63)
        self.assertEqual(result['identity'], previous['identity'])
        self.assertEqual(result['development_seeds'], previous['development_seeds'])
        for old, row in zip(previous['development'], result['development'], strict=True):
            arms = row['arms']
            self.assertEqual(row['case'], old['case'])
            self.assertEqual(row['minimum_impressions'], delivery_floor(arms['A'], arms['B']))
            candidate = arms[CANDIDATE]
            trace = candidate['trace']
            reference = old['arms'][REFERENCE]['trace']
            self.assertEqual(trace[0]['observation'], reference[0]['observation'])
            for step, (tick, base) in enumerate(zip(trace, reference, strict=True)):
                self.assertEqual(tick['health_action'], base['health_action'])
                self.assertEqual(tick['recovery_event'], base['recovery_event'])
                self.assertEqual(tick['observation']['opportunities'], base['observation']['opportunities'])
                expected = EARLY_CAP if step < EARLY_TICKS else base['pacing_multiplier']
                self.assertEqual(tick['pacing_multiplier'], expected)
                if row['case']['scenario'] != 'landing_outage':
                    self.assertEqual(tick['health_action'], 'resume')
            ledger = [tick['settlement'] for tick in trace]
            self.assertEqual(candidate['impressions'], sum(tick['wins'] for tick in ledger))
            conversions = sum(tick['conversions'] for tick in ledger)
            spend = fsum(tick['spend'] for tick in ledger)
            self.assertEqual(candidate['mature_conversions'], conversions)
            self.assertAlmostEqual(candidate['ad_spend'], spend)
            self.assertAlmostEqual(candidate['net_contribution'], MARGIN * conversions - spend)
            self.assertLessEqual(spend, candidate['budget'] + 1e-9)

    def test_optimistic_panel_is_distinct_from_the_actual_gate(self):
        stage60, previous, result = report(60), report(62), report(63)
        actual_nets, control_nets, other_nets = [], [], []
        anchored = {name: [] for name in ('candidate_settlement', *BOUNDS)}
        passes = 0
        for first, old, row in zip(stage60['development'], previous['development'], result['development'], strict=True):
            floor = row['minimum_impressions']
            candidate = row['arms'][CANDIDATE]
            passes += fits_gate(candidate, floor)
            actual_nets.append(candidate['net_contribution'])
            control_nets.append(row['arms'][CONTROL]['net_contribution'])
            missed = not fits_gate(old['arms'][REFERENCE], floor)
            self.assertEqual('audit' in row, missed)
            if not missed:
                options = first['arms'] | old['arms'] | row['arms']
                other_nets.append(max(arm['net_contribution'] for arm in options.values() if fits_gate(arm, floor)))
                continue
            bounds = row['audit']
            for tick, observed in zip(candidate['trace'], bounds['tick_eligibility'], strict=True):
                ledger = tick['settlement']
                self.assertEqual(observed['realized_quotes'], ledger['wins'] + ledger['budget_blocked_wins'])
                self.assertGreaterEqual(observed['feedback_envelope'], observed['realized_quotes'])
                if tick['health_action'] == 'pause':
                    self.assertEqual(observed['feedback_envelope'], 0)
            self.assertEqual(bounds['tick_eligibility'][0]['realized_quotes'],
                             bounds['tick_eligibility'][0]['feedback_envelope'])
            anchored['candidate_settlement'].append(candidate['net_contribution'])
            last_maximum = candidate['impressions']
            for name in BOUNDS:
                bound = bounds[name]
                self.assertEqual(bound['eligible_opportunities'], sum(tick[name] for tick in bounds['tick_eligibility']))
                self.assertGreaterEqual(bound['maximum_impressions'], last_maximum)
                last_maximum = bound['maximum_impressions']
                best = bound['best_feasible']
                self.assertGreaterEqual(best['impressions'], floor)
                self.assertLessEqual(best['ad_spend'], candidate['budget'] + 1e-9)
                self.assertAlmostEqual(best['net_contribution'], MARGIN * best['mature_conversions'] - best['ad_spend'])
                anchored[name].append(best['net_contribution'])

        summary = result['development_summary']
        delta = fsum(actual_nets) - fsum(control_nets)
        self.assertEqual(summary['arms'][CANDIDATE]['delivery_passes'], passes)
        self.assertAlmostEqual(summary['net_delta_vs_strongest_control'], delta)
        self.assertEqual(summary['joint_gate_pass'], passes == len(actual_nets) and delta > 0)
        for name, values in anchored.items():
            self.assertEqual(len(values), summary['audited_cases'])
            estimate = fsum(other_nets + values) - fsum(control_nets)
            self.assertAlmostEqual(summary['optimistic_panel'][name]['net_delta_at_floor'], estimate)
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
