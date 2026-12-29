import json
from pathlib import Path
import unittest

from examples.generator_recovery_pacing import dumps
from examples.generator_visible_routing import REPORTS, generate, route


def path(signals, ratios):
    return [
        {'observation': {'signal': signal}, 'health_action': 'resume', 'effective_ratio': ratio}
        for signal, ratio in zip(signals, ratios, strict=True)
    ]


class GeneratorVisibleRoutingTest(unittest.TestCase):
    def test_future_signal_cannot_separate_earlier_actions(self):
        traces = [
            {'low': path([0, signal], [1, 1]), 'high': path([0, signal], [2, 2])}
            for signal in (0, 1)
        ]
        nets = [{'low': 5, 'high': None}, {'low': None, 'high': 10}]
        selected, groups = route(traces, nets)
        self.assertEqual(selected, {0: 'high', 1: 'high'})
        self.assertEqual([choice['max_gate_passes'] for choice in groups[0]['choices']], [1, 1])

    def test_new_signal_can_separate_later_actions(self):
        traces = [
            {'low': path([0, signal], [1, 1]), 'high': path([0, signal], [1, 2])}
            for signal in (0, 1)
        ]
        nets = [{'low': 5, 'high': None}, {'low': None, 'high': 10}]
        selected, groups = route(traces, nets)
        self.assertEqual(selected, {0: 'low', 1: 'high'})
        self.assertEqual(groups[0]['choices'][0]['max_gate_passes'], 2)

    def test_audit_reproduces_menu_and_opening_coverage(self):
        archives = [json.loads(path.read_text()) for path in REPORTS]
        result = generate(archives)
        self.assertEqual(dumps(result), Path('reports/iteration-75-generator.json').read_text())
        groups = result['opening_groups']
        rows = result['development']
        self.assertEqual(sorted(i for group in groups for i in group['case_indices']), list(range(len(rows))))
        for group in groups:
            members = [rows[i] for i in group['case_indices']]
            self.assertTrue(all(row['first_observation'] == members[0]['first_observation'] for row in members))
            self.assertTrue(all(row['first_effective_ratio'] == members[0]['first_effective_ratio'] for row in members))
        summary = result['development_summary']
        self.assertEqual(summary['visible_history_eligible_cases'],
                         sum(max(option['max_gate_passes'] for option in group['choices']) for group in groups))
        hindsight = archives[-1]['development_summary']['hindsight_menus']['all_tested']
        self.assertEqual(summary['hindsight_eligible_cases'], hindsight['eligible_cases'])
        self.assertEqual(summary['hindsight_net_delta_at_floor'], hindsight['net_delta_at_floor'])
        self.assertEqual(summary['positive_inference_cost_upper_bound'], 0.0)
        self.assertFalse(summary['joint_gate_pass'])
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('C', result['missing_arms'])
