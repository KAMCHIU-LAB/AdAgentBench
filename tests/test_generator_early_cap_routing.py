import unittest

from examples.generator_early_cap_routing import CONTROL, EARLY_CAP, EARLY_TICKS, FIXED_RECOVERY, SWITCHES, audit
from examples.generator_recovery_pacing import MARGIN, delivery_floor
from test_generator_recovery_capacity import report


class EarlyCapRoutingTest(unittest.TestCase):
    def test_identical_observations_force_one_choice_until_visible_evidence_changes(self):
        immediate, delayed = SWITCHES.values()
        rows = []
        for nets in ((None, 110, 100, 120), (100, 20, 20, 40)):
            rows.append({
                'minimum_impressions': 98,
                'arms': {
                    name: {'impressions': 98 if net is not None else 97, 'hard_overrun': 0,
                           'net_contribution': net}
                    for name, net in zip((CONTROL, immediate, delayed, FIXED_RECOVERY), nets, strict=True)
                },
            })
        traces = [
            [{'observation': {'step': step, 'opportunities': 100},
              'settlement': {'conversions': index}} for step in range(9)]
            for index in range(2)
        ]
        pooled = audit(rows, traces, 180)
        self.assertEqual(pooled['hindsight_net_delta_at_floor'], 30)
        self.assertEqual(pooled['history_group_counts'], {0: 1, 8: 1})
        self.assertEqual(pooled['history_consistent_net_delta_at_floor'], -50)
        self.assertEqual(pooled['positive_inference_cost_headroom'], 0)
        expanded = pooled['including_stage_63_fixed_recovery_at_tick_0']
        self.assertEqual(expanded['hindsight_net_delta_at_floor'], 40)
        self.assertEqual(expanded['history_consistent_net_delta_at_floor'], -20)

        traces[1][8]['observation']['opportunities'] = 99
        split = audit(rows, traces, 180)
        self.assertEqual(split['history_group_counts'], {0: 1, 8: 2})
        self.assertEqual(split['history_consistent_net_delta_at_floor'], 20)
        self.assertEqual(split['positive_inference_cost_headroom'], 20)

        rows[0]['arms'][immediate]['hard_overrun'] = 1
        rows[0]['arms'][delayed]['hard_overrun'] = 1
        traces[1][8]['observation']['opportunities'] = 100
        infeasible = audit(rows, traces, 180)
        self.assertIsNone(infeasible['history_consistent_net_delta_at_floor'])
        self.assertIsNone(infeasible['positive_inference_cost_headroom'])

    def test_replay_controls_and_settlements(self):
        archived, previous, result = report(60), report(63), report(64)
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
        for old, fixed, row in zip(archived['development'], previous['development'], result['development'], strict=True):
            self.assertEqual(row['case'], old['case'])
            arms = row['arms']
            self.assertEqual(row['minimum_impressions'], delivery_floor(arms['A'], arms['B']))
            controls = old['arms'] | {FIXED_RECOVERY: fixed['arms'][FIXED_RECOVERY]}
            for name in ('A', 'B', CONTROL, FIXED_RECOVERY):
                self.assertEqual(arms[name], {key: value for key, value in controls[name].items()
                                             if key not in ('trace', 'event')})
            base = old['arms'][CONTROL]['trace']
            for start, name in SWITCHES.items():
                arm = arms[name]
                self.assertEqual(arm['shared_control_prefix_ticks'], start)
                self.assertEqual(arm['trace'][0]['observation'], base[start]['observation'])
                trace = base[:start] + arm['trace']
                for step, (tick, control) in enumerate(zip(trace, base, strict=True)):
                    self.assertEqual(tick['health_action'], control['health_action'])
                    self.assertEqual(tick['recovery_event'], control['recovery_event'])
                    if start <= step < EARLY_TICKS:
                        self.assertEqual(tick['pacing_multiplier'], EARLY_CAP)
                ledger = [tick['settlement'] for tick in trace]
                self.assertEqual(arm['impressions'], sum(tick['wins'] for tick in ledger))
                self.assertEqual(arm['mature_conversions'], sum(tick['conversions'] for tick in ledger))
                self.assertAlmostEqual(arm['ad_spend'], sum(tick['spend'] for tick in ledger))
                self.assertAlmostEqual(arm['net_contribution'], MARGIN * arm['mature_conversions'] - arm['ad_spend'])
                self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
