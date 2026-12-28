from math import fsum
import unittest

from test_generator_recovery_capacity import report, trace


def eligible(row, arm):
    return arm['hard_overrun'] == 0 and arm['impressions'] >= row['minimum_impressions']


def pick(row, config):
    event = row['route_event']
    load_limit, reserve_ratio = config
    if (event and row['reference_opportunities']
            and 0 < event['opportunities'] / row['reference_opportunities'] <= load_limit
            and event['budget_left'] / event['time_left'] >= reserve_ratio):
        return 'expanded'
    return 'combined'


class GeneratorRecoveryRoutingTest(unittest.TestCase):
    def test_development_fit_and_reserved_gate(self):
        current = report(44)
        prior_seeds = set()
        for stage in (40, 41, 42, 43):
            prior = report(stage)
            self.assertEqual(current['identity'], prior['identity'])
            prior_seeds.update(prior.get('development_seeds', []) + prior['test_seeds'])
        dev, test = set(current['development_seeds']), set(current['test_seeds'])
        self.assertFalse(dev & test or (dev | test) & prior_seeds)
        self.assertEqual({row['case']['seed'] for row in current['development']}, dev)
        self.assertEqual({row['case']['seed'] for row in current['test']}, test)
        self.assertEqual((current['model_calls'], current['model_latency_ns'], current['model_cost']),
                         (0, None, None))
        self.assertIn('C', current['missing_arms'])

        scores = current['development_threshold_scores']
        for score in scores:
            rows = current['development']
            selections = [row['arms'][pick(row, score['config'])] for row in rows]
            self.assertEqual(score['delivery_passes'],
                             sum(eligible(row, arm) for row, arm in zip(rows, selections, strict=True)))
            self.assertAlmostEqual(score['net_contribution'], fsum(arm['net_contribution'] for arm in selections))
        best = max(scores, key=lambda score: (score['delivery_passes'], score['net_contribution']))
        self.assertEqual(current['frozen_config'], best['config'])

        rows = current['test']
        summary = current['test_summary']
        by_arm = {name: [row['arms'][name] for row in rows] for name in summary['arms']}
        deltas = {}
        for name, arms in by_arm.items():
            net = fsum(arm['net_contribution'] for arm in arms)
            deltas[name] = net
            self.assertAlmostEqual(summary['arms'][name]['net_contribution'], net)
            self.assertEqual(summary['arms'][name]['delivery_passes'],
                             sum(eligible(row, arm) for row, arm in zip(rows, arms, strict=True)))
        strongest = max(current['controls'], key=deltas.get)
        self.assertEqual(summary['strongest_control'], strongest)
        self.assertAlmostEqual(summary['candidate_net_delta'], deltas['routed'] - deltas[strongest])
        self.assertEqual(summary['positive_gate'],
                         deltas['routed'] > deltas[strongest]
                         and all(eligible(row, row['arms']['routed']) for row in rows))
        possible, triggers = [], 0
        for row in rows:
            fires = pick(row, current['frozen_config']) == 'expanded'
            triggers += fires
            options = ('combined', 'expanded') if fires else ('combined',)
            values = [row['arms'][name]['net_contribution'] for name in options
                      if eligible(row, row['arms'][name])]
            if values:
                possible.append(max(values))
        headroom = fsum(possible) - deltas[strongest] if len(possible) == len(rows) else None
        self.assertEqual(summary['routing_bound'], {
            'triggered_events': triggers, 'eligible_cases': len(possible),
            'net_headroom_over_strongest_control': headroom,
            'optimistic_break_even_per_trigger': headroom / triggers if triggers and headroom and headroom > 0 else None,
        })

    def test_visible_event_and_settlement(self):
        current = report(44)
        for row in current['development'] + current['test']:
            with self.subTest(case=row['case']):
                self.check_case(row, current)

    def check_case(self, row, current):
        arms = row['arms']
        delivered = max(arms['A']['impressions'], arms['B']['impressions'])
        self.assertEqual(row['minimum_impressions'], (98 * delivered + 99) // 100)
        event = row['route_event']
        base = trace(row, 'combined')
        other = trace(row, 'expanded')
        self.assertEqual(arms['combined']['event'], event)
        self.assertEqual(arms['expanded']['event'], event)
        if event:
            step = event['step']
            self.assertEqual(base[:step], other[:step])
            self.assertEqual(base[step]['observation'], event)
            self.assertEqual(other[step]['observation'], event)
            self.assertTrue(base[step]['recovery_event'])
            self.assertEqual(base[step - 1]['health_action'], 'probe')
            reference = [tick['observation']['opportunities'] for tick in base[:step]
                         if tick['health_action'] == 'resume']
            self.assertAlmostEqual(row['reference_opportunities'], fsum(reference) / len(reference))
        else:
            step = len(base)
            self.assertEqual(base, other)
            self.assertEqual(row['reference_opportunities'], 0)
            self.assertTrue(all(tick['health_action'] == 'resume' for tick in base))

        chosen = pick(row, current['frozen_config'])
        self.assertEqual(row['routed_mode'], chosen)
        saved = {key: value for key, value in arms[chosen].items()
                 if key not in ('trace', 'shared_B_prefix_ticks')}
        self.assertEqual(arms['routed'], saved)
        self.assertEqual(arms['routed']['outage_spend'], arms['combined']['outage_spend'])
        self.assertEqual(arms['routed']['recovery_delay_ticks'], arms['combined']['recovery_delay_ticks'])

        for name, ticks in (('combined', base), ('expanded', other)):
            arm = arms[name]
            cap = 2.0 if name == 'combined' else 3.0
            for tick in ticks[step:]:
                obs = tick['observation']
                load = obs['opportunities'] / row['reference_opportunities']
                ratio = max([1.0] + [m for m in current['recovery_multiplier_menu'][1:]
                                     if m <= cap and load and obs['budget_left'] >=
                                     m * current['adaptive_threshold'] * load * obs['time_left']])
                self.assertEqual(tick['health_action'], 'resume')
                self.assertEqual(tick['pacing_multiplier'], ratio)
                self.assertEqual(tick['settlement']['ratio'], obs['proposed_ratio'] * ratio)
            ledger = [tick['settlement'] for tick in ticks]
            self.assertEqual([item['step'] for item in ledger], list(range(48)))
            self.assertEqual(arm['impressions'], sum(item['wins'] for item in ledger))
            self.assertEqual(arm['mature_conversions'], sum(item['conversions'] for item in ledger))
            self.assertAlmostEqual(arm['ad_spend'], fsum(item['spend'] for item in ledger))
            self.assertAlmostEqual(arm['net_contribution'], arm['mature_conversions'] * 10 - arm['ad_spend'])
            self.assertLessEqual(arm['ad_spend'], arm['budget'] + 1e-9)
            self.assertEqual(arm['hard_overrun'], 0)
