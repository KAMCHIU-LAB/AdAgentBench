"""Measure the delivery and net contribution of one early bid increase."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import CANDIDATES, early_override
from examples.generator_delayed_acceleration import CHECKPOINTS, all_cases_net, best_net, history_bound
from examples.generator_early_cap import EARLY_CAP
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_strong_control_trial import (
    CAP, CONTROL, INPUTS, PRIOR as STAGE_66, SCENARIOS, SOURCE, STAGE_60, STAGE_65, THRESHOLD,
    generate as replay,
)
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-67-generator.json')
OPTIONS = {step: f'pulse_at_{step}' for step in CHECKPOINTS}
ARMS = ('A', 'B', CONTROL, *OPTIONS.values())
RESERVE = CANDIDATES['combined_early_reserve']


def pulse(visible, *, step):
    return early_override(visible, multiplier=EARLY_CAP if visible.step == step else RESERVE)


def eligible_net(row, name):
    arm = row['arms'][name]
    if not fits_gate(arm, row['minimum_impressions']):
        return None
    net = arm['net_contribution']
    if row['case']['scenario'] != 'landing_outage' and net < row['arms'][CONTROL]['net_contribution']:
        return None
    return net


def menu_bound(rows, histories, control_net):
    reserve = [eligible_net(row, CONTROL) for row in rows]
    pulses = {step: [eligible_net(row, name) for row in rows] for step, name in OPTIONS.items()}
    best_per_case = [best_net(nets) for nets in zip(reserve, *pulses.values(), strict=True)]
    hindsight = all_cases_net(best_per_case)
    visible, groups = history_bound(histories, pulses, reserve, CHECKPOINTS)
    delta = None if visible is None else visible - control_net
    return {
        'hindsight_eligible_cases': sum(net is not None for net in best_per_case),
        'ineligible_case_indices': [index for index, net in enumerate(best_per_case) if net is None],
        'hindsight_net_delta_at_floor': None if hindsight is None else hindsight - control_net,
        'visible_history_groups': groups,
        'visible_history_net_delta_at_floor': delta,
        'positive_inference_cost_headroom': max(0.0, delta) if delta is not None else 0.0,
    }


def generate(archives, stage65, stage66, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(archives, stage65, stage66, bank, identity)) != dumps(prior):
        raise ValueError('Stage 67 report differs from replay')

    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows, histories = [], []
    adaptive = partial(adaptive_pacing, threshold=THRESHOLD)
    for archived in archives[INPUTS.index(STAGE_60)]['development']:
        case = Case(**archived['case'])
        controls = archived['arms']
        floor = delivery_floor(controls['A'], controls['B'])
        market = make_market(case, markets[case.seed])
        base = controls[CONTROL]['trace']
        visible = [tick['observation'] for tick in base[:CHECKPOINTS[-1] + 1]]
        histories.append({step: dumps(visible[:step + 1]) for step in CHECKPOINTS})
        arms = {name: metrics(controls[name]) for name in ('A', 'B', CONTROL)}
        for step, name in OPTIONS.items():
            arm = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=partial(pulse, step=step), probe_multiplier=CAP, multiplier=CAP, pacing_rule=adaptive,
            )
            trace = arm['trace']
            if (trace[:step] != base[:step] or trace[step]['observation'] != base[step]['observation']
                    or base[step]['pacing_multiplier'] != RESERVE or trace[step]['pacing_multiplier'] != EARLY_CAP):
                raise ValueError('early pulse must branch from the frozen control observation')
            for tick, reference in zip(trace, base, strict=True):
                if (tick['health_action'] != reference['health_action']
                        or tick['recovery_event'] != reference['recovery_event']
                        or tick['observation']['opportunities'] != reference['observation']['opportunities']):
                    raise ValueError('early pulse changed health actions or opportunity counts')
            arms[name] = {**arm, 'shared_control_prefix_ticks': step, 'trace': trace[step:]}
        rows.append({'case': archived['case'], 'minimum_impressions': floor, 'arms': arms})

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    deltas = {name: scores[name]['net_contribution'] - control_net for name in OPTIONS.values()}
    return {
        'iteration': 68, 'outcome': 'experiment', 'contract': 'generator-preoutage-pulse-v1',
        'summary': 'Replayed one early bid increase at five checkpoints on the strongest frozen rule.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'additional_gate': 'Each healthy and reporting-delay case must preserve the strongest rule net contribution.',
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': prior['development_seeds'], 'scope': 'Twenty reused public development cases.',
        'rule': {'mode': 'deterministic_rule', 'options': OPTIONS, 'reserve_multiplier': RESERVE,
                 'one_tick_multiplier': EARLY_CAP, 'trial_multiplier': CAP, 'adaptive_threshold': THRESHOLD},
        'trace_contract': 'Join Stage 60 controls by case. For each pulse prepend the strongest rule trace up '
                          'to the pulse and use the saved suffix from the pulse onward.',
        'routing_contract': 'Choose at most one pulse or keep reserving. Identical pre-action histories on '
                            'the reserve path share a choice. Case metadata and current or future settlement '
                            'are excluded from the history. Terminal scores are used only to bound this menu.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the early-pulse contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'net_delta_vs_strongest_control': deltas,
            'joint_gate_pass': {
                name: delta > 0 and all(eligible_net(row, name) is not None for row in rows)
                for name, delta in deltas.items()
            },
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'menu': menu_bound(rows, histories, control_net),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in INPUTS]
        ancestors = [json.loads(path.read_text()) for path in (STAGE_65, STAGE_66, PRIOR)]
        payload = dumps(generate(archives, *ancestors, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('early pulse report differs from replay')
            print('Verified early pulse report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
