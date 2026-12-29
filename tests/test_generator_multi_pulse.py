from math import fsum
import unittest

from examples.generator_multi_pulse import ARMS, CHECKPOINTS, CONTROL, PATHS, routing_bound
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from test_generator_recovery_capacity import report


class GeneratorMultiPulseTest(unittest.TestCase):
    def test_router_can_split_only_on_the_selected_paths_observations(self):
        nets = {name: [None, None] for name in PATHS}
        nets['pulse_4_8'] = [12, None]
        nets['pulse_4_15'] = [None, 13]
        histories = {name: [('same',) * 3] * 2 for name in PATHS}
        self.assertEqual(routing_bound(histories, nets), (1, None))

        for name, steps in PATHS.items():
            if 4 not in steps:
                histories[name] = [('same', 'unboosted-a', 'a'), ('same', 'unboosted-b', 'b')]
        self.assertEqual(routing_bound(histories, nets), (1, None))

        for name, steps in PATHS.items():
            if 4 in steps:
                histories[name] = [('same', 'boosted-a', 'a'), ('same', 'boosted-b', 'b')]
        self.assertEqual(routing_bound(histories, nets), (2, 25))
        histories['pulse_4_8'][0] = ('different before action', 'boosted-a', 'a')
        with self.assertRaisesRegex(ValueError, 'pre-action history'):
            routing_bound(histories, nets)

    def test_multi_pulse_ledger_and_visible_actions(self):
        frozen, singles, result = (report(stage) for stage in (60, 68, 70))
        for reference, single, row in zip(
            frozen['development'], singles['development'], result['development'], strict=True,
        ):
            self.assertEqual(row['case'], reference['case'])
            self.assertEqual(row['case'], single['case'])
            controls = reference['arms']
            self.assertEqual(row['minimum_impressions'], delivery_floor(controls['A'], controls['B']))
            base = controls[CONTROL]['trace']
            impressions = []
            for name, steps in PATHS.items():
                arm = row['arms'][name]
                if len(steps) == 1:
                    self.assertEqual(arm['impressions'], single['arms'][arm['reference_arm']]['impressions'])
                elif steps:
                    self.assertEqual(arm['shared_control_prefix_ticks'], steps[0])
                    ticks = base[:steps[0]] + arm['trace']
                    ledger = [tick['settlement'] for tick in ticks]
                    spend = fsum(entry['spend'] for entry in ledger)
                    conversions = sum(entry['conversions'] for entry in ledger)
                    self.assertEqual(arm['impressions'], sum(entry['wins'] for entry in ledger))
                    self.assertEqual(arm['mature_conversions'], conversions)
                    self.assertAlmostEqual(arm['ad_spend'], spend)
                    self.assertAlmostEqual(arm['net_contribution'], conversions * MARGIN - spend)
                    self.assertLessEqual(spend, arm['budget'] + 1e-9)
                    self.assertEqual([tick['health_action'] for tick in ticks],
                                     [tick['health_action'] for tick in base])
                    for step in CHECKPOINTS:
                        self.assertEqual(ticks[step]['pacing_multiplier'], 1.5 if step in steps else 0.8)
                impressions.append(arm['impressions'])
            self.assertEqual(row['menu_impression_ceiling'], max(impressions))
        self.assertEqual(result['development_summary']['arms'], totals(result['development'], ARMS))
