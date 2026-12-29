"""Test the first-resume boost while preserving the strongest rule's settled trial."""

import argparse
from collections import defaultdict
from functools import partial
import json
from pathlib import Path

from examples.generator_combined_early_pacing import CANDIDATES, early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_first_resume import (
    CAP, CONTROL, PRIOR as STAGE_64, SCENARIOS, SOURCE, STAGE_59, STAGE_60, STAGE_61,
    STAGE_62, STAGE_63, THRESHOLD, first_resume, generate as replay,
)
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_recovery_trial_headroom import bound
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-65-generator.json')
INPUTS = (STAGE_59, STAGE_60, STAGE_61, STAGE_62, STAGE_63, STAGE_64)
CANDIDATE = 'higher_trial_first_resume_boost'
ARMS = ('A', 'B', CONTROL, CANDIDATE)


def menu_bound(rows, groups, control_net):
    choices = []
    for indices in groups:
        feasible = {
            name: all_cases_net(
                rows[i]['arms'][name]['net_contribution']
                if fits_gate(rows[i]['arms'][name], rows[i]['minimum_impressions']) else None
                for i in indices
            )
            for name in (CONTROL, CANDIDATE)
        }
        choices.append({'case_indices': indices, 'net_at_floor': feasible})
    net = all_cases_net(best_net(choice['net_at_floor'].values()) for choice in choices)
    delta = None if net is None else net - control_net
    return {
        'groups': choices, 'feasible_cases': sum(
            len(choice['case_indices']) for choice in choices if best_net(choice['net_at_floor'].values()) is not None
        ),
        'pooled_net_delta_at_floor': delta,
        'positive_inference_cost_headroom': max(0.0, delta) if delta is not None else 0.0,
    }


def generate(archives, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(*archives, bank, identity)) != dumps(prior):
        raise ValueError('Stage 65 report differs from replay')
    controls = archives[INPUTS.index(STAGE_60)]
    if controls['strongest_frozen_control'] != CONTROL:
        raise ValueError('expected the archived strongest rule')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    proposal_cap = prior['frozen_proposal_cap']
    reserve = partial(early_override, multiplier=CANDIDATES['combined_early_reserve'])
    rows, misses, groups = [], [], defaultdict(list)
    for archived, previous in zip(controls['development'], prior['development'], strict=True):
        case = Case(**archived['case'])
        arms = archived['arms']
        floor = delivery_floor(arms['A'], arms['B'])
        if (archived['case'] != previous['case'] or floor != previous['minimum_impressions']
                or any(metrics(arms[name]) != previous['arms'][name] for name in ARMS[:-1])):
            raise ValueError('paired controls or delivery floor differ from Stage 65')
        base = arms[CONTROL]
        market = make_market(case, markets[case.seed])

        def run(**options):
            return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                           reserve_rule=reserve, probe_multiplier=CAP, multiplier=CAP, **options)

        candidate = run(pacing_rule=first_resume)
        event, base_trace, trace = base['event'], base['trace'], candidate['trace']
        start = event['step'] if event else len(base_trace)
        if (candidate['event'] != event or trace[:start] != base_trace[:start]
                or any(actual['health_action'] != expected['health_action']
                       for actual, expected in zip(trace, base_trace, strict=True))):
            raise ValueError('boost changed the common settlement or health actions')
        if event and (base_trace[start - 1]['health_action'] != 'probe'
                      or trace[start]['pacing_multiplier'] != CAP):
            raise ValueError('expected one 3x boost at the first resume after the settled trial')
        history = dumps([tick['observation'] for tick in base_trace[:start + 1]]) if event else None
        groups[history].append(len(rows))

        if not fits_gate(base, floor):
            fixed = run()
            if not event or fixed['event'] != event or fixed['trace'][:start] != base_trace[:start]:
                raise ValueError('fixed 3x suffix must share the settled trial')
            bounds = bound(market, fixed, floor, start - 1, start, proposal_cap)
            ceiling = bounds['quote_envelope']['whole_case_net_ceiling_at_floor']
            misses.append({
                'case_index': len(rows),
                'control_shortfall': max(0, floor - base['impressions']),
                'candidate_shortfall': max(0, floor - candidate['impressions']),
                'quote_envelope_shortfall': max(0, floor - bounds['quote_envelope']['whole_case_maximum_impressions']),
                'quote_envelope_net_delta_at_floor': None if ceiling is None else ceiling - base['net_contribution'],
                'fixed_3x': {**fixed, 'trace': fixed['trace'][start:]},
                'bounds': bounds,
            })

        rows.append({
            'case': archived['case'], 'minimum_impressions': floor,
            'arms': {name: metrics(arms[name]) for name in ARMS[:-1]}
            | {CANDIDATE: {**candidate, 'shared_control_prefix_ticks': start, 'trace': trace[start:]}},
        })

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    delta = scores[CANDIDATE]['net_contribution'] - control_net
    return {
        'iteration': 66, 'outcome': 'experiment', 'contract': 'generator-strong-control-recovery-v1',
        'summary': 'Tested a first-resume boost on the strongest frozen rule and bounded its remaining recovery delivery.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'], 'development_seeds': prior['development_seeds'],
        'frozen_proposal_cap': proposal_cap, 'scope': 'Twenty reused public development cases.',
        'rule': {'mode': 'deterministic_rule', 'event': 'first_resume_after_trial', 'event_multiplier': CAP,
                 'later_adaptive_threshold': THRESHOLD},
        'trace_contract': 'Join Stage 60 by case for A, B and higher_trial. Prepend the higher_trial trace through the '
                          'settled trial to both first-resume boost and diagnostic fixed-3x suffixes. In cases without '
                          'a recovery event use the full higher_trial trace.',
        'bounds_contract': 'On control misses only, preserve the control ledger through the trial. Relax purchases '
                           'to arbitrary subsets under the remaining budget and fixed clearing prices, using '
                           'either realized fixed-3x quotes or 3x the frozen proposal cap. Final prices and mature '
                           'labels are evaluator-only. Maximum delivery and maximum net may use different subsets.',
        'routing_contract': 'Choose control or single boost once at first resume. Identical pre-action observation '
                            'histories share a choice. No-event cases have a common outcome. Use final settlement '
                            'only to score the options in hindsight.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the strongest-control recovery contract'},
        'development': rows, 'control_misses': misses,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'net_delta_vs_strongest_control': delta,
            'joint_gate_pass': (
                scores[CANDIDATE]['delivery_passes'] == len(rows)
                and scores[CANDIDATE]['hard_overruns'] == 0 and delta > 0
            ),
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'menu': menu_bound(rows, groups.values(), control_net),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in INPUTS]
        payload = dumps(generate(archives, json.loads(PRIOR.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('strongest-control recovery report differs from replay')
            print('Verified strongest-control recovery report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
