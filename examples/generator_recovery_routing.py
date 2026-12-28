"""Route recovery pacing once from the first post-trial observation."""

import argparse
from dataclasses import asdict
from functools import partial
from itertools import product
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_capacity import FIXED, OLD_ARMS, PROBE, RESERVE, paired, totals
from examples.generator_recovery_pacing import (
    MULTIPLIERS, cases, delivery_floor, dumps, fits_gate, make_market, run_arm,
)
from examples.generator_recovery_reserve import THRESHOLD, reserve_pacing
from examples.generator_supervision import (
    DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED, REFUNDS, REVENUE,
    generator_root, load_upstream,
)

SOURCE = 'https://arxiv.org/abs/2605.27811v1'
DEVELOPMENT = (27103, 27121)
TEST = (27211, 27239, 27259)
GRID = tuple(product((0.8, 1.0), (1.25, 1.50)))
MENU = (*MULTIPLIERS, 3.0)
MODES = ('combined', 'expanded')
CONTROLS = (*OLD_ARMS, *FIXED, 'expanded')


def allows_expansion(event, reference, config):
    load_limit, reserve_ratio = config
    return bool(event and reference and 0 < event['opportunities'] <= reference * load_limit
                and event['budget_left'] >= reserve_ratio * event['time_left'])


def expanded_pacing(visible, event, reference):
    load = visible.opportunities / reference if reference else 0.0
    if load and visible.budget_left >= MENU[-1] * THRESHOLD * load * visible.time_left:
        return MENU[-1]
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def combined_arm(case, market, bank, settle, pacing):
    return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                   reserve_rule=partial(reserve_pacing, target=RESERVE), probe_multiplier=PROBE,
                   pacing_rule=pacing)


def mode_observation(trace, event):
    if event is None:
        return 0.0
    earlier = [tick['observation']['opportunities'] for tick in trace[:event['step']]
               if tick['health_action'] == 'resume']
    return fsum(earlier) / len(earlier) if earlier else 0.0


def replay_development(case, nominal, bank, settle):
    market = make_market(case, nominal)
    a = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, original=True)
    b = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle)
    combined = combined_arm(case, market, bank, settle, partial(adaptive_pacing, threshold=THRESHOLD))
    expanded = combined_arm(case, market, bank, settle, expanded_pacing)
    return pack_pair(case, {'A': a, 'B': b, 'combined': combined, 'expanded': expanded})


def pack_pair(case, arms):
    base = arms['B']['trace']
    combined = arms['combined']
    combined_trace = base[:combined.get('shared_B_prefix_ticks', 0)] + combined['trace']
    event = combined['event']
    stop = event['step'] if event else len(base)
    expanded = arms['expanded']
    if expanded['event'] != event or expanded['trace'][:stop] != combined_trace[:stop]:
        raise ValueError('pacing modes must share observations and settlements through the trial')
    prefix = next((i for i, (left, right) in enumerate(zip(base, expanded['trace'], strict=True))
                   if left != right), len(base))
    return {
        'case': asdict(case), 'minimum_impressions': delivery_floor(arms['A'], arms['B']),
        'route_event': event, 'reference_opportunities': mode_observation(combined_trace, event),
        'arms': {**arms, 'expanded': {**expanded, 'shared_B_prefix_ticks': prefix,
                                      'trace': expanded['trace'][prefix:]}},
    }


def mode(row, config):
    return 'expanded' if allows_expansion(row['route_event'], row['reference_opportunities'],
                                          config) else 'combined'


def fit(rows):
    scores = []
    for config in GRID:
        arms = [row['arms'][mode(row, config)] for row in rows]
        scores.append({
            'config': config,
            'delivery_passes': sum(fits_gate(arm, row['minimum_impressions'])
                                   for row, arm in zip(rows, arms, strict=True)),
            'net_contribution': fsum(arm['net_contribution'] for arm in arms),
        })
    best = max(scores, key=lambda score: (score['delivery_passes'], score['net_contribution']))
    return best['config'], scores


def apply_route(row, config):
    choice = mode(row, config)
    metrics = {key: value for key, value in row['arms'][choice].items()
               if key not in ('trace', 'shared_B_prefix_ticks')}
    return {**row, 'routed_mode': choice, 'arms': {**row['arms'], 'routed': metrics}}


def test_pair(case, nominal, bank, settle, config):
    row = paired(case, nominal, bank, settle)
    market = make_market(case, nominal)
    expanded = combined_arm(case, market, bank, settle, expanded_pacing)
    row = apply_route(pack_pair(case, {**row['arms'], 'expanded': expanded}), config)

    selected = None

    def pacing(visible, event, reference):
        nonlocal selected
        if selected is None:
            selected = (expanded_pacing if allows_expansion(event, reference, config)
                        else partial(adaptive_pacing, threshold=THRESHOLD))
        return selected(visible, event, reference)

    routed = combined_arm(case, market, bank, settle, pacing)
    chosen = row['arms'][row['routed_mode']]
    prefix = row['arms']['B']['trace'][:chosen.get('shared_B_prefix_ticks', 0)]
    if routed != {**row['arms']['routed'], 'trace': prefix + chosen['trace']}:
        raise ValueError('causal routing replay differs from the chosen mode')
    return row


def summarize(rows, controls):
    arms = totals(rows, (*controls, 'routed'))
    strongest = max(controls, key=lambda name: arms[name]['net_contribution'])
    strongest_net = arms[strongest]['net_contribution']
    eligible_net = []
    calls = 0
    for row in rows:
        fires = row['routed_mode'] == 'expanded'
        calls += fires
        options = MODES if fires else ('combined',)
        eligible = [row['arms'][name]['net_contribution'] for name in options
                    if fits_gate(row['arms'][name], row['minimum_impressions'])]
        if eligible:
            eligible_net.append(max(eligible))
    headroom = fsum(eligible_net) - strongest_net if len(eligible_net) == len(rows) else None
    return {
        'cases': len(rows), 'arms': arms, 'strongest_control': strongest,
        'candidate_net_delta': arms['routed']['net_contribution'] - strongest_net,
        'positive_gate': arms['routed']['delivery_passes'] == len(rows)
        and arms['routed']['net_contribution'] > strongest_net,
        'nonoutage': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], arms)
                      for scenario in ('healthy', 'report_delay')},
        'routing_bound': {
            'triggered_events': calls, 'eligible_cases': len(eligible_net),
            'net_headroom_over_strongest_control': headroom,
            'optimistic_break_even_per_trigger': headroom / calls if calls and headroom and headroom > 0 else None,
        },
    }


def generate(bank, identity):
    from scenario_market import generate_market, run_episode

    def panel(seeds, replay):
        for seed in seeds:
            nominal = generate_market(seed, 'nominal')
            for case in cases((seed,)):
                yield replay(case, nominal, bank, run_episode)

    trials = list(panel(DEVELOPMENT, replay_development))
    config, scores = fit(trials)
    development = [apply_route(row, config) for row in trials]
    test = list(panel(TEST, partial(test_pair, config=config)))
    return {
        'iteration': 44, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Tested one visible recovery trigger for a higher bid cap on the frozen combined rule.',
        'prior_iteration': 'reports/iteration-43-generator.json',
        'contract': 'generator-recovery-pacing-v5', 'source': 'synthetic',
        'identity': identity, 'policy_seed': POLICY_SEED,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'gate': 'At least 98% of each A and B impression count in every case, zero hard overruns, '
                'and strictly more pooled mature net contribution than every control.',
        'controls': CONTROLS, 'recovery_multiplier_menu': MENU, 'adaptive_threshold': THRESHOLD,
        'reserve_target': RESERVE, 'trial_multiplier': PROBE,
        'mode_identity': {'combined': 'frozen Stage 42 rule with the shared menu capped at 2x',
                          'expanded': 'same reserve, trial and adaptive budget test with the full menu'},
        'trace_contract': 'Prepend shared_B_prefix_ticks from B when present. For routed, follow '
                          'routed_mode, selected once at the common first post-trial observation.',
        'trigger_contract': 'Current positive opportunities relative to mean opportunities on prior '
                            'resume ticks at most the load limit, and remaining budget fraction at least '
                            'the reserve ratio times remaining time fraction. The route uses current and '
                            'past visible inputs only. The chosen mode then applies its per-tick budget rule.',
        'routing_bound_scope': 'At triggered events choose using mature settlement between the two modes '
                               'with the shared prefix. Else keep combined. Count all triggers for costs.',
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST,
        'fit_order': ['most delivery and budget passes', 'highest pooled contribution', 'first grid entry'],
        'development_threshold_scores': scores, 'frozen_config': config,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery-routing contract'},
        'development': development, 'test': test,
        'development_summary': summarize(development, ('A', 'B', *MODES)),
        'test_summary': summarize(test, CONTROLS),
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
                raise ValueError('recovery routing report differs from replay')
            print('Verified recovery routing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
