"""Replay early pacing while holding the health rule and recovery multipliers fixed."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_economics import ARMS, CAP, FIXED, audit, paired
from examples.generator_recovery_pacing import MARGIN, cases, dumps, make_market, run_arm
from examples.generator_recovery_quality import trace
from examples.generator_recovery_reach import ANCHOR, SOURCE, weight_cap_bound
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-51-generator.json')
DEVELOPMENT = (27901, 27917)
EARLY_TICKS = 16
MENU = {'early_reserve': 0.8, 'early_acceleration': 1.25}


def early_pacing(visible, *, multiplier):
    return multiplier if visible.step < EARLY_TICKS else 1.0


def compare(case, nominal, bank, settle):
    row = paired(case, nominal, bank, settle)
    market = make_market(case, nominal)
    arms = row['arms']
    fixed = trace(row, FIXED)
    for name, multiplier in MENU.items():
        arm = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                      probe_multiplier=CAP, multiplier=CAP,
                      reserve_rule=partial(early_pacing, multiplier=multiplier))
        if any(
            (tick['health_action'], tick['recovery_event']) != (ref['health_action'], ref['recovery_event'])
            or tick['pacing_multiplier'] != (multiplier if step < EARLY_TICKS else ref['pacing_multiplier'])
            for step, (tick, ref) in enumerate(zip(arm['trace'], fixed, strict=True))
        ):
            raise ValueError('early pacing changed the health or recovery action schedule')
        arms[name] = arm
    return row, market


def anchor_bounds(row, market, proposal_cap, control):
    result = {}
    for name in (FIXED, *MENU):
        arm = {**row['arms'][name], 'trace': trace(row, name)}
        settled = audit(market, arm, row['minimum_impressions'])
        bound = weight_cap_bound(market, arm, settled, proposal_cap)
        best = bound['best_feasible']
        ceiling = (settled['prefix_mature_conversions'] * MARGIN - settled['prefix_spend']
                   + best['net_contribution'] if best is not None else None)
        result[name] = {
            'settled_trial_prefix': settled,
            'weight_cap_quotes': bound,
            'weight_cap_case_net_ceiling_at_floor': ceiling,
            'net_headroom_vs_stage_51_control': ceiling - control['net_contribution'] if ceiling is not None else None,
        }
    return result


def summarize(rows):
    names = (*ARMS, *MENU)
    scores = totals(rows, names)
    strongest = max(ARMS, key=lambda name: scores[name]['net_contribution'])
    delta = {name: scores[name]['net_contribution'] - scores[strongest]['net_contribution'] for name in MENU}
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'net_delta_vs_strongest_control': delta,
        'joint_gate_pass': {name: scores[name]['delivery_passes'] == len(rows) and delta[name] > 0 for name in MENU},
        'by_scenario': {
            scenario: totals([row for row in rows if row['case']['scenario'] == scenario], names)
            for scenario in ('healthy', 'report_delay', 'landing_outage')
        },
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 51 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT):
        raise ValueError('stage 51 report uses a different generator or delivery contract')
    anchor, market = compare(ANCHOR, generate_market(ANCHOR.seed, 'nominal'), bank, run_episode)
    fixed = {key: value for key, value in anchor['arms'][FIXED].items() if key != 'shared_B_prefix_ticks'}
    fixed['trace'] = trace(anchor, FIXED)
    if (prior['case'] != json.loads(json.dumps(anchor['case']))
            or anchor['minimum_impressions'] != prior['minimum_impressions']
            or fixed != prior['fixed']):
        raise ValueError('stage 51 anchor differs from fixed 3x replay')
    strongest = prior['strongest_frozen_control']
    control = anchor['arms'][strongest]
    proposal_cap = float(bank._load_generator().cap.item())
    bounds = anchor_bounds(anchor, market, proposal_cap, control)
    if (proposal_cap != prior['frozen_proposal_cap']
            or bounds[FIXED]['weight_cap_quotes'] != prior['weight_cap_quotes']
            or control['net_contribution'] != prior['control_scores'][strongest]['net_contribution']):
        raise ValueError('stage 51 frozen-cap anchor bound differs from replay')
    del anchor['audit']
    rows = []
    for seed in DEVELOPMENT:
        nominal = generate_market(seed, 'nominal')
        for case in cases((seed,)):
            row, _ = compare(case, nominal, bank, run_episode)
            del row['audit']
            rows.append(row)
    return {
        'iteration': 52, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Replayed early budget reserve and acceleration before identical health and recovery rules.',
        'contract': 'generator-early-pacing-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': prior['synthetic_per_conversion'], 'gate': prior['gate'],
        'scope': 'Stage 51 diagnostic anchor plus a new public development panel. No independent validation.',
        'rule': 'Apply the configured initial multiplier on resume ticks before the cutoff. Beyond it use the '
                'fixed control schedule: normal bids until visible degradation, pause, then 3x probe and suffix. '
                'Early pacing uses only the visible tick and the fixed multiplier.',
        'early_ticks': EARLY_TICKS, 'menu': {FIXED: 1.0, **MENU}, 'development_seeds': DEVELOPMENT,
        'trace_contract': 'Prepend shared_B_prefix_ticks from B when present. All other arms have full traces.',
        'bound_contract': 'Keep each arm’s own settled trial prefix. Relax suffix eligibility to the frozen '
                          'weight cap times 3 and allow arbitrary purchases using evaluator-only final prices '
                          'and mature conversions. Compare ceilings to the same Stage 51 frozen control.',
        'anchor': anchor, 'anchor_reference': strongest, 'anchor_bounds': bounds,
        'development': rows, 'development_summary': summarize(rows),
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the early pacing contract'},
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
                raise ValueError('early pacing report differs from replay')
            print('Verified early pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
