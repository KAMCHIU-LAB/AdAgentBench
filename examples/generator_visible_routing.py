"""Audit how much of the archived rule menu is reachable from visible histories."""

import argparse
from collections import defaultdict
import json
from math import fsum
from pathlib import Path

from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_preoutage_pulse import eligible_net
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_event_boost import BOOSTS, CONTROL, FIXED, PRIOR_ARMS
from examples.generator_recovery_pacing import delivery_floor, dumps
from examples.generator_recovery_tick_boost import metrics

STAGES = (60, 68, 70, 73, 74)
REPORTS = tuple(Path(f'reports/iteration-{stage}-generator.json') for stage in STAGES)
SOURCE = 'https://arxiv.org/abs/2609.36963v1'
MENU = (*PRIOR_ARMS[2:], *BOOSTS)


def route(traces, nets):
    """Find the most gate passes, breaking ties by eligible contribution."""
    names = tuple(nets[0])
    horizon = len(traces[0][names[0]])
    opening_groups = []

    def rank(selection):
        eligible = [nets[index][name] for index, name in selection.items() if nets[index][name] is not None]
        return len(eligible), fsum(eligible)

    def visit(indices, options, step):
        if step == horizon:
            name = options[0]
            if any(nets[i][other] != nets[i][name] for i in indices for other in options):
                raise ValueError('identical observed paths and actions produced different outcomes')
            return {i: name for i in indices}

        groups = defaultdict(list)
        for i in indices:
            observed = traces[i][options[0]][step]['observation']
            if any(traces[i][name][step]['observation'] != observed for name in options):
                raise ValueError('shared action prefix produced different observations in one case')
            groups[dumps(observed)].append(i)

        selection = {}
        for members in groups.values():
            actions = defaultdict(list)
            for name in options:
                ticks = [traces[i][name][step] for i in members]
                action = (ticks[0]['health_action'], ticks[0]['effective_ratio'])
                if any((tick['health_action'], tick['effective_ratio']) != action for tick in ticks):
                    raise ValueError('a recorded rule diverged on identical visible histories')
                actions[action].append(name)
            choices = [visit(members, branch, step + 1) for branch in actions.values()]
            if step == 0:
                opening_groups.append({
                    'case_indices': members,
                    'choices': [
                        {'health_action': action, 'effective_ratio': ratio, 'max_gate_passes': rank(choice)[0]}
                        for (action, ratio), choice in zip(actions, choices, strict=True)
                    ],
                })
            selection.update(max(choices, key=rank))
        return selection

    return visit(range(len(traces)), names, 0), opening_groups


def generate(archives):
    stage60, stage68, stage70, stage73, prior = archives
    keys = ('identity', 'policy_seed', 'development_seeds', 'minimum_delivery_percent', 'strongest_frozen_control')
    if any(archive['iteration'] != stage or any(archive[key] != prior[key] for key in keys)
           for stage, archive in zip(STAGES, archives, strict=True)):
        raise ValueError('archived generator, panel or scoring contract differs')

    traces, nets = [], []
    rows = prior['development']
    for frozen, singles, pulses, early, row in zip(*(archive['development'] for archive in archives), strict=True):
        floor = delivery_floor(frozen['arms']['A'], frozen['arms']['B'])
        if any(other['case'] != row['case'] or other['minimum_impressions'] != floor
               or any(metrics(other['arms'][name]) != metrics(frozen['arms'][name]) for name in ('A', 'B', CONTROL))
               for other in (frozen, singles, pulses, early, row)):
            raise ValueError('archived case, floor or controls differ')

        control = frozen['arms'][CONTROL]['trace']
        paths = {CONTROL: control}
        for name in stage70['rule']['pulse_ticks']:
            if name == CONTROL:
                continue
            arm = pulses['arms'][name]
            if 'reference_arm' in arm:
                arm = singles['arms'][arm['reference_arm']]
            start = arm['shared_control_prefix_ticks']
            paths[name] = control[:start] + arm['trace']
        paths.update({name: early['arms'][name]['trace'] for name in PRIOR_ARMS if name not in pulses['arms']})
        for name in BOOSTS:
            paths[name] = paths[FIXED][:row['shared_prefix_ticks']] + row['arms'][name]['trace']

        for name in MENU:
            trace = paths[name]
            arm = row['arms'][name]
            if len(trace) != len(control) or (
                sum(tick['settlement']['wins'] for tick in trace) != arm['impressions']
                or sum(tick['settlement']['conversions'] for tick in trace) != arm['mature_conversions']
                or abs(fsum(tick['settlement']['spend'] for tick in trace) - arm['ad_spend']) > 1e-9
            ):
                raise ValueError('archived trace does not reproduce paired scores')
        traces.append(paths)
        nets.append({name: eligible_net(row, name) for name in MENU})

    selected, opening_groups = route(traces, nets)
    visible = [nets[i][selected[i]] for i in range(len(rows))]
    hindsight = [best_net(options.values()) for options in nets]
    control_net = fsum(row['arms'][CONTROL]['net_contribution'] for row in rows)
    selected_net = all_cases_net(visible)
    hindsight_net = all_cases_net(hindsight)
    delta = None if selected_net is None else selected_net - control_net
    result_rows = []
    for i, row in enumerate(rows):
        name = selected[i]
        arms = {arm: metrics(row['arms'][arm]) for arm in ('A', 'B', CONTROL)}
        arms['visible_history_selection'] = metrics(row['arms'][name])
        result_rows.append({
            'case': row['case'], 'minimum_impressions': row['minimum_impressions'],
            'selected_archive_arm': name, 'per_case_gate_pass': visible[i] is not None,
            'first_observation': traces[i][name][0]['observation'],
            'first_effective_ratio': traces[i][name][0]['effective_ratio'],
            'arms': arms,
        })

    return {
        'iteration': 75, 'outcome': 'experiment', 'contract': 'generator-visible-routing-v1',
        'summary': 'Audited the stage 74 rule menu under per-tick pre-decision observation constraints.',
        'source': 'synthetic', 'sources': [SOURCE], **{key: prior[key] for key in keys},
        **{key: prior[key] for key in ('gate', 'additional_gate', 'synthetic_per_conversion')},
        'scope': 'Twenty reused public development cases. The selected paths provide an offline bound.',
        'control_reports': [str(path) for path in REPORTS], 'menu': MENU,
        'trace_contract': 'The selected archive arm names reference Stage 74 scores. Reconstruct traces from '
                          'Stages 60, 68, 70, 73 and 74 using the saved prefix lengths.',
        'routing_contract': 'Group cases by pre-decision observations along a common action prefix. '
                            'Choose a common health action and effective ratio in each group. '
                            'Use terminal outcomes only to maximize gate coverage and then eligible contribution. '
                            'The choices can match exact development histories.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the visible-history routing contract'},
        'development': result_rows,
        'opening_groups': opening_groups,
        'development_summary': {
            'cases': len(rows),
            'arms': totals(result_rows, ('A', 'B', CONTROL, 'visible_history_selection')),
            'hindsight_eligible_cases': sum(value is not None for value in hindsight),
            'hindsight_net_delta_at_floor': None if hindsight_net is None else hindsight_net - control_net,
            'visible_history_eligible_cases': sum(value is not None for value in visible),
            'visible_history_net_delta_at_floor': delta,
            'positive_inference_cost_upper_bound': max(0.0, delta or 0.0),
            'joint_gate_pass': delta is not None and delta > 0,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        payload = dumps(generate([json.loads(path.read_text()) for path in REPORTS]))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('visible routing report differs from replay')
            print('Verified visible routing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
