"""Compare trial size and a short recovery boost from a shared opening."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_preoutage_pulse import CAP, CONTROL, RESERVE, STAGE_60, THRESHOLD, eligible_net
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import ACTIONS, POLICY_SEED, generator_root, load_upstream
from examples.generator_visible_routing import route

PRIOR = Path('reports/iteration-75-generator.json')
SOURCE = 'https://arxiv.org/html/2605.27811v1'
BOOST_TICKS = 4
MENU = {
    CONTROL: (CAP, 0),
    'lighter_trial': (ACTIONS['probe'], 0),
    'recovery_window_boost': (CAP, BOOST_TICKS),
    'lighter_trial_and_boost': (ACTIONS['probe'], BOOST_TICKS),
}
CONTROLS = ('A', 'B', CONTROL)
ARMS = ('A', 'B', *MENU)


def recovery_window(visible, event, reference, *, ticks):
    if visible.step - event['step'] < ticks:
        return CAP
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def summarize(rows, traces):
    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    nets = [{name: eligible_net(row, name) for name in MENU} for row in rows]
    selected, _ = route(traces, nets)
    visible = [options[selected[i]] for i, options in enumerate(nets)]
    hindsight = [best_net(options.values()) for options in nets]

    def gate(values):
        net = all_cases_net(values)
        delta = None if net is None else net - control_net
        return {
            'per_case_gate_passes': sum(value is not None for value in values),
            'net_delta_at_floor': delta,
            'joint_gate_pass': delta is not None and delta > 0,
        }

    for i, row in enumerate(rows):
        row['visible_history_selection'] = selected[i]
        row['case_gate_passes'] = {name: net is not None for name, net in nets[i].items()}
    routed = gate(visible)
    return {
        'cases': len(rows), 'arms': scores,
        'rules': {name: {
            **gate([options[name] for options in nets]),
            'net_delta_vs_strongest_control': scores[name]['net_contribution'] - control_net,
        } for name in MENU},
        'hindsight_menu': gate(hindsight),
        'visible_history_menu': routed,
        'positive_inference_cost_upper_bound': max(0.0, routed['net_delta_at_floor'] or 0.0),
    }


def generate(frozen, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    shared_keys = ('development_seeds', 'minimum_delivery_percent', 'synthetic_per_conversion')
    if any(archive['iteration'] != stage or archive['identity'] != identity
           or archive['policy_seed'] != POLICY_SEED or archive['strongest_frozen_control'] != CONTROL
           or any(archive[key] != prior[key] for key in shared_keys)
           for stage, archive in ((60, frozen), (75, prior))):
        raise ValueError('archived generator, development panel or scoring contract differs')

    reserve = partial(early_override, multiplier=RESERVE)
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows, traces = [], []
    for archived, audit in zip(frozen['development'], prior['development'], strict=True):
        case = Case(**archived['case'])
        controls = archived['arms']
        arms = {name: metrics(controls[name]) for name in CONTROLS}
        floor = delivery_floor(arms['A'], arms['B'])
        if (archived['case'] != audit['case'] or floor != audit['minimum_impressions']
                or floor != archived['minimum_impressions']
                or any(arms[name] != audit['arms'][name] for name in CONTROLS)):
            raise ValueError('archived case, controls or delivery floor differ')

        base = controls[CONTROL]
        reference = base['trace']
        trial = next((i for i, tick in enumerate(reference) if tick['health_action'] == 'probe'),
                     len(reference))
        market = make_market(case, markets[case.seed])
        paths = {}
        for name, (probe, boost_ticks) in MENU.items():
            arm = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=reserve, probe_multiplier=probe, multiplier=CAP,
                pacing_rule=partial(recovery_window, ticks=boost_ticks),
            )
            trace = arm['trace']
            if ((name == CONTROL and arm != base) or arm['budget'] != base['budget']
                    or trace[:trial] != reference[:trial]
                    or (trial < len(reference) and trace[trial]['observation'] != reference[trial]['observation'])
                    or any((tick['health_action'], tick['recovery_event'], tick['observation']['opportunities'])
                           != (expected['health_action'], expected['recovery_event'],
                               expected['observation']['opportunities'])
                           for tick, expected in zip(trace, reference, strict=True))):
                raise ValueError('replay changed control, shared prefix, health actions or opportunities')
            paths[name] = trace
            if name != CONTROL:
                arms[name] = {**arm, 'trace': trace[trial:]}

        rows.append({
            'case': archived['case'], 'minimum_impressions': floor, 'shared_control_prefix_ticks': trial,
            'stage_75_selected_arm': audit['selected_archive_arm'],
            'stage_75_case_gate_pass': audit['per_case_gate_pass'],
            'arms': arms,
        })
        traces.append(paths)

    return {
        'iteration': 76, 'outcome': 'experiment', 'contract': 'generator-recovery-window-v1',
        'summary': 'Crossed trial size with a four-tick recovery boost after the strongest rule opening.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'strongest_frozen_control': CONTROL, 'control_report': str(STAGE_60), 'prior_audit': str(PRIOR),
        **{key: prior[key] for key in (*shared_keys, 'gate', 'additional_gate')},
        'scope': 'Twenty reused public development cases. No independent test cases.',
        'mode': 'deterministic_rule',
        'menu': {name: {'trial_multiplier': trial, 'boost_ticks': ticks} for name, (trial, ticks) in MENU.items()},
        'boost_multiplier': CAP, 'adaptive_threshold': THRESHOLD,
        'rule_contract': 'Share the frozen opening and pause until the first visible healthy signal after a '
                         'degraded signal. On that tick use the trial multiplier. From the first resume '
                         'after the settled trial, use the boost for the first four ticks when enabled, '
                         'then resume the frozen adaptive rule on the arm’s own observations.',
        'trace_contract': 'Take A, B and the strongest rule from Stage 60 by case. Each candidate suffix '
                          'starts at the trial; prepend the shared prefix of the strongest rule. '
                          'Empty suffixes retain the complete strongest rule path.',
        'routing_contract': 'Choose among the four archived action paths by tying actions across identical '
                            'pre-decision histories. Rank first by case gate coverage, then eligible '
                            'contribution. Terminal scores are available only to the offline evaluator.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery-window contract'},
        'development': rows, 'development_summary': summarize(rows, traces),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        frozen, prior = (json.loads(path.read_text()) for path in (STAGE_60, PRIOR))
        payload = dumps(generate(frozen, prior, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery window report differs from replay')
            print('Verified recovery window report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
