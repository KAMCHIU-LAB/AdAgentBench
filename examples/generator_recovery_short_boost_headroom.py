"""Bound post-trial delivery and contribution on the Stage 60 short-boost misses."""

import argparse
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_short_boost import (
    CANDIDATE, CAP, CONTROL, PRIOR as STAGE_59, SWITCH_STEP, delayed_multiplier, generate as replay,
)
from examples.generator_recovery_tick_boost import metrics
from examples.generator_recovery_trial_headroom import bound
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-60-generator.json')
SOURCE = 'https://arxiv.org/html/2605.27811v1'
BOUNDS = ('actual_quotes', 'quote_envelope')


def audit(row, market, bank, settle, proposal_cap):
    candidate = row['arms'][CANDIDATE]
    start = candidate['event']['step']
    trial = start - 1
    fixed = run_arm(
        Case(**row['case']), market, bank.make('generator_feedback', POLICY_SEED), settle,
        reserve_rule=partial(delayed_multiplier, start=SWITCH_STEP),
        probe_multiplier=CAP, multiplier=CAP,
    )
    trace = fixed['trace']
    if (fixed['event'] != candidate['event'] or trace[:start] != candidate['trace'][:start]
            or trace[trial]['health_action'] != 'probe'
            or [tick['health_action'] for tick in trace] !=
            [tick['health_action'] for tick in candidate['trace']]):
        raise ValueError('fixed 3x suffix differs before the post-trial decision')
    floor = row['minimum_impressions']
    bounds = bound(market, fixed, floor, trial, start, proposal_cap)
    return {
        'case': row['case'], 'minimum_impressions': floor, 'trial_step': trial,
        'arms': {name: metrics(arm) for name, arm in row['arms'].items()},
        'fixed_suffix': {**metrics(fixed), 'first_step': start, 'trace': trace[start:]},
        'bounds': bounds,
        'remaining_shortfall': {name: max(0, floor - bounds[name]['whole_case_maximum_impressions'])
                                for name in BOUNDS},
    }


def compare(nets, remainder, strongest_net):
    delta = fsum([*remainder, *nets]) - strongest_net if None not in nets else None
    return {
        'delivery_passes': len(remainder) + sum(net is not None for net in nets),
        'net_delta_at_floor': delta,
        'joint_gate_pass': delta is not None and delta > 0,
    }


def summarize(misses, other_rows, strongest_net):
    unchanged = [row['arms'][CANDIDATE]['net_contribution'] for row in other_rows]
    hindsight = [max(arm['net_contribution'] for arm in row['arms'].values()
                     if fits_gate(arm, row['minimum_impressions'])) for row in other_rows]
    fixed = [row['fixed_suffix']['net_contribution']
             if fits_gate(row['fixed_suffix'], row['minimum_impressions']) else None for row in misses]
    summaries = {'fixed_suffix': {
        **compare(fixed, unchanged, strongest_net),
        'actual_net_delta': fsum([*unchanged, *(row['fixed_suffix']['net_contribution'] for row in misses)])
        - strongest_net,
    }}
    for name in BOUNDS:
        nets = [row['bounds'][name]['whole_case_net_ceiling_at_floor'] for row in misses]
        summaries[name] = {
            'keep_short_boost_elsewhere': compare(nets, unchanged, strongest_net),
            'best_feasible_archived_arm_elsewhere': compare(nets, hindsight, strongest_net),
        }
    return {
        'cases': len(misses) + len(other_rows), 'audited_cases': len(misses),
        'strongest_control_net': strongest_net,
        'unchanged_short_boost_net': fsum(unchanged), 'hindsight_archived_net': fsum(hindsight),
        **summaries,
    }


def generate(stage59, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage59, bank, identity)) != dumps(prior):
        raise ValueError('stage 60 report differs from replay')

    proposal_cap = float(bank._load_generator().cap.item())
    misses, other_rows = [], []
    for row in prior['development']:
        if fits_gate(row['arms'][CANDIDATE], row['minimum_impressions']):
            other_rows.append(row)
            continue
        case = Case(**row['case'])
        market = make_market(case, generate_market(case.seed, 'nominal'))
        misses.append(audit(row, market, bank, run_episode, proposal_cap))
    if len(misses) != 2:
        raise ValueError('expected two short-boost misses on the Stage 60 development panel')

    strongest_net = prior['development_summary']['arms'][CONTROL]['net_contribution']
    return {
        'iteration': 61, 'outcome': 'experiment', 'contract': 'generator-recovery-short-boost-headroom-v1',
        'summary': 'Audited post-trial delivery and mature net headroom on the two Stage 60 short-boost misses.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': prior['development_seeds'], 'frozen_proposal_cap': proposal_cap,
        'scope': 'Two known misses in the Stage 60 public development panel. No independent reserved evaluation.',
        'trace_contract': 'The fixed suffix shares the archived short-boost trace up to first_step (exclusive). '
                          'All Stage 60 arm traces remain in the control report.',
        'bounds_contract': 'Freeze the settled trial prefix and budget. Use finalized prices and mature '
                           'conversions to allow arbitrary affordable suffix purchases, first at the realized '
                           'fixed 3x quotes, then up to 3x the frozen proposal cap. The latter bounds '
                           'feedback-dependent proposals. Maximum delivery and maximum net can use different '
                           'subsets. Both bounds are evaluator-only.',
        'panel_contract': 'Compare to the strongest frozen rule on all 20 cases. Outside the two known misses '
                          'keep the short-boost rule, or for an optimistic diagnostic choose the highest-net '
                          'feasible archived arm in hindsight. Neither comparison identifies events prospectively.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the short-boost headroom contract'},
        'misses': misses, 'development_summary': summarize(misses, other_rows, strongest_net),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_59, PRIOR))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('short-boost headroom report differs from replay')
            print('Verified short-boost headroom report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
