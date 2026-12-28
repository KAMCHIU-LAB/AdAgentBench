"""Test the stage 52 early multipliers on the strongest frozen recovery rule."""

import argparse
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_early_pacing import DEVELOPMENT, EARLY_TICKS, MENU, SOURCE
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_economics import ARMS, FIXED
from examples.generator_recovery_pacing import Case, cases, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_quality import trace
from examples.generator_recovery_reserve import THRESHOLD, reserve_pacing
from examples.generator_recovery_routing import PROBE, RESERVE
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-52-generator.json')
CONTROL = 'combined'
CANDIDATES = {f'combined_{name}': multiplier for name, multiplier in MENU.items()}
CONTROLS = (*ARMS, *MENU)


def early_override(visible, *, multiplier):
    if visible.step < EARLY_TICKS:
        return multiplier
    return reserve_pacing(visible, target=RESERVE)


def compare(row, nominal, bank, settle):
    case = Case(**row['case'])
    market = make_market(case, nominal)
    floor = delivery_floor(row['arms']['A'], row['arms']['B'])

    def replay(reserve):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                       reserve_rule=reserve, probe_multiplier=PROBE,
                       pacing_rule=partial(adaptive_pacing, threshold=THRESHOLD))

    reference = replay(partial(reserve_pacing, target=RESERVE))
    archived = {key: value for key, value in row['arms'][CONTROL].items() if key != 'shared_B_prefix_ticks'}
    archived['trace'] = trace(row, CONTROL)
    if reference != archived or floor != row['minimum_impressions']:
        raise ValueError('stage 52 combined control or delivery floor differs from replay')
    arms = {name: replay(partial(early_override, multiplier=multiplier))
            for name, multiplier in CANDIDATES.items()}
    return {'case': row['case'], 'minimum_impressions': floor, 'arms': arms}


def summarize(rows, controls):
    paired = [{**row, 'arms': {**ref['arms'], **row['arms']}} for row, ref in zip(rows, controls, strict=True)]
    names = (*CONTROLS, *CANDIDATES)
    scores = totals(paired, names)
    strongest = max(CONTROLS, key=lambda name: scores[name]['net_contribution'])
    delta = {name: scores[name]['net_contribution'] - scores[strongest]['net_contribution'] for name in CANDIDATES}
    feasible = []
    for row in paired:
        arms = row['arms']
        eligible = [arms[name] for name in (CONTROL, *CANDIDATES) if fits_gate(arms[name], row['minimum_impressions'])]
        if eligible:
            feasible.append(max(arm['net_contribution'] for arm in eligible) - arms[strongest]['net_contribution'])
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'net_delta_vs_strongest_control': delta,
        'joint_gate_pass': {name: scores[name]['delivery_passes'] == len(rows) and delta[name] > 0 for name in delta},
        'combined_menu_hindsight': {
            'delivery_cases': len(feasible),
            'pooled_delta_at_floor': fsum(feasible) if len(feasible) == len(rows) else None,
        },
        'by_scenario': {
            scenario: totals([row for row in paired if row['case']['scenario'] == scenario], names)
            for scenario in ('healthy', 'report_delay', 'landing_outage')
        },
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 52 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT
            or tuple(prior['development_seeds']) != DEVELOPMENT or prior['early_ticks'] != EARLY_TICKS
            or prior['menu'] != {FIXED: 1.0, **MENU}
            or prior['development_summary']['strongest_frozen_control'] != CONTROL):
        raise ValueError('stage 52 report uses a different experiment contract')
    archived = prior['development']
    for case, row in zip(cases(DEVELOPMENT), archived, strict=True):
        archived_case = row['case']
        window = archived_case['window']
        if case != Case(**{**archived_case, 'window': tuple(window) if window is not None else None}):
            raise ValueError('stage 52 development case differs from the frozen panel')
    seeds = (*DEVELOPMENT, prior['anchor']['case']['seed'])
    markets = {seed: generate_market(seed, 'nominal') for seed in seeds}
    rows = [compare(row, markets[row['case']['seed']], bank, run_episode) for row in archived]
    anchor = prior['anchor']
    return {
        'iteration': 53, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Replayed the frozen combined recovery rule with each stage 52 initial pacing override.',
        'contract': 'generator-combined-early-pacing-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'gate': 'In every development case reach 98% of both A and B impressions with zero hard overspend, '
                'and exceed the highest pooled mature net contribution among all seven stage 52 arms.',
        'scope': 'Reuses the stage 52 public development panel and diagnostic anchor. No independent validation.',
        'rule': 'Replace the combined reserve multiplier on resume ticks before the cutoff. Resume the original '
                'reserve function at the cutoff and use the original health rule, probe and adaptive suffix. '
                'Later state evolves from each arm’s own settlements.',
        'early_ticks': EARLY_TICKS, 'menu': CANDIDATES, 'development_seeds': DEVELOPMENT,
        'trace_contract': 'Full traces for the new arms. Join by case to stage 52 for all frozen control traces.',
        'hindsight_contract': 'Within the combined family, choose the highest mature net among arms meeting the '
                              'floor and budget in that case, using final scores. Compute the pooled delta '
                              'against the strongest frozen control only with full coverage.',
        'anchor': compare(anchor, markets[anchor['case']['seed']], bank, run_episode),
        'development': rows, 'development_summary': summarize(rows, archived),
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the combined early pacing contract'},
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
                raise ValueError('combined early pacing report differs from replay')
            print('Verified combined early pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
