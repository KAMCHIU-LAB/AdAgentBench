"""Isolate budget reserve and first-healthy trial size on the frozen generator."""

import argparse
from dataclasses import asdict
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_headroom import delivery_bound
from examples.generator_recovery_pacing import (
    Case, cases, delivery_floor, dumps, fits_gate, make_market, run_arm,
)
from examples.generator_recovery_reserve import THRESHOLD, reserve_pacing
from examples.generator_recovery_routing import MENU, PROBE, RESERVE, SOURCE, expanded_pacing
from examples.generator_supervision import (
    DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED, REFUNDS, REVENUE,
    generator_root, load_upstream,
)

PRIOR = Path('reports/iteration-45-generator.json')
ANCHOR = Case(27239, 'landing_outage', (16, 32), 2)
DEVELOPMENT = (27311, 27329)
TEST = (27409, 27431, 27449)
TRIALS = (1.0, 2.0, 3.0)
CONTROLS = ('A', 'B', 'combined', 'expanded', 'fixed_after_trial', 'early_above_cap')
CANDIDATES = ('no_reserve', 'larger_trial', 'both')
NAMES = (*CONTROLS, *CANDIDATES)


def replay(case, nominal, bank, settle, trial_options):
    market = make_market(case, nominal)

    def run(**options):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **options)

    def supervised(reserve, trial, pacing):
        return run(reserve_rule=partial(reserve_pacing, target=RESERVE) if reserve else None,
                   probe_multiplier=trial, pacing_rule=pacing)

    a, b = run(original=True), run()
    expanded = supervised(True, PROBE, expanded_pacing)
    return market, {
        'A': a, 'B': b, 'expanded': expanded,
        'combined': supervised(True, PROBE, partial(adaptive_pacing, threshold=THRESHOLD)),
        'fixed_after_trial': supervised(True, PROBE, lambda *_: MENU[-1]),
        'early_above_cap': supervised(False, 1.0, lambda *_: MENU[-1]),
        'no_reserve': supervised(False, PROBE, expanded_pacing),
    }, {
        trial: supervised(True, trial, expanded_pacing) if expanded['event'] else expanded
        for trial in trial_options
    }, lambda trial: supervised(False, trial, expanded_pacing)


def trial_bounds(market, arm):
    event = arm['event']
    if event is None:
        return None
    step = event['step'] - 1
    trial = arm['trace'][step]
    if trial['health_action'] != 'probe':
        raise ValueError('recovery event must follow the trial')
    bound = partial(delivery_bound, market.batches, market.cpas, arm['trace'])
    return {
        'before_trial': bound(step), 'after_trial': bound(step + 1),
        'trial_impressions': trial['settlement']['wins'], 'trial_spend': trial['settlement']['spend'],
    }


def pack(case, evaluation, trial):
    market, controls, options, both = evaluation
    if market.opponent is not None:
        raise ValueError('delivery bounds require fixed clearing prices')
    arms = {**controls, 'larger_trial': options[trial], 'both': both(trial)}
    base = arms['B']['trace']
    for left, right in (('expanded', 'larger_trial'), ('no_reserve', 'both')):
        event = arms[left]['event']
        stop = event['step'] - 1 if event else len(base)
        a, b = arms[left]['trace'], arms[right]['trace']
        if a[:stop] != b[:stop] or (event and a[stop]['observation'] != b[stop]['observation']):
            raise ValueError('trial arms must share all information at the trial decision')
    recorded = {}
    for name, arm in arms.items():
        if name in ('A', 'B'):
            recorded[name] = arm
            continue
        prefix = next((i for i, (a, b) in enumerate(zip(base, arm['trace'], strict=True))
                       if a != b), len(base))
        recorded[name] = {**arm, 'shared_B_prefix_ticks': prefix, 'trace': arm['trace'][prefix:]}
    return {
        'case': asdict(case), 'minimum_impressions': delivery_floor(arms['A'], arms['B']),
        'arms': recorded,
        'bounds': {name: trial_bounds(market, arms[name]) for name in ('combined', 'expanded', *CANDIDATES)},
    }


def summarize(rows):
    scores = totals(rows, NAMES)
    strongest = max(CONTROLS, key=lambda name: scores[name]['net_contribution'])
    strongest_net = scores[strongest]['net_contribution']
    delta = {name: scores[name]['net_contribution'] - strongest_net for name in CANDIDATES}

    # Routing at the first visible healthy tick can change the trial, with the reserve fixed.
    picks = []
    for row in rows:
        eligible = [row['arms'][name]['net_contribution'] for name in ('expanded', 'larger_trial')
                    if fits_gate(row['arms'][name], row['minimum_impressions'])]
        if eligible:
            picks.append(max(eligible))
    recovery_events = sum(row['bounds']['expanded'] is not None for row in rows)
    best_rule_net = max(score['net_contribution'] for score in scores.values())
    headroom = fsum(picks) - best_rule_net if len(picks) == len(rows) else None
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'candidate_net_delta': delta,
        'positive_gate': {name: scores[name]['delivery_passes'] == len(rows) and delta[name] > 0
                          for name in CANDIDATES},
        'post_trial_bound_passes': {
            name: sum(row['bounds'][name]['after_trial']['maximum_impressions'] >= row['minimum_impressions']
                      for row in rows if row['bounds'][name]) for name in ('expanded', *CANDIDATES)
        },
        'nonoutage': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], NAMES)
                      for scenario in ('healthy', 'report_delay')},
        'trial_routing_bound': {
            'eligible_cases': len(picks), 'recovery_events': recovery_events,
            'net_headroom_over_best_rule': headroom,
            'optimistic_break_even_per_recovery': (
                headroom / recovery_events if recovery_events and headroom is not None and headroom > 0 else None
            ),
        },
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if prior['iteration'] != 45 or prior['identity'] != identity:
        raise ValueError('stage 45 replay uses a different generator identity')

    def panel(seeds, options):
        for seed in seeds:
            nominal = generate_market(seed, 'nominal')
            for case in cases((seed,)):
                yield case, replay(case, nominal, bank, run_episode, options)

    development = list(panel(DEVELOPMENT, TRIALS))
    scores = []
    for value in TRIALS:
        arms = [(options[value], delivery_floor(controls['A'], controls['B']))
                for _, (_, controls, options, _) in development]
        scores.append({'trial': value, 'delivery_passes': sum(fits_gate(arm, floor) for arm, floor in arms),
                       'net_contribution': fsum(arm['net_contribution'] for arm, _ in arms)})
    trial = max(scores, key=lambda score: (score['delivery_passes'], score['net_contribution']))['trial']
    dev = [pack(case, evaluation, trial) for case, evaluation in development]
    test = [pack(case, evaluation, trial) for case, evaluation in panel(TEST, (trial,))]
    nominal = generate_market(ANCHOR.seed, 'nominal')
    anchor = pack(ANCHOR, replay(ANCHOR, nominal, bank, run_episode, (trial,)), trial)
    anchor_key = {**asdict(ANCHOR), 'window': list(ANCHOR.window)}
    old_anchor = next(row for row in prior['test'] if row['case'] == anchor_key)
    if (anchor['minimum_impressions'] != old_anchor['minimum_impressions']
            or anchor['bounds']['combined']['after_trial'] != old_anchor['bounds']['combined_after_trial']):
        raise ValueError('stage 45 trial bound did not reproduce')
    return {
        'iteration': 46, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Ablated the reserve and first-healthy trial size with frozen post-trial pacing.',
        'contract': 'generator-recovery-trial-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'controls': CONTROLS, 'candidates': CANDIDATES,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT, 'gate': prior['gate'],
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'arm_identity': {
            'A': 'generator_feedback', 'B': 'health_telemetry_rule',
            'combined': 'stage 44 combined', 'expanded': 'stage 44 expanded',
            'fixed_after_trial': 'stage 45 fixed 3x with the reserve and standard trial',
            'early_above_cap': 'stage 43 fixed 3x after a 1x trial without reserve',
            'no_reserve': 'expanded without reserve', 'larger_trial': 'expanded with the frozen larger trial',
            'both': 'expanded without reserve and with the frozen larger trial',
        },
        'reserve_target': RESERVE, 'standard_trial_multiplier': PROBE, 'post_trial_multiplier_menu': MENU,
        'post_trial_adaptive_threshold': THRESHOLD,
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST, 'development_trial_scores': scores,
        'fit_order': ['most development delivery and budget passes with reserve fixed',
                      'highest pooled development contribution', 'first trial in menu order'],
        'frozen_trial_multiplier': trial,
        'trace_contract': 'Prepend shared_B_prefix_ticks from B when present. A health probe uses '
                          'the configured trial bid multiplier. Later bids use the pacing multiplier.',
        'bound_scope': 'Preserve the settled prefix before or after trial, then buy the cheapest '
                       'remaining opportunities. Evaluator only. Relaxes clearing order and bid reach.',
        'routing_bound_scope': 'In hindsight choose between expanded and larger_trial at every '
                               'first visible healthy tick with a shared pre-trial history. Charge every '
                               'recovery event and compare against the best pooled rule.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery trial contract'},
        'anchor': anchor, 'development': dev, 'test': test,
        'development_summary': summarize(dev), 'test_summary': summarize(test),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(json.loads(PRIOR.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery trial report differs from replay')
            print('Verified recovery trial report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
