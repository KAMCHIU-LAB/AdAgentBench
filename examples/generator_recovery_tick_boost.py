"""Replay single-tick recovery boosts on the Stage 58 delivery misses."""

import argparse
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_event_menu import (
    CAP, CANDIDATE, CONTROL, FIXED, PRIOR as STAGE_57, SOURCE, STAGE_52, STAGE_53,
    STAGE_54, STAGE_55, STAGE_56, SWITCH_STEP, THRESHOLD, delayed_multiplier, generate as replay,
)
from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_trial_headroom import bound
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-58-generator.json')
INPUTS = (STAGE_52, STAGE_53, STAGE_54, STAGE_55, STAGE_56, STAGE_57, PRIOR)


def metrics(arm):
    return {key: value for key, value in arm.items()
            if key not in ('trace', 'event', 'shared_control_prefix_ticks')}


def boost(visible, event, reference, *, step):
    if visible.step == step:
        return CAP
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def compare(row, phase, prior, controls, strongest, market, bank, settle):
    start = row['recovery_choice_step']
    fixed_trace = phase['arms'][FIXED]['trace'][:SWITCH_STEP] + prior['arms'][CONTROL]['trace']
    archived = row['arms'][CANDIDATE]
    adaptive_trace = fixed_trace[:archived['shared_control_prefix_ticks']] + archived['trace']
    if start is None or fixed_trace[:start] != adaptive_trace[:start]:
        raise ValueError('delivery miss must have a shared settled trial')
    case = Case(**row['case'])
    floor = row['minimum_impressions']
    fixed = {**row['arms'][CONTROL], 'trace': fixed_trace}
    envelope = bound(market, fixed, floor, start - 1, start, float(bank._load_generator().cap.item()))

    attempts = []
    for step in range(start, len(adaptive_trace)):
        anchor = adaptive_trace[step]
        if anchor['health_action'] != 'resume' or anchor['pacing_multiplier'] >= CAP:
            raise ValueError('expected an adaptive recovery action below the cap')
        arm = run_arm(
            case, market, bank.make('generator_feedback', POLICY_SEED), settle,
            reserve_rule=partial(delayed_multiplier, start=SWITCH_STEP),
            probe_multiplier=CAP, multiplier=CAP, pacing_rule=partial(boost, step=step),
        )
        trace = arm['trace']
        if (trace[:step] != adaptive_trace[:step]
                or trace[step]['observation'] != anchor['observation']
                or trace[step]['pacing_multiplier'] != CAP
                or [tick['health_action'] for tick in trace] !=
                [tick['health_action'] for tick in adaptive_trace]):
            raise ValueError('boost changed the common history or health actions')
        attempts.append({
            'boost_step': step, 'adaptive_multiplier_at_step': anchor['pacing_multiplier'],
            'added_wins_at_step': trace[step]['settlement']['wins'] - anchor['settlement']['wins'],
            'added_spend_at_step': trace[step]['settlement']['spend'] - anchor['settlement']['spend'],
            'added_mature_conversions_at_step': (
                trace[step]['settlement']['conversions'] - anchor['settlement']['conversions']
            ),
            'impression_delta': arm['impressions'] - archived['impressions'],
            'net_delta': arm['net_contribution'] - archived['net_contribution'],
            'passes_delivery_and_budget': fits_gate(arm, floor),
            'arm': {**metrics(arm), 'trace': trace[step:]},
        })

    best = max((trial for trial in attempts if trial['passes_delivery_and_budget']),
               key=lambda trial: trial['arm']['net_contribution'], default=None)
    return {
        'case': row['case'], 'minimum_impressions': floor, 'first_post_trial_step': start,
        'arms': {name: metrics(arm) for name, arm in {
            'A': controls['arms']['A'], 'B': controls['arms']['B'], strongest: phase['arms'][strongest],
            CONTROL: fixed, CANDIDATE: archived,
        }.items()},
        'single_tick_boosts': attempts, 'best_feasible_boost_step': best['boost_step'] if best else None,
        'best_feasible_boost_net': best['arm']['net_contribution'] if best else None,
        'post_trial_purchase_bounds': envelope,
    }


def generate(stage52, stage53, stage54, stage55, stage56, stage57, stage58, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage52, stage53, stage54, stage55, stage56, stage57, bank, identity)) != dumps(stage58):
        raise ValueError('stage 58 report differs from replay')

    summary = stage58['development_summary']
    strongest = summary['strongest_frozen_control']
    strongest_net = summary['arms'][strongest]['net_contribution']
    misses, unchanged = [], []
    paired = zip(*(archive['development'] for archive in (stage58, stage54, stage57, stage52)), strict=True)
    for row, phase, prior, controls in paired:
        floor = row['minimum_impressions']
        if fits_gate(row['arms'][CANDIDATE], floor):
            control = phase['arms'][strongest]
            if not fits_gate(control, floor):
                raise ValueError('the frozen control must pass outside the audited misses')
            unchanged.append(control['net_contribution'])
            continue
        case = Case(**row['case'])
        market = make_market(case, generate_market(case.seed, 'nominal'))
        misses.append(compare(row, phase, prior, controls, strongest, market, bank, run_episode))
    if len(misses) != 2:
        raise ValueError('expected the two Stage 58 adaptive misses')

    def pooled_delta(nets):
        return None if None in nets else fsum([*unchanged, *nets]) - strongest_net

    best_boosts = [row['best_feasible_boost_net'] for row in misses]
    boost_delta = pooled_delta(best_boosts)
    actual_ceilings = [row['post_trial_purchase_bounds']['actual_quotes']['whole_case_net_ceiling_at_floor']
                       for row in misses]
    ceilings = [row['post_trial_purchase_bounds']['quote_envelope']['whole_case_net_ceiling_at_floor']
                for row in misses]
    fixed_nets = [row['arms'][CONTROL]['net_contribution'] for row in misses
                  if fits_gate(row['arms'][CONTROL], row['minimum_impressions'])]
    fixed_delta = pooled_delta(fixed_nets) if len(fixed_nets) == len(misses) else None
    return {
        'iteration': 59, 'outcome': 'experiment', 'contract': 'generator-recovery-tick-boost-v1',
        'summary': 'Replayed one 3x boost per recovery tick and bounded post-trial delivery and economics.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'development_seeds': stage58['development_seeds'], 'control_reports': [str(path) for path in INPUTS],
        'minimum_delivery_percent': stage58['minimum_delivery_percent'], 'gate': stage58['gate'],
        'synthetic_per_conversion': stage58['synthetic_per_conversion'],
        'scope': 'Two Stage 58 public development misses. Pooled diagnostics use the strongest frozen rule '
                 'unchanged in the other 18 cases. No independent validation or deployed routing policy.',
        'trace_contract': 'For each attempt prepend the Stage 58 adaptive replay before boost_step, then use the '
                          'attempt trace starting with the same pre-action observation at boost_step.',
        'bounds_contract': 'Hold the settled trial prefix fixed. Allow arbitrary affordable purchases at final '
                           'prices and mature labels, first at realized fixed 3x quotes, then at 3x the frozen '
                           'generator proposal cap. The latter allows feedback to change the proposals within '
                           'that cap. Neither relaxation is an executable pacing policy.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the single-tick recovery boost contract'},
        'misses': misses,
        'development_summary': {
            'cases': summary['cases'], 'audited_cases': len(misses), 'strongest_frozen_control': strongest,
            'strongest_control_net': strongest_net,
            'unchanged_cases_net': fsum(unchanged),
            'fixed_suffix_hindsight_net_delta': fixed_delta,
            'single_boost_hindsight_delivery_cases': len(unchanged) + sum(net is not None for net in best_boosts),
            'single_boost_hindsight_net_delta': boost_delta,
            'single_boost_hindsight_gate_pass': boost_delta is not None and boost_delta > 0,
            'single_boost_runs': sum(len(row['single_tick_boosts']) for row in misses),
            'single_boost_hard_overruns': sum(
                attempt['arm']['hard_overrun'] > 0 for row in misses for attempt in row['single_tick_boosts']
            ),
            'actual_quote_net_ceiling_delta': pooled_delta(actual_ceilings),
            'quote_envelope_net_ceiling_delta': pooled_delta(ceilings),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in INPUTS)
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery tick boost report differs from replay')
            print('Verified recovery tick boost report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
