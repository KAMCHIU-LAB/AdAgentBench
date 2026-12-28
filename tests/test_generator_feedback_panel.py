"""Contract checks for the optional panel without the external bidder dependency."""

import unittest
from hashlib import sha256

from examples.generator_feedback_panel import compare_agent
from examples.generator_model_evidence import encode, verify_feedback


class FeedbackReportTests(unittest.TestCase):
    def setUp(self):
        def outcome(fraction, impressions, net):
            return {'feedback_fraction': fraction, 'impressions': impressions,
                    'net_contribution': net, 'hard_overrun': 0.0}

        a, b, c, d = (outcome(0.0, 100, 50.0), outcome(0.25, 97, 80.0),
                      outcome(0.5, 100, 52.0), outcome(1.0, 100, 56.0))
        self.panel = {'protocol': 'test', 'fixed_control': 0.0,
                      'totals': {'A': 100.0, 'B_fixed': 100.0, 'B_context_rule': 102.0},
                      'held_out': [
                          {'seed': seed, 'scenario': 'test', 'advertiser': 0, 'observation': {'cpa': 5},
                           'candidates': [a, b, c, d], 'A': a, 'B_fixed': a, 'B_context_rule': rule}
                          for seed, rule in ((1, c), (2, a))]}

    def test_positive_and_unpriced_leaves_admission_pending(self):
        result = compare_agent(self.panel, 'model', [{'case': [1, 'test', 0], 'feedback_fraction': 1.0}])
        self.assertEqual(result['model_calls'], 1)
        self.assertEqual(result['break_even_cost_per_call'], 4.0)
        self.assertIsNone(result['admitted'])
        self.assertFalse(result['cases'][1]['model_called'])

    def test_lower_delivery_rejects_even_with_a_gain(self):
        result = compare_agent(self.panel, 'model', [{'case': [1, 'test', 0], 'feedback_fraction': 0.25}])
        self.assertFalse(result['admitted'])
        self.assertGreater(result['advantage_before_model_cost'], 0)
        self.assertFalse(result['delivery_and_budget_pass'])

    def test_missing_decision_does_not_become_an_abstention(self):
        with self.assertRaisesRegex(ValueError, 'missing decision'):
            compare_agent(self.panel, 'model', [])

    def test_verified_action_is_bound_to_the_observation(self):
        prompt = 'test instructions'
        request = {'observation': {'cpa': 5}, 'context_rule_action': 0.5}
        key = sha256(encode({'study': 'model', 'instructions': prompt, 'request': encode(request)}).encode())
        decision = {'case': [1, 'test', 0], 'action': '1.0', 'feedback_fraction': 1.0,
                    'observation_sha256': key.hexdigest(), 'latency_ns': 10, 'token_usage': None}
        report = compare_agent(self.panel, 'model', [decision])
        evidence = {'model_identity': 'model', 'instructions': prompt}
        self.assertEqual(verify_feedback(self.panel, report, evidence), 1)
        self.panel['held_out'][0]['observation']['cpa'] = 6
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            verify_feedback(self.panel, report, evidence)
