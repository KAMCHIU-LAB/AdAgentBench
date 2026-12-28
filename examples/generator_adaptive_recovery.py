"""Compare causal per-tick recovery pacing with the frozen event-level rules."""

import argparse
from dataclasses import asdict
from functools import partial
from math import fsum
from pathlib import Path

from examples.generator_recovery_pacing import (
    MULTIPLIERS, cases, delivery_ceiling, delivery_floor, dumps, fits_gate, make_market, run_arm,
)
from examples.generator_supervision import (
    DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED, REFUNDS, REVENUE, generator_root, load_upstream,
)

SOURCE = 'https://www.sciencedirect.com/science/article/pii/S0167811625000850'
DEVELOPMENT = (26601, 26607)
TEST = (26701, 26713, 26731)
THRESHOLDS = (0.75, 1.0, 1.25, 1.5, 2.0)
FIXED = 1.25
RESERVE = 1.0
CONTROLS = ('A', 'B', 'fixed', 'reserve')
ARMS = (*CONTROLS, 'adaptive')


def fixed_pacing(visible, event, reference):
    return FIXED


def reserve_pacing(visible, event, reference):
    return FIXED if event['budget_left'] >= RESERVE * event['time_left'] else 1.0


def adaptive_pacing(visible, event, reference, *, threshold):
    """Limit the boost using this tick's load and remaining budget-to-time ratio."""
    if not reference or not visible.opportunities:
        return 1.0
    load = visible.opportunities / reference
    for multiplier in reversed(MULTIPLIERS[1:]):
        if visible.budget_left >= multiplier * threshold * load * visible.time_left:
            return multiplier
    return 1.0


def paired(case, nominal, bank, settle, thresholds):
    market = make_market(case, nominal)

    def run(**options):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **options)

    arms = {
        'A': run(original=True), 'B': run(),
        'fixed': run(pacing_rule=fixed_pacing), 'reserve': run(pacing_rule=reserve_pacing),
    }
    candidates = {threshold: run(pacing_rule=partial(adaptive_pacing, threshold=threshold))
                  for threshold in thresholds}
    base = arms['B']
    event = base['event']
    for outcome in (arms['fixed'], arms['reserve'], *candidates.values()):
        if event is None:
            if outcome != base:
                raise ValueError('pacing changed a case with no recovery event')
        elif outcome['event'] != event or outcome['trace'][:event['step']] != base['trace'][:event['step']]:
            raise ValueError('pacing changed the common decision prefix')
    return {
        'case': asdict(case), 'arms': arms, 'candidates': candidates,
        'minimum_impressions': delivery_floor(arms['A'], base),
        'delivery_ceiling': delivery_ceiling(market, base),
    }


def threshold_scores(development):
    return [
        {
            'threshold': threshold,
            'delivery_passes': sum(fits_gate(row['candidates'][threshold], row['minimum_impressions'])
                                   for row in development),
            'net_contribution': fsum(row['candidates'][threshold]['net_contribution'] for row in development),
        }
        for threshold in THRESHOLDS
    ]


def selected(row, threshold):
    arms = {**row['arms'], 'adaptive': row['candidates'][threshold]}
    base = arms['B']
    event = base['event']
    eligible = [arm for arm in ARMS[1:] if fits_gate(arms[arm], row['minimum_impressions'])]
    oracle = max(eligible, key=lambda arm: arms[arm]['net_contribution'], default=None)
    traces = {}
    for arm, outcome in arms.items():
        trace = outcome['trace']
        if arm not in ('A', 'B'):
            trace = trace[event['step']:] if event else []
        traces[arm] = {**outcome, 'trace': trace}
    return {
        'case': row['case'], 'arms': traces, 'delivery_ceiling': row['delivery_ceiling'],
        'minimum_impressions': row['minimum_impressions'], 'hindsight_best_eligible_arm': oracle,
    }


def summarize(rows):
    totals = {}
    for arm in ARMS:
        outcomes = [row['arms'][arm] for row in rows]
        totals[arm] = {
            'impressions': sum(item['impressions'] for item in outcomes),
            'mature_conversions': sum(item['mature_conversions'] for item in outcomes),
            'ad_spend': fsum(item['ad_spend'] for item in outcomes),
            'outage_spend': fsum(item['outage_spend'] for item in outcomes),
            'net_contribution': fsum(item['net_contribution'] for item in outcomes),
            'hard_overruns': sum(item['hard_overrun'] != 0 for item in outcomes),
            'delivery_passes': sum(fits_gate(row['arms'][arm], row['minimum_impressions']) for row in rows),
            'missing_impressions': sum(max(0, row['minimum_impressions'] - row['arms'][arm]['impressions'])
                                       for row in rows),
        }
    feasible = [row for row in rows if row['hindsight_best_eligible_arm'] is not None]
    best_control_net = max(totals[arm]['net_contribution'] for arm in CONTROLS)
    return {
        'cases': len(rows), 'arms': totals,
        'adaptive_net_over_strongest_control': totals['adaptive']['net_contribution'] - best_control_net,
        'adaptive_positive_gate': totals['adaptive']['delivery_passes'] == len(rows)
        and totals['adaptive']['net_contribution'] > best_control_net,
        'supervised_hindsight_feasible_cases': len(feasible),
        'supervised_hindsight_net_over_B_on_feasible_cases': fsum(
            row['arms'][row['hindsight_best_eligible_arm']]['net_contribution'] -
            row['arms']['B']['net_contribution'] for row in feasible
        ),
        'relaxed_ceiling_below_floor_cases': sum(row['delivery_ceiling'] < row['minimum_impressions']
                                                 for row in rows),
    }


def generate(bank, identity):
    from scenario_market import generate_market, run_episode

    def evaluate(seeds, thresholds):
        rows = []
        for seed in seeds:
            nominal = generate_market(seed, 'nominal')
            rows.extend(paired(case, nominal, bank, run_episode, thresholds) for case in cases((seed,)))
        return rows

    development = evaluate(DEVELOPMENT, THRESHOLDS)
    scores = threshold_scores(development)
    frozen = max(scores, key=lambda score: (score['delivery_passes'], score['net_contribution']))['threshold']
    development = [selected(row, frozen) for row in development]
    test = [selected(row, frozen) for row in evaluate(TEST, (frozen,))]
    return {
        'iteration': 41, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Compared visible-flow adaptive recovery pacing with frozen event-level rules.',
        'contract': 'generator-recovery-pacing-v2', 'source': 'synthetic', 'identity': identity,
        'policy_seed': POLICY_SEED, 'advertiser': 0,
        'prior_iteration': 'reports/iteration-40-generator.json',
        'arm_identity': {
            'A': 'generator_feedback', 'B': 'health_telemetry_rule',
            'fixed': 'health_rule_with_fixed_recovery_pacing',
            'reserve': 'health_rule_with_one_event_reserve_threshold',
            'adaptive': 'health_rule_with_per_tick_traffic_adjusted_reserve',
        },
        'multipliers': MULTIPLIERS, 'fixed_multiplier': FIXED, 'event_reserve_threshold': RESERVE,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'positive_gate': 'Every case must meet 98% of both A and B impressions and the hard budget. '
                         'Pooled net contribution must exceed each control.',
        'hindsight_scope': 'Choose only among whole-episode B, fixed, reserve and adaptive trajectories, '
                           'with access to final outcomes. This is neither a causal policy nor an action-space bound.',
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'fit_order': ['most development cases meeting delivery and budget',
                      'highest pooled development contribution', 'first threshold in grid order'],
        'development_threshold_scores': scores, 'frozen_threshold': frozen,
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run for the per-tick recovery pacing contract'},
        'trace_contract': 'Pacing arms share the B trace before B.event.step and store their suffix. '
                          'An empty suffix uses the full B trace. A and B store all ticks.',
        'development': development, 'test': test,
        'development_summary': summarize(development), 'test_summary': summarize(test),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('adaptive recovery report differs from replay')
            print('Verified adaptive recovery report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
