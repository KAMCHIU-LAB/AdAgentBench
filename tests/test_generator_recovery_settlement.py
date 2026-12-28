from math import fsum
from types import SimpleNamespace
import unittest

from examples.generator_recovery_settlement import BASE, FIXED, audit
from test_generator_recovery_capacity import report, trace


class GeneratorRecoverySettlementTest(unittest.TestCase):
    def test_bounds_distinguish_order_pacing_and_quote_cap(self):
        market = SimpleNamespace(batches=[SimpleNamespace(
            pvalues=[1, 1, 1, 0.18, 0.05],
            clearing_prices=[5, 2, 2, 1, 0.5],
        )])
        tick = {
            'observation': {'budget': 6, 'budget_left': 1, 'proposed_ratio': 2,
                            'step': 0, 'opportunities': 5},
            'effective_ratio': 5,
            'settlement': {'cpa': 1, 'wins': 1, 'budget_blocked_wins': 2},
        }
        result = audit(market, [tick], 0)
        self.assertEqual(result['actual_impressions'], 1)
        self.assertEqual(result['actual_quotes_cheapest_first'], 2)
        self.assertEqual(result['capped_quotes_cheapest_first'], 3)
        self.assertEqual(result['unrestricted_cheapest_first'], 4)
        self.assertEqual(result['gap_from_budget_order'], 1)
        self.assertEqual(result['gap_from_pacing_below_cap'], 1)
        self.assertEqual(result['gap_from_quote_cap'], 1)

    def test_shared_trial_replay_and_gate(self):
        current, prior = report(48), report(47)
        self.assertEqual(current['identity'], prior['identity'])
        self.assertEqual(current['minimum_delivery_percent'], prior['minimum_delivery_percent'])
        self.assertEqual(current['test_seeds'], prior['test_seeds'])
        self.assertEqual(current['model_calls'], 0)
        self.assertIsNone(current['model_latency_ns'])
        self.assertIsNone(current['model_cost'])
        self.assertIn('C', current['missing_arms'])
        economics = current['synthetic_per_conversion']
        margin = economics['revenue'] - economics['refunds'] - economics['direct_cost']
        summary = current['test_summary']
        references = prior['test_summary']['arms']
        control = max(references, key=lambda name: references[name]['net_contribution'])
        self.assertEqual(summary['strongest_frozen_control'], control)
        self.assertEqual({name: summary['arms'][name] for name in references}, references)
        passes, events = 0, 0
        choices, delta, costs = [], [], []
        for row, old in zip(current['test'], prior['test'], strict=True):
            with self.subTest(case=row['case']):
                self.assertEqual(row['case'], old['case'])
                floor = (98 * max(old['arms'][name]['impressions'] for name in ('A', 'B')) + 99) // 100
                self.assertEqual(row['minimum_impressions'], floor)
                fixed, base = row['arms'][FIXED], old['arms'][BASE]
                base_trace = trace(old, BASE)
                stop = fixed['shared_trial_prefix_ticks']
                fixed_trace = base_trace[:stop] + fixed['trace']
                self.assertEqual([tick['observation']['step'] for tick in fixed_trace], list(range(48)))
                if row['case']['scenario'] != 'landing_outage':
                    self.assertIsNone(row['audit'])
                    self.assertEqual(stop, len(base_trace))
                    self.assertEqual(fixed_trace, trace(old, 'B'))
                    self.assertEqual(fixed['healthy_pause_ticks'], 0)
                    self.assertEqual(fixed['outage_spend'], 0)
                else:
                    events += 1
                    start, end = row['case']['window']
                    self.assertEqual(stop, end + 2)
                    self.assertEqual(fixed['event'], base['event'])
                    self.assertEqual(fixed_trace[stop]['observation'], base_trace[stop]['observation'])
                    self.assertAlmostEqual(fixed['outage_spend'], fsum(
                        tick['settlement']['spend'] for tick in fixed_trace[start:end]))
                    self.assertEqual(fixed['recovery_delay_ticks'], next((
                        tick['observation']['step'] - end for tick in fixed_trace[end:]
                        if tick['settlement']['wins']
                    ), None))
                    for tick in fixed['trace']:
                        self.assertEqual(tick['pacing_multiplier'], 3.0)
                        self.assertEqual(tick['effective_ratio'], tick['observation']['proposed_ratio'] * 3)
                    for name, ticks in ((BASE, base_trace), (FIXED, fixed_trace)):
                        audit_row = row['audit'][name]
                        self.assertEqual(audit_row['unrestricted_cheapest_first'],
                                         old['bounds'][BASE]['after_trial']['maximum_impressions'])
                        self.assertEqual(audit_row['actual_impressions'],
                                         sum(tick['settlement']['wins'] for tick in ticks))
                        self.assertEqual(sum(audit_row[key] for key in (
                            'gap_from_budget_order', 'gap_from_pacing_below_cap', 'gap_from_quote_cap',
                        )), audit_row['unrestricted_cheapest_first'] - audit_row['actual_impressions'])
                        for data, tick in zip(audit_row['ticks'], ticks[stop:], strict=True):
                            settle = tick['settlement']
                            self.assertEqual(data['eligible_at_actual_quote'],
                                             settle['wins'] + settle['budget_blocked_wins'])
                            self.assertLessEqual(data['eligible_at_actual_quote'], data['eligible_at_capped_quote'])
                spend = fsum(tick['settlement']['spend'] for tick in fixed_trace)
                wins = sum(tick['settlement']['wins'] for tick in fixed_trace)
                conversions = sum(tick['settlement']['conversions'] for tick in fixed_trace)
                self.assertEqual(fixed['impressions'], wins)
                self.assertEqual(fixed['mature_conversions'], conversions)
                self.assertAlmostEqual(fixed['ad_spend'], spend)
                self.assertAlmostEqual(fixed['net_contribution'], margin * conversions - spend)
                self.assertEqual(fixed['budget'], old['arms']['A']['budget'])
                self.assertLessEqual(spend, fixed['budget'] + 1e-9)
                self.assertEqual(fixed['hard_overrun'], 0)
                passes += wins >= floor
                costs.append(fixed['net_contribution'])
                outcomes = {BASE: base, FIXED: fixed} if row['audit'] else {BASE: base}
                eligible = {name: arm['net_contribution'] for name, arm in outcomes.items()
                            if arm['impressions'] >= floor and arm['hard_overrun'] == 0}
                choices.append(max(eligible, key=eligible.get, default=None))
                if eligible:
                    delta.append(max(eligible.values()) - old['arms'][control]['net_contribution'])

        self.assertEqual(summary['cases'], len(current['test']))
        self.assertEqual(summary['arms'][FIXED]['delivery_passes'], passes)
        net_delta = fsum(costs) - references[control]['net_contribution']
        self.assertAlmostEqual(summary['candidate_net_delta'], net_delta)
        self.assertEqual(summary['positive_gate'], passes == len(current['test']) and net_delta > 0)
        routing = summary['routing_bound']
        self.assertEqual(routing['recovery_events'], events)
        self.assertEqual(routing['choices_in_case_order'], choices)
        self.assertEqual(routing['eligible_cases'], len(delta))
        self.assertEqual(routing['covered_cases_delta_over_strongest_control'], fsum(delta) if delta else None)
        full_delta = fsum(delta) if len(delta) == len(choices) else None
        self.assertEqual(routing['net_headroom_over_strongest_control'], full_delta)
        self.assertEqual(routing['optimistic_break_even_per_recovery'],
                         full_delta / events if events and full_delta is not None and full_delta > 0 else None)
