"""Cross one early bid increase with one bid increase at first resume."""

import argparse
from collections import defaultdict
from functools import partial
import json
from pathlib import Path

from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_preoutage_pulse import (
    CAP, CONTROL, OPTIONS, SCENARIOS, SOURCE, STAGE_60, STAGE_66, eligible_net, pulse,
)
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_strong_control_recovery import CANDIDATE as RECOVERY, first_resume
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

STAGE_68 = Path('reports/iteration-68-generator.json')
PULSE_TICK = 4
PULSE = OPTIONS[PULSE_TICK]
COMBINED = 'pulse_at_4_first_resume_boost'
MENU = {CONTROL: RECOVERY, PULSE: COMBINED}
ARMS = ('A', 'B', CONTROL, PULSE, RECOVERY, COMBINED)


def menu_bound(rows, early_histories, recovery_histories, control_net):
    """Value the early choice before partitioning on branch-specific recovery observations."""
    nets = {name: [eligible_net(row, name) for row in rows] for name in ARMS[2:]}
    hindsight = [best_net(options) for options in zip(*nets.values(), strict=True)]
    early_groups = defaultdict(list)
    for index, history in enumerate(early_histories):
        early_groups[history].append(index)

    groups = []
    for indices in early_groups.values():
        early_options = {}
        for base, boost in MENU.items():
            recovery_groups = defaultdict(list)
            for i in indices:
                recovery_groups[recovery_histories[base][i]].append(i)
            branches = []
            for history, members in recovery_groups.items():
                options = [base] if history is None else [base, boost]
                values = {name: all_cases_net(nets[name][i] for i in members) for name in options}
                branches.append({'case_indices': members, 'recovery_event': history is not None,
                                 'net_at_floor': values, 'best_net_at_floor': best_net(values.values())})
            early_options[base] = {
                'recovery_groups': branches,
                'net_at_floor': all_cases_net(branch['best_net_at_floor'] for branch in branches),
            }
        groups.append({'case_indices': indices, 'early_options': early_options,
                       'best_net_at_floor': best_net(option['net_at_floor'] for option in early_options.values())})

    visible = all_cases_net(group['best_net_at_floor'] for group in groups)
    hindsight_net = all_cases_net(hindsight)
    delta = None if visible is None else visible - control_net
    return {
        'hindsight_eligible_cases': sum(net is not None for net in hindsight),
        'ineligible_case_indices': [i for i, net in enumerate(hindsight) if net is None],
        'hindsight_net_delta_at_floor': None if hindsight_net is None else hindsight_net - control_net,
        'early_groups': groups,
        'visible_history_net_delta_at_floor': delta,
        'positive_inference_cost_headroom': 0.0 if delta is None else max(0.0, delta),
    }


def history(trace, step):
    return dumps([tick['observation'] for tick in trace[:step + 1]])


def generate(stage60, stage66, stage68, bank, identity):
    from scenario_market import generate_market, run_episode

    if any(archive['identity'] != identity for archive in (stage60, stage66, stage68)):
        raise ValueError('frozen generator identity differs from an archived arm')

    markets = {seed: generate_market(seed, 'nominal') for seed in stage68['development_seeds']}
    rows, early_histories = [], []
    recovery_histories = {name: [] for name in MENU}
    for archived, recovered, pulsed in zip(
        stage60['development'], stage66['development'], stage68['development'], strict=True,
    ):
        case = Case(**archived['case'])
        controls = archived['arms']
        floor = delivery_floor(controls['A'], controls['B'])
        base = controls[CONTROL]
        pulse_arm = pulsed['arms'][PULSE]
        recovery_arm = recovered['arms'][RECOVERY]
        if any(row['case'] != archived['case'] or row['minimum_impressions'] != floor
               or any(row['arms'][name] != metrics(controls[name]) for name in ('A', 'B', CONTROL))
               for row in (recovered, pulsed)):
            raise ValueError('archived arms disagree on paired controls or delivery floor')

        base_trace = base['trace']
        pulse_trace = base_trace[:PULSE_TICK] + pulse_arm['trace']
        candidate = run_arm(
            case, make_market(case, markets[case.seed]), bank.make('generator_feedback', POLICY_SEED), run_episode,
            reserve_rule=partial(pulse, step=PULSE_TICK), probe_multiplier=CAP, multiplier=CAP, pacing_rule=first_resume,
        )
        event = pulse_arm['event']
        start = event['step'] if event is not None else len(pulse_trace)
        trace = candidate['trace']
        if candidate['event'] != event or trace[:start] != pulse_trace[:start]:
            raise ValueError('combined replay changed the settled early-pulse prefix')
        if event is not None and (trace[start]['observation'] != event or trace[start]['pacing_multiplier'] != CAP):
            raise ValueError('combined replay must boost at the visible first resume')
        for actual, expected in zip(trace, base_trace, strict=True):
            if (actual['health_action'] != expected['health_action']
                    or actual['recovery_event'] != expected['recovery_event']
                    or actual['observation']['opportunities'] != expected['observation']['opportunities']):
                raise ValueError('combined replay changed health actions or opportunity counts')

        early_histories.append(history(base_trace, PULSE_TICK))
        for name, branch_event, branch_trace in (
            (CONTROL, base['event'], base_trace), (PULSE, event, pulse_trace),
        ):
            recovery_histories[name].append(
                None if branch_event is None else history(branch_trace, branch_event['step'])
            )
        rows.append({
            'case': archived['case'], 'minimum_impressions': floor,
            'arms': {name: metrics(controls[name]) for name in ('A', 'B', CONTROL)} | {
                PULSE: metrics(pulse_arm), RECOVERY: metrics(recovery_arm),
                COMBINED: {**candidate, 'shared_pulse_prefix_ticks': start, 'trace': trace[start:]},
            },
        })

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    deltas = {name: scores[name]['net_contribution'] - control_net for name in (PULSE, RECOVERY, COMBINED)}
    return {
        'iteration': 69, 'outcome': 'experiment', 'contract': 'generator-pulse-recovery-v1',
        'summary': 'Crossed the tick-4 early pulse with a first-resume bid increase on paired development cases.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(STAGE_66), str(STAGE_68)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': stage68['minimum_delivery_percent'], 'gate': stage68['gate'],
        'additional_gate': stage68['additional_gate'], 'synthetic_per_conversion': stage68['synthetic_per_conversion'],
        'development_seeds': stage68['development_seeds'], 'scope': 'Twenty reused public development cases.',
        'rule': {'mode': 'deterministic_rule', 'pulse_tick': PULSE_TICK,
                 'early_multiplier': stage68['rule']['one_tick_multiplier'], 'first_resume_multiplier': CAP,
                 'otherwise': 'Keep the strongest frozen rule, including the 3x recovery trial.'},
        'trace_contract': 'Join Stage 60, 66 and 68 by case for archived arms. From the reconstructed Stage 68 '
                          'pulse-at-4 trace prepend shared_pulse_prefix_ticks to the combined suffix.',
        'routing_contract': 'Choose pulse or reserve at tick 4 and adaptive or boost at first resume. Within '
                            'each early choice group by its own pre-action recovery observations. Identical '
                            'histories share a choice. Cases without a recovery event keep the early arm. '
                            'Case metadata and terminal settlement are used only for evaluation.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the combined pulse and recovery contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'net_delta_vs_strongest_control': deltas,
            'joint_gate_pass': {
                name: delta > 0 and all(eligible_net(row, name) is not None for row in rows)
                for name, delta in deltas.items()
            },
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'menu': menu_bound(rows, early_histories, recovery_histories, control_net),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in (STAGE_60, STAGE_66, STAGE_68)]
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('combined pulse and recovery report differs from replay')
            print('Verified combined pulse and recovery report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
