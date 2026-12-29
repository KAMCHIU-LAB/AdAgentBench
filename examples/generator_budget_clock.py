"""Replay a settled-budget pacing rule against a fixed early bid increase."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import EARLY_TICKS, early_override
from examples.generator_delayed_acceleration import all_cases_net, best_net
from examples.generator_multi_pulse import (
    ARMS as MENU_ARMS, CAP, CONTROL, EARLY_CAP, RESERVE, SCENARIOS, SOURCE, STAGE_60,
    THRESHOLD, eligible_net,
)
from examples.generator_ordered_auction_bound import MENU
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-72-generator.json')
FIXED = 'fixed_early_cap'
CLOCK = 'budget_clock'
CANDIDATES = (FIXED, CLOCK)
ARMS = (*MENU_ARMS, *CANDIDATES)


def budget_clock(visible):
    """Permit an early boost while settled spend is at or below the linear plan."""
    return early_override(visible, multiplier=EARLY_CAP if visible.budget_left >= visible.time_left else RESERVE)


def summarize(rows):
    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    eligible = {name: [eligible_net(row, name) for row in rows] for name in ARMS[2:]}
    menu_nets = [best_net(options) for options in zip(*eligible.values(), strict=True)]
    hindsight_net = all_cases_net(menu_nets)
    hindsight_delta = None if hindsight_net is None else hindsight_net - control_net
    return {
        'cases': len(rows), 'arms': scores,
        'by_scenario': {
            scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
            for scenario in SCENARIOS
        },
        'candidates': {
            name: {
                'net_delta_vs_strongest_control': scores[name]['net_contribution'] - control_net,
                'per_case_gate_passes': sum(net is not None for net in eligible[name]),
                'joint_gate_pass': all_cases_net(eligible[name]) is not None
                and scores[name]['net_contribution'] > control_net,
            }
            for name in CANDIDATES
        },
        'hindsight_menu': {
            'eligible_cases': sum(net is not None for net in menu_nets),
            'net_delta_at_floor': hindsight_delta,
            'positive_inference_cost_headroom': 0.0 if hindsight_delta is None or hindsight_delta <= 0 else None,
        },
    }


def generate(stage60, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if any(archive['iteration'] != stage or archive['identity'] != identity
           or archive['strongest_frozen_control'] != CONTROL or archive['policy_seed'] != POLICY_SEED
           or archive['development_seeds'] != prior['development_seeds']
           for stage, archive in ((60, stage60), (72, prior))):
        raise ValueError('archive differs from the frozen generator or development panel')

    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    pacing = partial(adaptive_pacing, threshold=THRESHOLD)
    rules = {FIXED: partial(early_override, multiplier=EARLY_CAP), CLOCK: budget_clock}
    rows = []
    for frozen, bound in zip(stage60['development'], prior['development'], strict=True):
        case = Case(**frozen['case'])
        original = frozen['arms']
        base = original[CONTROL]['trace']
        floor = delivery_floor(original['A'], original['B'])
        arms = dict(bound['arms'])
        if (bound['case'] != frozen['case'] or bound['minimum_impressions'] != floor
                or any(arms[name] != metrics(original[name]) for name in ('A', 'B', CONTROL))):
            raise ValueError('archived case, floor or controls disagree')
        market = make_market(case, markets[case.seed])
        for name, rule in rules.items():
            arm = run_arm(
                case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                reserve_rule=rule, probe_multiplier=CAP, multiplier=CAP, pacing_rule=pacing,
            )
            if arm['trace'][0]['observation'] != base[0]['observation'] or arm['budget'] != original[CONTROL]['budget']:
                raise ValueError('initial observations or budgets differ')
            for tick, reference in zip(arm['trace'], base, strict=True):
                if (tick['health_action'] != reference['health_action']
                        or tick['recovery_event'] != reference['recovery_event']
                        or tick['observation']['opportunities'] != reference['observation']['opportunities']):
                    raise ValueError('early pacing changed health actions or opportunities')
            arms[name] = arm
        rows.append({
            'case': frozen['case'], 'minimum_impressions': floor, 'arms': arms,
            'stage_70_menu_impressions': bound['stage_70_menu_impressions'],
            'stage_72_impression_ceiling': bound['ordered_bound']['maximum_impressions_upper_bound'],
        })

    return {
        'iteration': 73, 'outcome': 'experiment', 'contract': 'generator-budget-clock-v1',
        'summary': 'Replayed fixed early acceleration and a settled-budget clock with the same recovery rule.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity,
        'control_reports': [str(STAGE_60), str(MENU), str(PRIOR)],
        'strongest_frozen_control': CONTROL,
        **{key: prior[key] for key in ('policy_seed', 'development_seeds', 'minimum_delivery_percent',
                                      'gate', 'additional_gate', 'synthetic_per_conversion')},
        'scope': 'Twenty reused public development cases.',
        'rules': {
            'mode': 'deterministic_rule', 'early_ticks': list(range(EARLY_TICKS)),
            'reserve_multiplier': RESERVE, 'boost_multiplier': EARLY_CAP,
            FIXED: 'Use the boost on every early resume tick.',
            CLOCK: 'On early resume ticks use the boost if remaining budget fraction is at least '
                   'remaining time fraction, otherwise use the reserve multiplier.',
            'shared_suffix': 'Retain the frozen health rule, reserve rule after the early window, '
                             'trial multiplier and adaptive recovery function with each arm’s own state.',
            'trial_multiplier': CAP, 'adaptive_threshold': THRESHOLD,
        },
        'trace_contract': 'Full traces for the two new rules. Join frozen controls by case to stages 60 and 70.',
        'hindsight_contract': 'Choose among deterministic rules from stages 70 and 73 using final scores. '
                              'The result bounds this menu and does not establish a feasible routing policy.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the budget clock contract'},
        'development': rows, 'development_summary': summarize(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in (STAGE_60, PRIOR)]
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('budget clock report differs from replay')
            print('Verified budget clock report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
