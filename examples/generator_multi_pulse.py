"""Bound three early pacing decisions under shared visible histories."""

import argparse
from collections import defaultdict
from functools import partial
from itertools import product
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_preoutage_pulse import (
    CAP, CONTROL, EARLY_CAP, OPTIONS, RESERVE, SCENARIOS, SOURCE, STAGE_60, THRESHOLD, eligible_net,
)
from examples.generator_pulse_recovery import STAGE_68, history
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-69-generator.json')
CHECKPOINTS = (4, 8, 15)
PATHS = {
    ('pulse_' + '_'.join(map(str, steps)) if steps else CONTROL): steps
    for mask in product((False, True), repeat=len(CHECKPOINTS))
    for steps in [tuple(step for step, boost in zip(CHECKPOINTS, mask, strict=True) if boost)]
}
ARMS = ('A', 'B', *PATHS)


def pace(visible, *, steps):
    return early_override(visible, multiplier=EARLY_CAP if visible.step in steps else RESERVE)


def routing_bound(histories, nets):
    """Optimize over shared observations at each node along its own action prefix."""
    def visit(indices, options, depth):
        if depth == len(CHECKPOINTS):
            name, = options
            values = [nets[name][i] for i in indices]
            return sum(net is not None for net in values), all_cases_net(values)

        step = CHECKPOINTS[depth]
        groups = defaultdict(list)
        reference = options[0]
        for i in indices:
            observed = histories[reference][i][depth]
            if any(histories[name][i][depth] != observed for name in options):
                raise ValueError('future actions changed a pre-action history')
            groups[observed].append(i)

        branches = [
            tuple(name for name in options if (step in PATHS[name]) == boost)
            for boost in (False, True)
        ]
        results = [
            [visit(members, branch, depth + 1) for branch in branches]
            for members in groups.values()
        ]
        return (
            sum(max(count for count, _ in choices) for choices in results),
            all_cases_net(best_net(net for _, net in choices) for choices in results),
        )

    return visit(range(len(next(iter(nets.values())))), tuple(PATHS), 0)


def generate(stage60, stage68, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if any(archive['identity'] != identity for archive in (stage60, stage68, prior)):
        raise ValueError('frozen generator identity differs from an archived arm')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    adaptive = partial(adaptive_pacing, threshold=THRESHOLD)
    histories = {name: [] for name in PATHS}
    rows = []
    for frozen, singles, previous in zip(
        stage60['development'], stage68['development'], prior['development'], strict=True,
    ):
        case = Case(**frozen['case'])
        controls = frozen['arms']
        floor = delivery_floor(controls['A'], controls['B'])
        if any(row['case'] != frozen['case'] or row['minimum_impressions'] != floor
               or any(row['arms'][name] != metrics(controls[name]) for name in ('A', 'B', CONTROL))
               for row in (singles, previous)):
            raise ValueError('archived controls or delivery floor disagree')
        base = controls[CONTROL]['trace']
        market = make_market(case, markets[case.seed])
        arms = {name: metrics(controls[name]) for name in ('A', 'B', CONTROL)}
        for name, steps in PATHS.items():
            if not steps:
                trace = base
            elif len(steps) == 1:
                step, = steps
                arm = singles['arms'][OPTIONS[step]]
                trace = base[:step] + arm['trace']
                arms[name] = {**metrics(arm), 'reference_arm': OPTIONS[step]}
            else:
                arm = run_arm(
                    case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                    reserve_rule=partial(pace, steps=steps), probe_multiplier=CAP,
                    multiplier=CAP, pacing_rule=adaptive,
                )
                trace = arm['trace']
                start = steps[0]
                if trace[:start] != base[:start]:
                    raise ValueError('multi-pulse replay changed the settled common prefix')
                arms[name] = {**arm, 'shared_control_prefix_ticks': start, 'trace': trace[start:]}
            for actual, expected in zip(trace, base, strict=True):
                if any(actual[key] != expected[key] for key in ('health_action', 'recovery_event')) or (
                    actual['observation']['opportunities'] != expected['observation']['opportunities']
                ):
                    raise ValueError('early pacing changed health actions or opportunity counts')
            histories[name].append(tuple(history(trace, step) for step in CHECKPOINTS))
        rows.append({
            'case': frozen['case'], 'minimum_impressions': floor, 'arms': arms,
            'menu_impression_ceiling': max(arms[name]['impressions'] for name in PATHS),
        })

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    nets = {name: [eligible_net(row, name) for row in rows] for name in PATHS}
    hindsight = [best_net(options) for options in zip(*nets.values(), strict=True)]
    hindsight_net = all_cases_net(hindsight)
    visible_count, visible_net = routing_bound(histories, nets)
    return {
        'iteration': 70, 'outcome': 'experiment', 'contract': 'generator-multi-pulse-v1',
        'summary': 'Bounded three early pacing choices using paired replay and branch-specific visible histories.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(STAGE_68), str(PRIOR)],
        'strongest_frozen_control': CONTROL, 'development_seeds': prior['development_seeds'],
        'scope': 'Twenty reused public development cases.',
        **{key: prior[key] for key in ('minimum_delivery_percent', 'gate', 'additional_gate',
                                     'synthetic_per_conversion')},
        'rule': {'mode': 'deterministic_rule', 'checkpoints': CHECKPOINTS, 'pulse_ticks': PATHS,
                 'reserve_multiplier': RESERVE, 'pulse_multiplier': EARLY_CAP,
                 'trial_multiplier': CAP, 'adaptive_threshold': THRESHOLD},
        'trace_contract': 'Join Stage 60 controls and Stage 68 single-pulse suffixes by case. Prepend the '
                          'shared Stage 60 control prefix to each new multi-pulse suffix.',
        'routing_contract': 'At each checkpoint partition on pre-action observations through that checkpoint '
                            'along the selected action prefix. Terminal scores only value the finite menu.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the multi-pulse contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores,
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'net_delta_vs_strongest_control': {
                name: scores[name]['net_contribution'] - control_net for name in PATHS
            },
            'joint_gate_pass': {
                name: scores[name]['net_contribution'] > control_net and all_cases_net(values) is not None
                for name, values in nets.items()
            },
            'menu': {
                'hindsight_eligible_cases': sum(net is not None for net in hindsight),
                'visible_history_eligible_cases': visible_count,
                'hindsight_net_delta_at_floor': None if hindsight_net is None else hindsight_net - control_net,
                'visible_history_net_delta_at_floor': None if visible_net is None else visible_net - control_net,
                'positive_inference_cost_headroom': 0.0 if visible_net is None else max(0.0, visible_net - control_net),
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in (STAGE_60, STAGE_68, PRIOR)]
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('multi-pulse report differs from replay')
            print('Verified multi-pulse report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
