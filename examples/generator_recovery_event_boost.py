"""Replay a bid increase on the first resume tick after a settled trial."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_budget_clock import ARMS as PRIOR_ARMS
from examples.generator_budget_clock import CAP, CONTROL, EARLY_CAP, FIXED, THRESHOLD
from examples.generator_combined_early_pacing import early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_preoutage_pulse import eligible_net
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-73-generator.json')
SOURCE = 'https://arxiv.org/html/2605.27811v1'
BOOSTS = {'resume_2_5x': 2.5, 'resume_3x': CAP}
ARMS = ('A', 'B', CONTROL, FIXED, *BOOSTS)


def event_pacing(visible, event, reference, *, boost):
    if visible.step == event['step']:
        return boost
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def summarize(rows):
    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    candidates = {}
    for name in BOOSTS:
        passes = sum(eligible_net(row, name) is not None for row in rows)
        delta = scores[name]['net_contribution'] - control_net
        candidates[name] = {
            'per_case_gate_passes': passes,
            'net_delta_vs_strongest_control': delta,
            'net_delta_vs_fixed_prefix': scores[name]['net_contribution'] - scores[FIXED]['net_contribution'],
            'joint_gate_pass': passes == len(rows) and delta > 0,
        }

    # The older menu includes distinct opening policies. A resume-time choice cannot change that prefix.
    menus = {}
    for label, names in (
        ('shared_prefix', (FIXED, *BOOSTS)), ('all_tested', (*PRIOR_ARMS[2:], *BOOSTS)),
    ):
        case_nets = [best_net(eligible_net(row, name) for name in names) for row in rows]
        net = all_cases_net(case_nets)
        delta = None if net is None else net - control_net
        menus[label] = {
            'eligible_cases': sum(value is not None for value in case_nets),
            'net_delta_at_floor': delta,
            'positive_inference_cost_upper_bound': 0.0 if delta is None else max(0.0, delta),
        }
    return {'cases': len(rows), 'arms': scores, 'candidates': candidates, 'hindsight_menus': menus}


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 73 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['strongest_frozen_control'] != CONTROL):
        raise ValueError('Stage 73 archive differs from the frozen generator or control')

    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows = []
    for previous in prior['development']:
        case = Case(**previous['case'])
        arms = {name: metrics(arm) for name, arm in previous['arms'].items()}
        floor = delivery_floor(arms['A'], arms['B'])
        if floor != previous['minimum_impressions']:
            raise ValueError('archived floor differs from A/B')
        reference = previous['arms'][FIXED]
        base = reference['trace']
        event = reference['event']
        step = event['step'] if event else len(base)
        if event and (step == 0 or base[step - 1]['health_action'] != 'probe'
                      or not base[step]['recovery_event'] or base[step]['observation'] != event):
            raise ValueError('first resume must follow a settled trial')

        market = make_market(case, markets[case.seed])
        for name, boost in BOOSTS.items():
            arm = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=partial(early_override, multiplier=EARLY_CAP),
                probe_multiplier=CAP, multiplier=CAP, pacing_rule=partial(event_pacing, boost=boost),
            )
            trace = arm['trace']
            if (trace[:step] != base[:step] or arm['event'] != event or arm['budget'] != reference['budget']
                    or (not event and arm != reference)):
                raise ValueError('boost changed shared prefix, event observation or budget')
            for tick, control in zip(trace, base, strict=True):
                if (tick['health_action'] != control['health_action']
                        or tick['recovery_event'] != control['recovery_event']
                        or tick['observation']['opportunities'] != control['observation']['opportunities']):
                    raise ValueError('boost changed health actions or opportunities')
            arms[name] = {**arm, 'trace': trace[step:]}
        rows.append({
            'case': previous['case'], 'minimum_impressions': floor,
            'shared_prefix_ticks': step, 'arms': arms,
        })

    return {
        'iteration': 74, 'outcome': 'experiment', 'contract': 'generator-recovery-event-boost-v1',
        'summary': 'Replayed a single first-resume boost after the fixed early pacing and settled trial.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity,
        'control_report': str(PRIOR), 'strongest_frozen_control': CONTROL,
        **{key: prior[key] for key in ('policy_seed', 'development_seeds', 'minimum_delivery_percent',
                                      'gate', 'additional_gate', 'synthetic_per_conversion')},
        'scope': 'Twenty reused public development cases.',
        'rule': {
            'mode': 'deterministic_rule', 'prefix': FIXED, 'trial_multiplier': CAP,
            'event': 'first_resume_after_settled_trial', 'event_multipliers': BOOSTS,
            'later_adaptive_threshold': THRESHOLD,
        },
        'trace_contract': 'Prepend the recorded number of fixed_early_cap ticks from Stage 73 by case. '
                          'Stage 73 also indexes the archived traces of the comparison arms.',
        'hindsight_contract': 'Final outcomes choose a rule per case. The all-tested menu can change early '
                              'actions and is an upper bound on this menu, not a feasible event router.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the first-resume boost contract'},
        'development': rows, 'development_summary': summarize(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(json.loads(PRIOR.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery event boost report differs from replay')
            print('Verified recovery event boost report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
