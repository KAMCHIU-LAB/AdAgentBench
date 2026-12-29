"""Replay a lighter trial and audit the delivery ceiling before trial settlement."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import CANDIDATES, early_override
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_recovery_trial_headroom import bound
from examples.generator_strong_control_recovery import (
    CAP, CONTROL, INPUTS, PRIOR as STAGE_65, SCENARIOS, SOURCE, STAGE_60, THRESHOLD,
    generate as replay,
)
from examples.generator_supervision import ACTIONS, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-66-generator.json')
CANDIDATE = 'lighter_trial'
ARMS = ('A', 'B', CONTROL, CANDIDATE)


def generate(archives, stage65, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(archives, stage65, bank, identity)) != dumps(prior):
        raise ValueError('Stage 66 report differs from replay')

    controls = archives[INPUTS.index(STAGE_60)]['development']
    post_trial = {row['case_index']: row for row in prior['control_misses']}
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    reserve = partial(early_override, multiplier=CANDIDATES['combined_early_reserve'])
    adaptive = partial(adaptive_pacing, threshold=THRESHOLD)
    rows, misses = [], []
    for index, archived in enumerate(controls):
        case = Case(**archived['case'])
        arms = archived['arms']
        base = arms[CONTROL]
        floor = delivery_floor(arms['A'], arms['B'])
        market = make_market(case, markets[case.seed])
        candidate = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                            reserve_rule=reserve, probe_multiplier=ACTIONS['probe'], multiplier=CAP,
                            pacing_rule=adaptive)
        base_trace, trace = base['trace'], candidate['trace']
        trial = base['event']['step'] - 1 if base['event'] else len(base_trace)
        if (trace[:trial] != base_trace[:trial]
                or [tick['health_action'] for tick in trace] != [tick['health_action'] for tick in base_trace]):
            raise ValueError('lighter trial changed the common prefix or health actions')
        if base['event'] and (trace[trial]['health_action'] != 'probe'
                             or trace[trial]['observation'] != base_trace[trial]['observation']):
            raise ValueError('trial must start with the same visible observation')

        if not fits_gate(base, floor):
            after = post_trial[index]
            fixed = {**after['fixed_3x'], 'trace': base_trace[:trial + 1] + after['fixed_3x']['trace']}
            audit = bound(market, fixed, floor, trial, trial, prior['frozen_proposal_cap'])
            envelope = audit['quote_envelope']
            ceiling = envelope['whole_case_net_ceiling_at_floor']
            maximum = envelope['whole_case_maximum_impressions']
            if maximum < after['bounds']['quote_envelope']['whole_case_maximum_impressions']:
                raise ValueError('relaxing the trial should include all post-trial envelope purchases')
            misses.append({
                'case_index': index,
                'control_shortfall': max(0, floor - base['impressions']),
                'candidate_shortfall': max(0, floor - candidate['impressions']),
                'post_trial_quote_envelope_shortfall': after['quote_envelope_shortfall'],
                'from_trial_quote_envelope_shortfall': max(0, floor - maximum),
                'from_trial_quote_envelope_net_delta_at_floor': (
                    None if ceiling is None else ceiling - base['net_contribution']
                ),
                'bounds': audit,
            })

        rows.append({
            'case': archived['case'], 'minimum_impressions': floor,
            'arms': {name: metrics(arms[name]) for name in ARMS[:-1]}
            | {CANDIDATE: {**candidate, 'shared_control_prefix_ticks': trial, 'trace': trace[trial:]}},
        })

    scores = totals(rows, ARMS)
    delta = scores[CANDIDATE]['net_contribution'] - scores[CONTROL]['net_contribution']
    return {
        'iteration': 67, 'outcome': 'experiment', 'contract': 'generator-strong-control-trial-v1',
        'summary': 'Replayed a lighter trial on the strongest rule and moved the quote envelope before settlement.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'], 'development_seeds': prior['development_seeds'],
        'frozen_proposal_cap': prior['frozen_proposal_cap'], 'scope': 'Twenty reused public development cases.',
        'rule': {'mode': 'deterministic_rule', 'event': 'first_visible_healthy_trial',
                 'trial_multiplier': ACTIONS['probe'], 'control_trial_multiplier': CAP,
                 'later_adaptive_threshold': THRESHOLD},
        'trace_contract': 'Join Stage 60 by case for A, B and higher_trial. For lighter_trial prepend the '
                          'higher_trial trace up to the first trial, or use the full trace on no-event cases.',
        'bounds_contract': 'Hold settlement before the trial fixed on the control misses. Relax purchases '
                           'to arbitrary subsets under the remaining budget and fixed clearing prices. At trial '
                           'use the exact 3x quote on the shared observation. After trial use either the Stage 66 '
                           'fixed-3x quote path or the 3x frozen proposal cap. Final prices and mature labels '
                           'are evaluator-only. Maximum delivery and maximum net may use different subsets.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the lighter-trial contract'},
        'development': rows, 'control_misses': misses,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'net_delta_vs_strongest_control': delta,
            'joint_gate_pass': (
                scores[CANDIDATE]['delivery_passes'] == len(rows)
                and scores[CANDIDATE]['hard_overruns'] == 0 and delta > 0
            ),
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'floors_reachable_under_trial_envelope': len(rows) - sum(
                miss['from_trial_quote_envelope_shortfall'] > 0 for miss in misses
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in INPUTS]
        payload = dumps(generate(archives, json.loads(STAGE_65.read_text()),
                                 json.loads(PRIOR.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('strongest-control trial report differs from replay')
            print('Verified strongest-control trial report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
