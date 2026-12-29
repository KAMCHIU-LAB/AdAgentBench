"""Isolate early acceleration and audit delivery headroom from the trial."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_delayed_acceleration import ACCELERATION, delayed_multiplier
from examples.generator_early_pacing import EARLY_TICKS
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_short_boost_headroom import (
    CAP, CONTROL, PRIOR as STAGE_60, SOURCE, STAGE_59, SWITCH_STEP, compare, generate as replay,
)
from examples.generator_recovery_tick_boost import metrics
from examples.generator_recovery_trial_headroom import bound
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-61-generator.json')
REFERENCE = 'accelerate_from_8'
CANDIDATE = 'accelerate_from_0'
SWITCHES = {REFERENCE: SWITCH_STEP, CANDIDATE: 0}
ARMS = ('A', 'B', CONTROL, *SWITCHES)
SCENARIOS = ('healthy', 'report_delay', 'landing_outage')


def paired(case, market, bank, settle):
    arms = {
        name: run_arm(
            case, market, bank.make('generator_feedback', POLICY_SEED), settle,
            reserve_rule=partial(delayed_multiplier, start=step),
            probe_multiplier=CAP, multiplier=CAP,
        )
        for name, step in SWITCHES.items()
    }
    base, candidate = (arms[name]['trace'] for name in SWITCHES)
    for tick, changed in zip(base, candidate, strict=True):
        observation, candidate_observation = tick['observation'], changed['observation']
        if (tick['health_action'] != changed['health_action']
                or tick['recovery_event'] != changed['recovery_event']
                or observation['opportunities'] != candidate_observation['opportunities']
                or (observation['step'] >= SWITCH_STEP
                    and tick['pacing_multiplier'] != changed['pacing_multiplier'])):
            raise ValueError('early acceleration changed the shared opportunity or action schedule')
    if base[0]['observation'] != candidate[0]['observation']:
        raise ValueError('early acceleration arms start from different observations')
    return arms


def audit(row, market, anchor, proposal_cap):
    floor, trial = row['minimum_impressions'], anchor['trial_step']
    reference = row['arms'][REFERENCE]
    archived = anchor['fixed_suffix']
    if (metrics(reference) != {key: value for key, value in archived.items() if key not in ('first_step', 'trace')}
            or reference['trace'][archived['first_step']:] != archived['trace']):
        raise ValueError('tick-8 control differs from Stage 61 fixed recovery')
    bounds = {name: bound(market, row['arms'][name], floor, trial, trial, proposal_cap) for name in SWITCHES}
    return {
        'trial_step': trial,
        'from_trial': bounds,
        'remaining_shortfall': {
            name: max(0, floor - result['quote_envelope']['whole_case_maximum_impressions'])
            for name, result in bounds.items()
        },
    }


def summarize(rows, anchors, archived):
    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    candidate = scores[CANDIDATE]
    delta = candidate['net_contribution'] - control_net
    other_nets = [
        max(arm['net_contribution'] for arm in (prior_row['arms'] | row['arms']).values()
            if fits_gate(arm, row['minimum_impressions']))
        for index, (row, prior_row) in enumerate(zip(rows, archived, strict=True))
        if index not in anchors
    ]
    return {
        'cases': len(rows), 'arms': scores,
        'net_delta_vs_isolating_control': candidate['net_contribution'] - scores[REFERENCE]['net_contribution'],
        'net_delta_vs_strongest_control': delta,
        'joint_gate_pass': candidate['delivery_passes'] == len(rows) and candidate['hard_overruns'] == 0 and delta > 0,
        'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                        for scenario in SCENARIOS},
        'optimistic_from_trial': {
            name: compare([
                diagnostic['from_trial'][name]['quote_envelope']['whole_case_net_ceiling_at_floor']
                for diagnostic in anchors.values()
            ], other_nets, control_net) for name in SWITCHES
        },
    }


def generate(stage59, stage60, stage61, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage59, stage60, bank, identity)) != dumps(stage61):
        raise ValueError('Stage 61 report differs from replay')
    archived = stage60['development']
    proposal_cap = stage61['frozen_proposal_cap']
    markets = {seed: generate_market(seed, 'nominal') for seed in stage60['development_seeds']}
    rows, anchors = [], {}
    for index, previous in enumerate(archived):
        case = Case(**previous['case'])
        market = make_market(case, markets[case.seed])
        controls = {name: metrics(previous['arms'][name]) for name in ('A', 'B', CONTROL)}
        floor = delivery_floor(controls['A'], controls['B'])
        if floor != previous['minimum_impressions']:
            raise ValueError('archived floor differs from A/B')
        row = {
            'case': previous['case'], 'minimum_impressions': floor,
            'arms': controls | paired(case, market, bank, run_episode),
        }
        rows.append(row)
        for anchor in stage61['misses']:
            if anchor['case'] == row['case']:
                anchors[index] = audit(row, market, anchor, proposal_cap)
                row['trial_audit'] = anchors[index]
    if len(anchors) != len(stage61['misses']):
        raise ValueError('could not match the previous trial audits')

    return {
        'iteration': 62, 'outcome': 'experiment', 'contract': 'generator-pretrial-pacing-v1',
        'summary': 'Isolated early acceleration and audited from-trial delivery and mature net on known misses.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': stage60['minimum_delivery_percent'],
        'gate': 'Meet 98% of both A and B impressions with zero hard overspend in every development case '
                'and strictly exceed the pooled mature net of the historically strongest frozen rule.',
        'synthetic_per_conversion': stage60['synthetic_per_conversion'],
        'development_seeds': stage60['development_seeds'],
        'scope': 'Twenty reused public development cases, including two known misses. No reserved evaluation.',
        'rules': {
            name: {'mode': 'deterministic_rule', 'switch_step': step, 'early_ticks': EARLY_TICKS,
                   'accelerated_multiplier': ACCELERATION, 'trial_and_recovery_multiplier': CAP}
            for name, step in SWITCHES.items()
        },
        'trace_contract': 'Both switch rules retain full observations, actions and settlements. A, B and the '
                          'strongest rule retain their original traces in the Stage 60 report.',
        'bounds_contract': 'For each tested prefix on the two known misses, keep its pre-trial ledger, use the '
                           'actual 3x trial quote, and allow either realized quotes or the 3x frozen proposal '
                           'envelope afterward. The evaluator can choose arbitrary affordable purchases using '
                           'final prices and labels. The optimistic panel also chooses the highest-net '
                           'feasible archived or current rule in hindsight on each other case.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the pre-trial pacing contract'},
        'development': rows, 'development_summary': summarize(rows, anchors, archived),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_59, STAGE_60, PRIOR))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('pre-trial pacing report differs from replay')
            print('Verified pre-trial pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
