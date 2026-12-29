"""Measure the value of a recovery pacing choice on the frozen tick-8 prefix."""

import argparse
from collections import defaultdict
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_delayed_acceleration import (
    CAP, DELAYED, DEVELOPMENT, FIXED, SOURCE, STAGE_52, STAGE_53, STAGE_54, STAGE_55, all_cases_net,
    best_net, delayed_multiplier,
)
from examples.generator_delayed_acceleration import PRIOR as STAGE_56
from examples.generator_delayed_acceleration import generate as replay_prior
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_reserve import THRESHOLD
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-57-generator.json')
SWITCH_STEP = 8
CONTROL = DELAYED[SWITCH_STEP]
CANDIDATE = 'adaptive_recovery_after_tick_8_switch'
MENU = (CONTROL, CANDIDATE)
SCENARIOS = ('healthy', 'report_delay', 'landing_outage')


def eligible_net(arm, floor):
    return arm['net_contribution'] if fits_gate(arm, floor) else None


def event_bound(histories, nets):
    """Require one common menu choice for each complete pre-action history."""
    groups = defaultdict(list)
    for index, history in enumerate(histories):
        groups[history].append(index)

    results = []
    for members in groups.values():
        options = {name: all_cases_net(nets[i][name] for i in members) for name in MENU}
        results.append({'case_indices': members, 'net_at_floor_by_arm': options,
                        'ceiling_at_floor': best_net(options.values())})
    return all_cases_net(group['ceiling_at_floor'] for group in results), results


def audit(rows, traces, strongest_net):
    nets = [{name: eligible_net(row['arms'][name], row['minimum_impressions']) for name in MENU}
            for row in rows]
    best_per_case = [best_net(values.values()) for values in nets]
    hindsight_net = all_cases_net(best_per_case)
    events = sum(row['recovery_choice_step'] is not None for row in rows)
    result = {
        'trigger_cases': events,
        'hindsight_delivery_cases': sum(net is not None for net in best_per_case),
        'hindsight_delta_at_floor': None if hindsight_net is None else hindsight_net - strongest_net,
    }
    for checkpoint in ('first_degraded_step', 'recovery_choice_step'):
        histories = []
        for row, trace in zip(rows, traces, strict=True):
            step = row[checkpoint]
            histories.append(None if step is None else dumps([tick['observation'] for tick in trace[:step + 1]]))
        ceiling, groups = event_bound(histories, nets)
        delta = None if ceiling is None else ceiling - strongest_net
        result[checkpoint] = {
            'event_history_groups': sum(key is not None for key in set(histories)),
            'groups': groups, 'delta_ceiling_at_floor': delta,
            'positive_headroom_per_event': None if delta is None or not events else max(0.0, delta) / events,
        }
    return result


def generate(stage52, stage53, stage54, stage55, stage56, stage57, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay_prior(stage52, stage53, stage54, stage55, stage56, bank, identity)) != dumps(stage57):
        raise ValueError('stage 57 report differs from replay')

    strongest = stage57['development_summary']['strongest_frozen_control']
    strongest_net = stage54['development_summary']['arms'][strongest]['net_contribution']
    markets = {seed: generate_market(seed, 'nominal') for seed in DEVELOPMENT}
    rows, traces, scored_rows = [], [], []
    for original, phase, prior in zip(stage52['development'], stage54['development'], stage57['development'],
                                      strict=True):
        if original['case'] != phase['case'] or original['case'] != prior['case']:
            raise ValueError('control case does not match')
        a, b = (original['arms'][name] for name in ('A', 'B'))
        floor = delivery_floor(a, b)
        if floor != prior['minimum_impressions']:
            raise ValueError('delivery floor differs from A/B')
        case = Case(**prior['case'])
        archived = prior['arms'][CONTROL]
        control_trace = phase['arms'][FIXED]['trace'][:SWITCH_STEP] + archived['trace']
        candidate = run_arm(
            case, make_market(case, markets[case.seed]), bank.make('generator_feedback', POLICY_SEED), run_episode,
            reserve_rule=partial(delayed_multiplier, start=SWITCH_STEP),
            probe_multiplier=CAP, multiplier=CAP, pacing_rule=partial(adaptive_pacing, threshold=THRESHOLD),
        )
        event = archived['event']
        step = None if event is None else event['step']
        trace = candidate['trace']
        prefix = len(trace) if step is None else step
        degraded = next((tick['observation']['step'] for tick in control_trace
                         if tick['observation']['landing_health'] == 'degraded'), None)
        if (candidate['event'] != event or trace[:prefix] != control_trace[:prefix]
                or [tick['health_action'] for tick in trace] != [tick['health_action'] for tick in control_trace]):
            raise ValueError('suffix choice changed the shared prefix, event, or health actions')
        if (degraded is None) != (step is None):
            raise ValueError('expected one recovery event for every degraded case on this panel')
        if step is not None and (degraded is None or degraded >= step
                                 or control_trace[step - 1]['health_action'] != 'probe'):
            raise ValueError('expected observed degradation before the shared trial')
        rows.append({
            'case': prior['case'], 'minimum_impressions': floor,
            'first_degraded_step': degraded, 'recovery_choice_step': step,
            'arms': {CONTROL: {key: value for key, value in archived.items() if key != 'trace'},
                     CANDIDATE: {**candidate, 'shared_control_prefix_ticks': prefix, 'trace': trace[prefix:]}},
        })
        traces.append(control_trace)
        scored_rows.append({**rows[-1], 'arms': {**rows[-1]['arms'], 'A': a, 'B': b,
                                                 strongest: phase['arms'][strongest]}})

    names = ('A', 'B', strongest, *MENU)
    scores = totals(scored_rows, names)
    delta = scores[CANDIDATE]['net_contribution'] - strongest_net
    return {
        'iteration': 58, 'outcome': 'experiment', 'contract': 'generator-recovery-event-menu-v1',
        'summary': 'Compared fixed and adaptive recovery pacing on the same accelerated prefix and bounded event routing.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'development_seeds': DEVELOPMENT, 'switch_step': SWITCH_STEP, 'trial_multiplier': CAP,
        'fixed_recovery_multiplier': CAP, 'adaptive_threshold': THRESHOLD,
        'minimum_delivery_percent': stage57['minimum_delivery_percent'],
        'synthetic_per_conversion': stage57['synthetic_per_conversion'],
        'gate': stage57['gate'],
        'scope': 'Twenty reused public development cases. No independent validation.',
        'prior_iteration': str(PRIOR), 'control_reports': [str(STAGE_52), str(STAGE_54), str(PRIOR)],
        'trace_contract': 'Rebuild the fixed control from stage 54 higher_both through tick 7, then stage 57 '
                          'accelerate_from_8. Prepend the stated number of its ticks to the adaptive trace.',
        'routing_contract': 'Require identical complete visible observation histories to share a menu choice '
                            'at each tested checkpoint. Net uses final settlement and bounds one choice per '
                            'event within the two-arm menu. Both arms agree in cases without an event.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery event menu contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
            'net_delta_vs_strongest_control': delta,
            'net_delta_vs_isolating_control': scores[CANDIDATE]['net_contribution'] - scores[CONTROL]['net_contribution'],
            'joint_gate_pass': scores[CANDIDATE]['delivery_passes'] == len(rows) and delta > 0,
            'menu': audit(rows, traces, strongest_net),
            'by_scenario': {scenario: totals([row for row in scored_rows if row['case']['scenario'] == scenario], names)
                            for scenario in SCENARIOS},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        paths = (STAGE_52, STAGE_53, STAGE_54, STAGE_55, STAGE_56, PRIOR)
        payload = dumps(generate(*(json.loads(path.read_text()) for path in paths), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery event menu report differs from replay')
            print('Verified recovery event menu report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
