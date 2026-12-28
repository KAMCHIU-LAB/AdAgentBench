from math import fsum
from types import SimpleNamespace
import unittest

from examples.generator_recovery_headroom import delivery_bound
from test_generator_recovery_capacity import report, trace


class GeneratorRecoveryHeadroomTest(unittest.TestCase):
    def test_bound_respects_prefix_budget_and_bid_ceiling(self):
        batch = SimpleNamespace(clearing_prices=(3, 1, 2), pvalues=(1, 0, 1))
        ticks = [{'settlement': {'wins': 4}},
                 {'observation': {'budget': 10, 'budget_left': 0.3}}]
        relaxed = delivery_bound([None, batch], [1, 1], ticks, 1)
        capped = delivery_bound([None, batch], [1, 1], ticks, 1, ratio_cap=2)
        self.assertEqual(relaxed, {
            'step': 1, 'prefix_impressions': 4, 'remaining_budget': 3,
            'reachable_opportunities': 3, 'maximum_impressions': 6,
        })
        self.assertEqual(capped['reachable_opportunities'], 1)
        self.assertEqual(capped['maximum_impressions'], 5)

    def test_shared_prefix_ledger_and_panel_gate(self):
        prior, current = report(44), report(45)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertEqual(current['test_seeds'], prior['test_seeds'])
        self.assertEqual(current['minimum_delivery_percent'], 98)
        self.assertEqual(current['model_calls'], 0)
        self.assertIn('C', current['missing_arms'])
        fixed_arms = []
        passes = feasible = triggered_feasible = events = 0
        for old, new in zip(prior['test'], current['test'], strict=True):
            self.assertEqual(new['case'], old['case'])
            floor = (98 * max(old['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
            self.assertEqual(new['minimum_impressions'], floor)
            fixed = new['arms']['fixed_after_trial']
            fixed_arms.append(fixed)
            base = trace(old, 'combined')
            stop = fixed['shared_combined_prefix_ticks']
            event = fixed['event']
            self.assertEqual(event, old['route_event'])
            self.assertEqual(fixed['hard_overrun'], 0)
            self.assertEqual(fixed['outage_spend'], old['arms']['combined']['outage_spend'])
            self.assertEqual(fixed['recovery_delay_ticks'], old['arms']['combined']['recovery_delay_ticks'])
            if event is None:
                self.assertIsNone(new['bounds'])
                self.assertEqual(stop, len(base))
                self.assertEqual(fixed['trace'], [])
            else:
                events += 1
                self.assertEqual(stop, event['step'])
                self.assertEqual(base[stop - 1]['health_action'], 'probe')
                self.assertEqual(fixed['trace'][0]['observation'], event)
                self.assertTrue(all(tick['pacing_multiplier'] == 3 and tick['health_action'] == 'resume'
                                    for tick in fixed['trace']))
                b_trace = trace(old, 'B')
                for name, bound in new['bounds'].items():
                    anchor = b_trace if name == 'B_before_trial' else base
                    step = stop - int(name.endswith('before_trial'))
                    self.assertEqual(bound['step'], step)
                    self.assertEqual(bound['prefix_impressions'],
                                     sum(tick['settlement']['wins'] for tick in anchor[:step]))
                    obs = anchor[step]['observation']
                    self.assertAlmostEqual(bound['remaining_budget'], obs['budget'] * obs['budget_left'])
                bounds = {name: item['maximum_impressions'] for name, item in new['bounds'].items()}
                self.assertGreaterEqual(bounds['combined_after_trial'], bounds['combined_after_trial_3x'])
                self.assertGreaterEqual(bounds['combined_after_trial_3x'], fixed['impressions'])
                self.assertGreaterEqual(bounds['combined_after_trial_3x'], bounds['combined_after_trial_2x'])
                self.assertGreaterEqual(bounds['combined_after_trial_2x'], old['arms']['combined']['impressions'])

            ledger = [tick['settlement'] for tick in base[:stop] + fixed['trace']]
            self.assertEqual([item['step'] for item in ledger], list(range(48)))
            self.assertEqual(fixed['impressions'], sum(item['wins'] for item in ledger))
            self.assertEqual(fixed['mature_conversions'], sum(item['conversions'] for item in ledger))
            self.assertAlmostEqual(fixed['ad_spend'], fsum(item['spend'] for item in ledger))
            self.assertLessEqual(fixed['ad_spend'], fixed['budget'] + 1e-9)
            self.assertAlmostEqual(fixed['net_contribution'], 10 * fixed['mature_conversions'] - fixed['ad_spend'])
            passes += fixed['impressions'] >= floor
            combined, expanded = (old['arms'][name] for name in ('combined', 'expanded'))
            menu_pass = any(arm['hard_overrun'] == 0 and arm['impressions'] >= floor
                            for arm in (combined, expanded, fixed))
            feasible += menu_pass
            triggered_feasible += (
                menu_pass if old['routed_mode'] == 'expanded' else combined['impressions'] >= floor
            )

        summary = current['test_summary']
        total = fsum(arm['net_contribution'] for arm in fixed_arms)
        strongest = max(arm['net_contribution'] for arm in prior['test_summary']['arms'].values())
        self.assertEqual(summary['arms']['fixed_after_trial']['delivery_passes'], passes)
        self.assertAlmostEqual(summary['candidate_net_delta'], total - strongest)
        self.assertEqual(summary['positive_gate'], passes == len(fixed_arms) and total > strongest)
        menu = summary['menu_bound']
        self.assertEqual(menu['recovery_events'], events)
        self.assertEqual(menu['eligible_cases'], feasible)
        self.assertEqual(menu['eligible_cases_at_stage_44_trigger'], triggered_feasible)
        self.assertLess(feasible, len(fixed_arms))
        self.assertIsNone(menu['optimistic_break_even_per_recovery'])
