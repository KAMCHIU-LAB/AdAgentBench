"""Audit whether waiting for visible evidence improves the early acceleration menu."""

import argparse
from collections import defaultdict
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_combined_early_pacing import early_override
from examples.generator_early_pacing import DEVELOPMENT, EARLY_TICKS, MENU
from examples.generator_early_recovery_pacing import (
    ACCELERATION, CANDIDATE, FIXED, STAGE_52, STAGE_53, STAGE_54, STAGE_55,
    generate as replay_prior,
)
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_settlement import CAP
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-56-generator.json')
SOURCE = 'https://arxiv.org/html/2605.27811v1'
CHECKPOINTS = (0, 4, 8, 12, 15)
DELAYED = {step: f'accelerate_from_{step}' for step in CHECKPOINTS[1:]}


def delayed_multiplier(visible, *, start):
    multiplier = MENU['early_reserve'] if visible.step < start else ACCELERATION
    return early_override(visible, multiplier=multiplier)


def best_net(nets):
    return max((net for net in nets if net is not None), default=None)


def all_cases_net(nets):
    nets = list(nets)
    return None if None in nets else fsum(nets)


def history_bound(histories, switch_nets, reserve_nets, checkpoints):
    """Backward induction over histories on the path that keeps reserving."""
    levels = {}

    def visit(indices, depth):
        if depth == len(checkpoints):
            # Give each case its best feasible reserved suffix in hindsight.
            return all_cases_net(reserve_nets[i] for i in indices)
        step = checkpoints[depth]
        groups = defaultdict(list)
        for i in indices:
            groups[histories[i][step]].append(i)

        results = []
        for members in groups.values():
            switch = all_cases_net(switch_nets[step][i] for i in members)
            wait = visit(members, depth + 1)
            levels.setdefault(step, []).append({
                'case_indices': members, 'switch_net_at_floor': switch, 'wait_net_at_floor': wait,
            })
            results.append(best_net((switch, wait)))
        return all_cases_net(results)

    net = visit(range(len(histories)), 0)
    return net, levels


def audit(rows, reserved_rows, immediate_rows, strongest_net):
    def feasible_net(arm, floor):
        return arm['net_contribution'] if fits_gate(arm, floor) else None

    histories, reserve_nets = [], []
    switch_nets = {step: [] for step in CHECKPOINTS}
    for row, reserved, immediate in zip(rows, reserved_rows, immediate_rows, strict=True):
        floor = row['minimum_impressions']
        visible = [tick['observation'] for tick in reserved['arms'][FIXED]['trace'][:EARLY_TICKS]]
        histories.append([dumps(visible[:step + 1]) for step in range(EARLY_TICKS)])
        reserve_nets.append(best_net(feasible_net(arm, floor) for arm in reserved['arms'].values()))
        switch_nets[0].append(feasible_net(immediate['arms'][CANDIDATE], floor))
        for step, name in DELAYED.items():
            switch_nets[step].append(feasible_net(row['arms'][name], floor))

    hindsight = [best_net(options) for options in zip(reserve_nets, *switch_nets.values(), strict=True)]
    ceiling, levels = history_bound(histories, switch_nets, reserve_nets, CHECKPOINTS)
    group_counts = {step: len({history[step] for history in histories}) for step in range(EARLY_TICKS)}
    hindsight_net = all_cases_net(hindsight)
    return {
        'hindsight_delivery_cases': sum(net is not None for net in hindsight),
        'hindsight_pooled_delta_at_floor': None if hindsight_net is None else hindsight_net - strongest_net,
        'visible_history_group_counts_by_tick': group_counts,
        'history_consistent_delta_ceiling': None if ceiling is None else ceiling - strongest_net,
        'history_consistent_groups': levels,
        'positive_cost_headroom': None if ceiling is None else max(0.0, ceiling - strongest_net),
    }


def generate(stage52, stage53, stage54, stage55, stage56, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay_prior(stage52, stage53, stage54, stage55, bank, identity)) != dumps(stage56):
        raise ValueError('stage 56 report differs from replay')

    controls = stage54['development_summary']['arms']
    strongest = stage56['development_summary']['strongest_frozen_control']
    strongest_net = controls[strongest]['net_contribution']
    prior_rows = stage54['development']
    immediate_rows = stage56['development']
    markets = {seed: generate_market(seed, 'nominal') for seed in DEVELOPMENT}
    rows = []
    for previous, immediate in zip(prior_rows, immediate_rows, strict=True):
        case = Case(**previous['case'])
        market = make_market(case, markets[case.seed])
        reference = previous['arms'][FIXED]['trace']
        floor = previous['minimum_impressions']
        arms = {}
        for step, name in DELAYED.items():
            arm = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=partial(delayed_multiplier, start=step), probe_multiplier=CAP, multiplier=CAP,
            )
            trace = arm['trace']
            if (trace[:step] != reference[:step] or trace[step]['observation'] != reference[step]['observation']
                    or [tick['health_action'] for tick in trace] != [tick['health_action'] for tick in reference]):
                raise ValueError('delayed acceleration changed the shared decision prefix or health actions')
            arms[name] = {**arm, 'shared_control_prefix_ticks': step, 'trace': trace[step:]}

        rows.append({'case': previous['case'], 'minimum_impressions': floor, 'arms': arms})

    names = list(DELAYED.values())
    scores = totals(rows, names)
    deltas = {name: score['net_contribution'] - strongest_net for name, score in scores.items()}
    return {
        'iteration': 57, 'outcome': 'experiment', 'contract': 'generator-delayed-acceleration-v1',
        'summary': 'Tested one delayed early acceleration switch and bounded routing by visible histories.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'development_seeds': DEVELOPMENT, 'early_ticks': EARLY_TICKS, 'decision_steps': CHECKPOINTS,
        'delayed_arms': DELAYED, 'reserve_multiplier': MENU['early_reserve'],
        'acceleration_multiplier': ACCELERATION, 'trial_and_suffix_multiplier': CAP,
        'minimum_delivery_percent': stage56['minimum_delivery_percent'],
        'synthetic_per_conversion': stage56['synthetic_per_conversion'],
        'gate': stage56['gate'], 'prior_iteration': str(PRIOR),
        'control_reports': [str(STAGE_52), str(STAGE_53), str(STAGE_54), str(PRIOR)],
        'shared_prefix_control': FIXED,
        'trace_contract': 'Prepend the named number of ticks from the paired stage 54 higher_both trace. '
                          'All switch traces include the pre-action visible observation at the switch.',
        'audit_contract': 'At each checkpoint, identical complete visible histories on the reserve path '
                          'must share a switch or wait decision. Cases still reserving can partition at later '
                          'checkpoints. Scoring uses terminal outcomes and allows each case that never '
                          'switches to select any stage 54 suffix in hindsight. This is a menu-specific '
                          'upper bound on the reused public development panel.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the delayed acceleration contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
            'net_delta_vs_strongest_control': deltas,
            'joint_gate_pass': {name: scores[name]['delivery_passes'] == len(rows) and delta > 0
                                for name, delta in deltas.items()},
            'menu': audit(rows, prior_rows, immediate_rows, strongest_net),
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], names)
                            for scenario in ('healthy', 'report_delay', 'landing_outage')},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_52, STAGE_53, STAGE_54, STAGE_55, PRIOR))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('delayed acceleration report differs from replay')
            print('Verified delayed acceleration report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
