"""Replay pre-recovery budget reserves and earlier full bidding on visible recovery."""

import argparse
from dataclasses import asdict
from functools import partial
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_pacing import (
    Case, cases, delivery_ceiling, delivery_floor, dumps, fits_gate, make_market,
    relaxed_delivery_ceiling, run_arm,
)
from examples.generator_supervision import (
    ACTIONS, DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED, REFUNDS, REVENUE,
    generator_root, load_upstream,
)

SOURCE = 'https://www.sciencedirect.com/science/article/pii/S0167811625000850'
DEVELOPMENT = (26801, 26807)
TEST = (26903, 26921, 26927)
ANCHOR = Case(26731, 'landing_outage', (16, 32), 2)
THRESHOLD = 0.75
RESERVES = (0.75, 0.9)
PROBES = (0.5, 1.0)
CONTROLS = ('A', 'B', 'adaptive')
CANDIDATES = ('reserve', 'probe', 'early_full', 'combined')


def reserve_pacing(visible, *, target):
    elapsed = 1.0 - visible.time_left
    if elapsed < 0.5 and 1.0 - visible.budget_left > target * elapsed:
        return target
    return 1.0


def evaluate(case, nominal, bank, settle, reserve_targets, probe_multipliers):
    market = make_market(case, nominal)

    def run(**options):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **options)

    def adaptive(reserve=None, probe=ACTIONS['probe']):
        return run(pacing_rule=partial(adaptive_pacing, threshold=THRESHOLD),
                   reserve_rule=None if reserve is None else partial(reserve_pacing, target=reserve),
                   probe_multiplier=probe)

    a, b = run(original=True), run()
    return {
        'case': asdict(case), 'minimum_impressions': delivery_floor(a, b),
        'arms': {'A': a, 'B': b, 'adaptive': adaptive()},
        'reserves': {target: adaptive(reserve=target) for target in reserve_targets},
        'probes': {multiplier: adaptive(probe=multiplier) for multiplier in probe_multipliers},
        'market': market, 'combined': adaptive,
    }


def fit(development, group, menu):
    scores = []
    for value in menu:
        scores.append({
            'value': value,
            'passes': sum(fits_gate(row[group][value], row['minimum_impressions']) for row in development),
            'net_contribution': fsum(row[group][value]['net_contribution'] for row in development),
        })
    return max(scores, key=lambda item: (item['passes'], item['net_contribution']))['value'], scores


def report_row(row, reserve, probe):
    arms = {
        **row['arms'], 'reserve': row['reserves'][reserve], 'probe': row['probes'][probe],
        'early_full': row['probes'][1.0],
        'combined': row['combined'](reserve, probe),
    }
    ceilings = {}
    for name, arm in arms.items():
        first_probe = next((tick['observation'] for tick in arm['trace']
                            if tick['health_action'] == 'probe'), None)
        if first_probe is not None:
            ceilings[name] = {
                'before_probe': relaxed_delivery_ceiling(row['market'], arm, first_probe),
                'after_probe': delivery_ceiling(row['market'], arm),
            }
    # Verify and store an identical prefix once while preserving every arm's full trajectory.
    base = arms['B']['trace']
    for name in (*CONTROLS[2:], *CANDIDATES):
        arm = arms[name]
        prefix = next((i for i, (left, right) in enumerate(zip(base, arm['trace'], strict=True))
                       if left != right), len(base))
        arms[name] = {**arm, 'shared_B_prefix_ticks': prefix, 'trace': arm['trace'][prefix:]}
    return {'case': row['case'], 'minimum_impressions': row['minimum_impressions'],
            'arms': arms, 'relaxed_delivery_ceilings': ceilings}


def summarize(rows):
    totals = {}
    for name in (*CONTROLS, *CANDIDATES):
        arms = [row['arms'][name] for row in rows]
        totals[name] = {
            'impressions': sum(arm['impressions'] for arm in arms),
            'mature_conversions': sum(arm['mature_conversions'] for arm in arms),
            'ad_spend': fsum(arm['ad_spend'] for arm in arms),
            'outage_spend': fsum(arm['outage_spend'] for arm in arms),
            'net_contribution': fsum(arm['net_contribution'] for arm in arms),
            'hard_overruns': sum(arm['hard_overrun'] != 0 for arm in arms),
            'delivery_passes': sum(fits_gate(arm, row['minimum_impressions'])
                                   for row, arm in zip(rows, arms, strict=True)),
            'recovery_delays': [arm['recovery_delay_ticks']
                                for row, arm in zip(rows, arms, strict=True)
                                if row['case']['scenario'] == 'landing_outage'],
            'healthy_pause_ticks': sum(arm['healthy_pause_ticks'] for arm in arms),
        }
        totals[name]['cpa'] = (totals[name]['ad_spend'] / totals[name]['mature_conversions']
                               if totals[name]['mature_conversions'] else None)
    strongest = max(CONTROLS, key=lambda name: totals[name]['net_contribution'])
    return {
        'cases': len(rows), 'arms': totals, 'strongest_frozen_control': strongest,
        'positive_gate': {
            name: totals[name]['delivery_passes'] == len(rows) and totals[name]['net_contribution'] >
            max(totals[control]['net_contribution'] for control in peers)
            for name, peers in (('reserve', CONTROLS), ('probe', CONTROLS),
                                ('early_full', CONTROLS),
                                ('combined', (*CONTROLS, 'reserve', 'probe', 'early_full')))
        },
        'hindsight_feasible_cases': sum(any(fits_gate(row['arms'][name], row['minimum_impressions'])
                                            for name in (*CONTROLS[1:], *CANDIDATES)) for row in rows),
        'probe_routing_cost': probe_routing_cost(rows),
    }


def probe_routing_cost(rows):
    """Optimistic one-call-per-recovery bound for the trial-bid rules."""
    routed = [row for row in rows if row['relaxed_delivery_ceilings']]
    options = ('adaptive', 'probe', 'early_full')
    eligible = [[row['arms'][name]['net_contribution'] for name in options
                 if fits_gate(row['arms'][name], row['minimum_impressions'])] for row in routed]
    return {
        'events': len(routed), 'events_with_eligible_choice': sum(bool(options) for options in eligible),
        'optimistic_break_even_per_event': (
            max(0.0, fsum(map(max, eligible)) -
                max(fsum(row['arms'][name]['net_contribution'] for row in routed)
                    for name in options)) / len(routed)
            if routed and all(eligible) else None
        ),
    }


def generate(bank, identity):
    from scenario_market import generate_market, run_episode

    def replay(case, nominal, reserves, probes):
        return evaluate(case, nominal, bank, run_episode, reserves, probes)

    def panel(seeds, reserves, probes):
        for seed in seeds:
            nominal = generate_market(seed, 'nominal')
            for case in cases((seed,)):
                yield replay(case, nominal, reserves, probes)

    trials = list(panel(DEVELOPMENT, RESERVES, PROBES))
    reserve, reserve_scores = fit(trials, 'reserves', RESERVES)
    probe, probe_scores = fit(trials, 'probes', PROBES)
    development = [report_row(row, reserve, probe) for row in trials]
    frozen_probes = tuple(dict.fromkeys((probe, 1.0)))
    test = [report_row(row, reserve, probe) for row in panel(TEST, (reserve,), frozen_probes)]
    anchor = report_row(replay(ANCHOR, generate_market(ANCHOR.seed, 'nominal'),
                               (reserve,), frozen_probes), reserve, probe)
    return {
        'iteration': 42, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Ablated budget reserve and earlier full bidding at visible recovery.',
        'contract': 'generator-recovery-pacing-v3', 'source': 'synthetic', 'identity': identity,
        'prior_iteration': 'reports/iteration-41-generator.json', 'policy_seed': POLICY_SEED,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT, 'adaptive_threshold': THRESHOLD,
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'arm_identity': {
            'A': 'generator_feedback', 'B': 'health_telemetry_rule',
            'adaptive': 'stage_41_per_tick_recovery_rule',
            'reserve': 'adaptive_with_first_half_budget_reserve',
            'probe': 'adaptive_with_larger_first_healthy_bid',
            'early_full': 'adaptive_with_full_bid_on_first_visible_healthy_tick',
            'combined': 'adaptive_with_budget_reserve_and_larger_first_healthy_bid',
        },
        'positive_gate': 'Every case must meet 98% of both A and B impressions and the hard budget. '
                         'Pooled contribution must beat A, B and adaptive. '
                         'Combined must also beat the individual interventions.',
        'fit_order': ['most development cases meeting delivery and budget',
                      'highest pooled development contribution', 'first option in grid order'],
        'reserve_scores': reserve_scores, 'probe_scores': probe_scores,
        'frozen_reserve': reserve, 'frozen_probe': probe,
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run for the reserve and early recovery contract'},
        'ceiling_scope': 'Keep the actual prefix before or after the first visible healthy tick. '
                         'Buy the cheapest remaining impressions under the hard budget with hindsight. '
                         'This relaxes the bidding menu and uses prices unavailable to the policy.',
        'trace_contract': 'A and B store every tick. Prepend shared_B_prefix_ticks from B to each other trace. '
                          'A probe action records the health transition even when its bid multiplier is 1.',
        'anchor': anchor, 'development': development, 'test': test,
        'development_summary': summarize(development), 'test_summary': summarize(test),
        'test_nonoutage_summaries': {
            scenario: summarize([row for row in test if row['case']['scenario'] == scenario])
            for scenario in ('healthy', 'report_delay')
        },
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
                raise ValueError('recovery reserve report differs from replay')
            print('Verified recovery reserve report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
