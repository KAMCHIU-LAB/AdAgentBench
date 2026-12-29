"""Replay early acceleration with the frozen high-trial, high-suffix policy."""

import argparse
from collections import defaultdict
from dataclasses import asdict
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_combined_early_pacing import CANDIDATES, early_override
from examples.generator_early_pacing import DEVELOPMENT, EARLY_TICKS
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import cases, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_phase_pacing import PRIOR as STAGE_53, STAGE_52, segment
from examples.generator_recovery_settlement import CAP
from examples.generator_recovery_trial_headroom import FIXED, PRIOR as STAGE_54, SOURCE, generate as audit
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

STAGE_55 = Path('reports/iteration-55-generator.json')
CANDIDATE = 'early_acceleration_high_recovery'
ACCELERATION = CANDIDATES['combined_early_acceleration']


def menu_bounds(rows, previous, control_net):
    groups = defaultdict(list)
    hindsight = []
    for row, prior in zip(rows, previous, strict=True):
        floor = row['minimum_impressions']
        candidate = row['arms'][CANDIDATE]
        reserve = [arm['net_contribution'] for arm in prior['arms'].values() if fits_gate(arm, floor)]
        accelerated = candidate['net_contribution'] if fits_gate(candidate, floor) else None
        reserved = max(reserve, default=None)
        observation = candidate['trace'][0]['observation']
        if any(arm['trace'][0]['observation'] != observation for arm in prior['arms'].values()):
            raise ValueError('early pacing options differ on their first visible observation')
        groups[json.dumps(observation, sort_keys=True)].append((reserved, accelerated))
        hindsight.append(max((net for net in (reserved, accelerated) if net is not None), default=None))

    visible = []
    for group in groups.values():
        feasible_group_nets = [fsum(choice) for choice in zip(*group, strict=True) if None not in choice]
        visible.append(max(feasible_group_nets, default=None))
    return {
        'delivery_cases': sum(net is not None for net in hindsight),
        'pooled_delta_at_floor': fsum(hindsight) - control_net if None not in hindsight else None,
        'identical_first_observation_groups': len(groups),
        'groups_with_common_feasible_prefix': sum(net is not None for net in visible),
        'first_observation_consistent_delta_ceiling': fsum(visible) - control_net if None not in visible else None,
    }


def generate(stage52, stage53, stage54, stage55, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(audit(stage52, stage53, stage54, bank, identity)) != dumps(stage55):
        raise ValueError('stage 55 audit differs from replay')

    scores = stage54['development_summary']['arms']
    strongest = max(scores, key=lambda name: scores[name]['net_contribution'])
    markets = {seed: generate_market(seed, 'nominal') for seed in DEVELOPMENT}
    rows = []
    for case, prior in zip(cases(DEVELOPMENT), stage54['development'], strict=True):
        arm = run_arm(
            case, make_market(case, markets[case.seed]), bank.make('generator_feedback', POLICY_SEED), run_episode,
            reserve_rule=partial(early_override, multiplier=ACCELERATION),
            probe_multiplier=CAP, multiplier=CAP,
        )
        ref = prior['arms'][FIXED]
        if [tick['health_action'] for tick in arm['trace']] != [tick['health_action'] for tick in ref['trace']]:
            raise ValueError('early acceleration changed the health action schedule')
        floor = prior['minimum_impressions']
        options = {**prior['arms'], CANDIDATE: arm}
        eligible = [name for name, result in options.items() if fits_gate(result, floor)]
        rows.append({
            'case': asdict(case), 'minimum_impressions': floor, 'trial_step': prior['trial_step'],
            'arms': {CANDIDATE: arm},
            'first_16_ticks': {name: segment(options[name]['trace'][:EARLY_TICKS]) for name in (FIXED, CANDIDATE)},
            'residual_shortfall': max(0, floor - arm['impressions']),
            'best_feasible_menu_arm': max(eligible, key=lambda name: options[name]['net_contribution'], default=None),
        })

    score = totals(rows, (CANDIDATE,))[CANDIDATE]
    delta = score['net_contribution'] - scores[strongest]['net_contribution']
    return {
        'iteration': 56, 'outcome': 'experiment', 'contract': 'generator-early-recovery-pacing-v1',
        'summary': 'Replayed the frozen high-recovery policy with early acceleration on the stage 54 development panel.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'development_seeds': DEVELOPMENT, 'early_ticks': EARLY_TICKS, 'early_multiplier': ACCELERATION,
        'trial_and_suffix_multiplier': CAP, 'isolating_control': FIXED,
        'minimum_delivery_percent': stage54['minimum_delivery_percent'],
        'synthetic_per_conversion': stage54['synthetic_per_conversion'],
        'gate': 'Meet 98% of both A and B impressions with zero hard overspend in every case and strictly exceed '
                'the highest pooled mature net among all frozen stage 52 through 54 arms.',
        'scope': 'Same twenty public development cases as stage 54. No independent validation.',
        'prior_iteration': str(STAGE_55),
        'frozen_control_reports': [str(STAGE_52), str(STAGE_53), str(STAGE_54)],
        'trace_contract': 'The candidate has full visible observations, actions and settlements. Frozen controls '
                          'are joined by case from their original reports.',
        'menu_contract': 'Choose the most profitable budget- and delivery-feasible arm in hindsight among the '
                         'four stage 54 arms and the candidate. The first early action predates visible outage '
                         'evidence. Require cases with identical initial observations to share their early '
                         'choice of 0.8x reserve or 1.25x acceleration. Optimize that shared choice and the 0.8x '
                         'suffix options with final outcomes to bound deterministic first-tick routing within '
                         'this menu. The resulting ceiling does not validate a router or inference break-even.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the early recovery pacing contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'candidate': score, 'strongest_frozen_control': strongest,
            'net_delta_vs_strongest_control': delta,
            'net_delta_vs_isolating_control': score['net_contribution'] - scores[FIXED]['net_contribution'],
            'joint_gate_pass': score['delivery_passes'] == len(rows) and delta > 0,
            'menu_hindsight': menu_bounds(rows, stage54['development'], scores[strongest]['net_contribution']),
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], (CANDIDATE,))
                            for scenario in ('healthy', 'report_delay', 'landing_outage')},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_52, STAGE_53, STAGE_54, STAGE_55))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('early recovery pacing report differs from replay')
            print('Verified early recovery pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
