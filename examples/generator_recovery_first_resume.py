"""Measure a one-tick recovery boost after the immediate early acceleration."""

import argparse
from collections import defaultdict
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_early_cap_routing import (
    CAP, CONTROL, FIXED_RECOVERY, PRIOR as STAGE_63, SCENARIOS, SOURCE, STAGE_59,
    STAGE_60, STAGE_61, STAGE_62, SWITCHES, THRESHOLD, early_multiplier, generate as replay,
)
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_recovery_trial_headroom import bound
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-64-generator.json')
REFERENCE = SWITCHES[0]
CANDIDATE = 'boost_first_resume'
ARMS = ('A', 'B', CONTROL, REFERENCE, CANDIDATE)


def first_resume(visible, event, reference):
    if visible.step == event['step']:
        return CAP
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def menu_bound(rows, groups, strongest_net):
    def feasible_sum(indices, name):
        return all_cases_net(
            rows[i]['arms'][name]['net_contribution']
            if fits_gate(rows[i]['arms'][name], rows[i]['minimum_impressions']) else None
            for i in indices
        )

    choices = []
    for indices in groups:
        nets = {name: feasible_sum(indices, name) for name in (REFERENCE, CANDIDATE)}
        choices.append({
            'case_indices': indices, 'net_at_floor': nets, 'best_net_at_floor': best_net(nets.values()),
        })
    net = all_cases_net(choice['best_net_at_floor'] for choice in choices)
    delta = None if net is None else net - strongest_net
    return {
        'groups': choices, 'net_delta_at_floor': delta,
        'positive_inference_cost_headroom': max(0.0, delta) if delta is not None else 0.0,
    }


def generate(stage59, stage60, stage61, stage62, stage63, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage59, stage60, stage61, stage62, stage63, bank, identity)) != dumps(prior):
        raise ValueError('Stage 64 report differs from replay')

    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    proposal_cap = float(bank._load_generator().cap.item())
    rows, groups, misses = [], defaultdict(list), []
    for previous, fixed_row in zip(prior['development'], stage63['development'], strict=True):
        case = Case(**previous['case'])
        if previous['case'] != fixed_row['case']:
            raise ValueError('paired case differs across the archived controls')
        floor = delivery_floor(previous['arms']['A'], previous['arms']['B'])
        if floor != previous['minimum_impressions']:
            raise ValueError('archived floor differs from A/B')

        reference = previous['arms'][REFERENCE]
        market = make_market(case, markets[case.seed])
        candidate = run_arm(
            case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
            reserve_rule=partial(early_multiplier, start=0), probe_multiplier=CAP,
            pacing_rule=first_resume,
        )
        trace, base = candidate['trace'], reference['trace']
        event = reference['event']
        step = event['step'] if event else len(base)
        if candidate['event'] != event or trace[:step] != base[:step]:
            raise ValueError('boost changed the settled prefix')
        if any(actual['health_action'] != expected['health_action']
               for actual, expected in zip(trace, base, strict=True)):
            raise ValueError('boost changed the health actions')
        history = dumps([tick['observation'] for tick in base[:step + 1]]) if event else None
        groups[history].append(len(rows))

        if not fits_gate(reference, floor):
            fixed = fixed_row['arms'][FIXED_RECOVERY]
            if (not event or fixed['event'] != event or fixed['trace'][:step] != base[:step]
                    or not base[step]['recovery_event'] or base[step - 1]['health_action'] != 'probe'):
                raise ValueError('fixed 3x suffix must share the settled trial and the recovery observation')
            misses.append({
                'case_index': len(rows), 'audit_start': step,
                'reference_shortfall': max(0, floor - reference['impressions']),
                'candidate_shortfall': max(0, floor - candidate['impressions']),
                'added_impressions': candidate['impressions'] - reference['impressions'],
                'added_ad_spend': candidate['ad_spend'] - reference['ad_spend'],
                'net_delta_vs_shared_prefix': candidate['net_contribution'] - reference['net_contribution'],
                'fixed_suffix_bounds': bound(market, fixed, floor, step - 1, step, proposal_cap),
            })

        arms = {name: metrics(previous['arms'][name]) for name in ARMS if name != CANDIDATE}
        arms[CANDIDATE] = {**candidate, 'shared_prefix_ticks': step, 'trace': trace[step:]}
        rows.append({'case': previous['case'], 'minimum_impressions': floor, 'arms': arms})

    scores = totals(rows, ARMS)
    strongest_net = scores[CONTROL]['net_contribution']
    delta = scores[CANDIDATE]['net_contribution'] - strongest_net
    return {
        'iteration': 65, 'outcome': 'experiment', 'contract': 'generator-first-resume-boost-v1',
        'summary': 'Replayed one 3x boost at the first resume after a settled trial and bounded event routing.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'strongest_frozen_control': CONTROL, 'control_reports': [str(STAGE_63), str(PRIOR), str(STAGE_60)],
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': prior['development_seeds'], 'frozen_proposal_cap': proposal_cap,
        'rule': {'mode': 'deterministic_rule', 'event': 'first_resume_after_trial',
                 'event_multiplier': CAP, 'later_adaptive_threshold': THRESHOLD},
        'trace_contract': 'Use Stage 64 raise_cap_from_0 for each candidate prefix. Join Stage 60 for A, B '
                          f'and {CONTROL}. The fixed 3x suffix for the bound is Stage 63 {FIXED_RECOVERY}.',
        'routing_contract': 'On the immediate early acceleration path, choose adaptive or boost once at '
                            'first resume. Identical pre-action observation histories share one choice. '
                            'Cases with no event have identical outcomes and no choice. Final settlements '
                            'score these choices, and bound purchases in the known miss, for evaluation only.',
        'scope': 'Twenty reused public development cases. No independent validation or Agent supervision.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the first-resume boost contract'},
        'development': rows, 'reference_misses': misses,
        'development_summary': {
            'cases': len(rows), 'arms': scores,
            'net_delta_vs_strongest_control': delta,
            'net_delta_vs_shared_prefix': fsum(
                row['arms'][CANDIDATE]['net_contribution'] - row['arms'][REFERENCE]['net_contribution']
                for row in rows
            ),
            'joint_gate_pass': (
                scores[CANDIDATE]['delivery_passes'] == len(rows)
                and scores[CANDIDATE]['hard_overruns'] == 0 and delta > 0
            ),
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'menu': menu_bound(rows, groups.values(), strongest_net),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        paths = (STAGE_59, STAGE_60, STAGE_61, STAGE_62, STAGE_63, PRIOR)
        payload = dumps(generate(*(json.loads(path.read_text()) for path in paths), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('first-resume boost report differs from replay')
            print('Verified first-resume boost report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
