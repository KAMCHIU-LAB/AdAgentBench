"""Bound one early acceleration switch using the frozen rule's visible history."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net, history_bound
from examples.generator_early_cap import (
    CANDIDATE as FIXED_RECOVERY, CAP, CONTROL, EARLY_CAP, EARLY_TICKS, PRIOR as STAGE_62, SCENARIOS, SOURCE,
    STAGE_59, STAGE_60, STAGE_61, generate as replay,
)
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_reserve import THRESHOLD
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-63-generator.json')
SWITCHES = {0: 'raise_cap_from_0', 8: 'raise_cap_from_8'}
RESERVE = 0.8
ARMS = ('A', 'B', CONTROL, *SWITCHES.values(), FIXED_RECOVERY)


def early_multiplier(visible, *, start):
    multiplier = RESERVE if visible.step < start else EARLY_CAP
    return early_override(visible, multiplier=multiplier)


def audit(rows, control_traces, control_net):
    """Use terminal outcomes to score choices, and observations alone to group them."""

    def eligible(row, name):
        arm = row['arms'][name]
        return arm['net_contribution'] if fits_gate(arm, row['minimum_impressions']) else None

    histories = []
    for trace in control_traces:
        observations = [tick['observation'] for tick in trace[:EARLY_TICKS]]
        histories.append({step: dumps(observations[:step + 1]) for step in SWITCHES})
    reserve_nets = [eligible(row, CONTROL) for row in rows]
    switch_nets = {step: [eligible(row, name) for row in rows] for step, name in SWITCHES.items()}
    hindsight = [best_net(options) for options in zip(reserve_nets, *switch_nets.values(), strict=True)]
    hindsight_net = all_cases_net(hindsight)
    ceiling, groups = history_bound(histories, switch_nets, reserve_nets, tuple(SWITCHES))
    delta = None if ceiling is None else ceiling - control_net
    fixed_nets = [eligible(row, FIXED_RECOVERY) for row in rows]
    expanded_hindsight = all_cases_net(best_net(options) for options in zip(hindsight, fixed_nets, strict=True))
    expanded_groups = []
    for group in groups[0]:
        fixed = all_cases_net(fixed_nets[index] for index in group['case_indices'])
        expanded_groups.append({
            **group, 'fixed_recovery_net_at_floor': fixed,
            'best_net_at_floor': best_net((fixed, group['switch_net_at_floor'], group['wait_net_at_floor'])),
        })
    expanded_ceiling = all_cases_net(group['best_net_at_floor'] for group in expanded_groups)
    expanded_delta = None if expanded_ceiling is None else expanded_ceiling - control_net
    return {
        'hindsight_delivery_passes': sum(net is not None for net in hindsight),
        'hindsight_net_delta_at_floor': None if hindsight_net is None else hindsight_net - control_net,
        'history_group_counts': {step: len({history[step] for history in histories}) for step in SWITCHES},
        'groups': groups,
        'history_consistent_net_delta_at_floor': delta,
        'positive_inference_cost_headroom': None if delta is None else max(0.0, delta),
        'including_stage_63_fixed_recovery_at_tick_0': {
            'hindsight_net_delta_at_floor': None if expanded_hindsight is None else expanded_hindsight - control_net,
            'history_consistent_net_delta_at_floor': expanded_delta,
            'positive_inference_cost_headroom': None if expanded_delta is None else max(0.0, expanded_delta),
            'tick_0_groups': expanded_groups,
        },
    }


def generate(stage59, stage60, stage61, stage62, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage59, stage60, stage61, stage62, bank, identity)) != dumps(prior):
        raise ValueError('Stage 63 report differs from replay')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows, control_traces = [], []
    for archived, previous in zip(stage60['development'], prior['development'], strict=True):
        case = Case(**previous['case'])
        if archived['case'] != previous['case']:
            raise ValueError('Stage 60 and Stage 63 cases differ')
        arms = {name: previous['arms'][name] for name in ('A', 'B', CONTROL)}
        floor = delivery_floor(arms['A'], arms['B'])
        if floor != previous['minimum_impressions']:
            raise ValueError('Stage 63 floor differs from A/B')
        base = archived['arms'][CONTROL]['trace']
        fixed = previous['arms'][FIXED_RECOVERY]
        if fixed['trace'][0]['observation'] != base[0]['observation']:
            raise ValueError('Stage 63 fixed-recovery choice starts from a different observation')
        arms[FIXED_RECOVERY] = metrics(fixed)
        control_traces.append(base)
        market = make_market(case, markets[case.seed])
        for step, name in SWITCHES.items():
            candidate = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=partial(early_multiplier, start=step),
                probe_multiplier=CAP, multiplier=CAP,
                pacing_rule=partial(adaptive_pacing, threshold=THRESHOLD),
            )
            trace = candidate['trace']
            if trace[:step] != base[:step] or trace[step]['observation'] != base[step]['observation']:
                raise ValueError('switch changed the pre-action history')
            for actual, expected in zip(trace, base, strict=True):
                if (actual['health_action'] != expected['health_action']
                        or actual['recovery_event'] != expected['recovery_event']
                        or actual['observation']['opportunities'] != expected['observation']['opportunities']):
                    raise ValueError('switch changed health actions or available opportunities')
            arms[name] = {**candidate, 'shared_control_prefix_ticks': step, 'trace': trace[step:]}
        rows.append({'case': previous['case'], 'minimum_impressions': floor, 'arms': arms})

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    deltas = {name: scores[name]['net_contribution'] - control_net for name in SWITCHES.values()}
    return {
        'iteration': 64, 'outcome': 'experiment', 'contract': 'generator-early-cap-routing-v1',
        'summary': 'Replayed early 1.5x switches with the strongest frozen recovery rule and bounded visible routing.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': prior['development_seeds'],
        'rule': {'mode': 'deterministic_rule', 'switches': SWITCHES, 'early_ticks': EARLY_TICKS,
                 'reserve_multiplier': RESERVE, 'early_cap': EARLY_CAP, 'trial_multiplier': CAP,
                 'adaptive_recovery_threshold': THRESHOLD},
        'trace_contract': 'Join Stage 60 controls and the Stage 63 fixed recovery by case. Prepend the shared '
                          'control prefix to each switch trace.',
        'routing_contract': 'At tick 0 or 8 on the reserve path, choose to keep reserving or commit to 1.5x '
                            'through tick 15. Require identical pre-action observation histories to make one '
                            'choice. Terminal scores only bound the value of the menu on the reused development '
                            'panel. A second bound adds Stage 63 fixed recovery as an immediate commitment only. '
                            'Case metadata and same-tick settlements are excluded from routing.',
        'scope': 'Twenty reused public development cases. No independent validation.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the early cap routing contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'net_delta_vs_strongest_control': deltas,
            'joint_gate_pass': {
                name: scores[name]['delivery_passes'] == len(rows) and scores[name]['hard_overruns'] == 0 and delta > 0
                for name, delta in deltas.items()
            },
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'menu': audit(rows, control_traces, control_net),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        paths = (STAGE_59, STAGE_60, STAGE_61, STAGE_62, PRIOR)
        payload = dumps(generate(*(json.loads(path.read_text()) for path in paths), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('early cap routing report differs from replay')
            print('Verified early cap routing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
