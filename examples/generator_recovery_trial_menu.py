"""Measure first-healthy trial capacity and rule-routing headroom."""

import argparse
from dataclasses import asdict
import json
from math import fsum
from pathlib import Path

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, cases, dumps, fits_gate, run_arm
from examples.generator_recovery_routing import expanded_pacing
from examples.generator_recovery_trial import NAMES as CONTROLS, SOURCE, pack, replay, trial_bounds
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-46-generator.json')
ANCHOR = Case(27409, 'landing_outage', (16, 32), 2)
DEVELOPMENT = (27509, 27527)
TEST = (27611, 27631, 27647)
MENU = {'no_reserve': 0.5, 'both': 1.0, 'trial_2x': 2.0, 'trial_3x': 3.0}
NEW = ('trial_2x', 'trial_3x')


def full_trace(row, name):
    arm = row['arms'][name]
    return row['arms']['B']['trace'][:arm.get('shared_B_prefix_ticks', 0)] + arm['trace']


def paired(case, nominal, bank, settle):
    evaluation = replay(case, nominal, bank, settle, (MENU['both'],))
    market = evaluation[0]
    row = pack(case, evaluation, MENU['both'])
    base = full_trace(row, 'no_reserve')
    event = row['arms']['no_reserve']['event']
    step = event['step'] - 1 if event else None

    for name in NEW:
        if step is None:
            row['arms'][name] = row['arms']['no_reserve']
            row['bounds'][name] = None
            continue
        arm = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                      probe_multiplier=MENU[name], pacing_rule=expanded_pacing)
        trace = arm['trace']
        if trace[:step] != base[:step] or trace[step]['observation'] != base[step]['observation']:
            raise ValueError('trial menu changed the common decision prefix')
        row['bounds'][name] = trial_bounds(market, arm)
        shared = min(step, row['arms']['no_reserve']['shared_B_prefix_ticks'])
        row['arms'][name] = {**arm, 'shared_B_prefix_ticks': shared, 'trace': trace[shared:]}

    row['trial_response'] = None if step is None else {
        name: trial_response(row, name, step) for name in MENU
    }
    return row


def trial_response(row, name, step):
    tick = full_trace(row, name)[step]
    ledger = tick['settlement']
    floor = row['minimum_impressions']
    return {
        'step': step,
        'opportunities': tick['observation']['opportunities'],
        'price_eligible': ledger['wins'] + ledger['budget_blocked_wins'],
        'budget_blocked': ledger['budget_blocked_wins'],
        'impressions': ledger['wins'],
        'ad_spend': ledger['spend'],
        'mature_conversions': ledger['conversions'],
        'actual_shortfall': max(0, floor - row['arms'][name]['impressions']),
        'post_trial_ceiling_shortfall': max(0, floor - row['bounds'][name]['after_trial']['maximum_impressions']),
    }


def routing_bound(rows, strongest):
    picks = []
    events = 0
    for row in rows:
        event = row['trial_response'] is not None
        events += event
        names = MENU if event else ('no_reserve',)
        arms = row['arms']
        eligible = [name for name in names if fits_gate(arms[name], row['minimum_impressions'])]
        picks.append(max(eligible, key=lambda name: arms[name]['net_contribution'], default=None))
    covered = [(row, name) for row, name in zip(rows, picks, strict=True) if name is not None]
    covered_delta = (fsum(row['arms'][name]['net_contribution'] for row, name in covered)
                     - fsum(row['arms'][strongest]['net_contribution'] for row, _ in covered))
    headroom = covered_delta if len(covered) == len(rows) else None
    return {
        'eligible_cases': len(covered), 'recovery_events': events, 'choices_in_case_order': picks,
        'best_pooled_fixed_rule': strongest,
        'covered_cases_delta_over_best_fixed_rule': covered_delta if covered else None,
        'net_headroom_over_best_fixed_rule': headroom,
        'optimistic_break_even_per_recovery': (
            headroom / events if events and headroom is not None and headroom > 0 else None
        ),
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 46 or prior['identity'] != identity
            or prior['frozen_trial_multiplier'] != MENU['both']
            or prior['standard_trial_multiplier'] != MENU['no_reserve']):
        raise ValueError('stage 46 replay uses a different generator or trial contract')

    def panel(seeds):
        for seed in seeds:
            nominal = generate_market(seed, 'nominal')
            for case in cases((seed,)):
                yield paired(case, nominal, bank, run_episode)

    anchor_key = {**asdict(ANCHOR), 'window': list(ANCHOR.window)}
    old_anchor = next(row for row in prior['test'] if row['case'] == anchor_key)
    anchor = paired(ANCHOR, generate_market(ANCHOR.seed, 'nominal'), bank, run_episode)
    if (anchor['minimum_impressions'] != old_anchor['minimum_impressions']
            or any(anchor['arms'][name] != arm for name, arm in old_anchor['arms'].items())
            or any(anchor['bounds'][name] != bound for name, bound in old_anchor['bounds'].items())):
        raise ValueError('stage 46 anchor did not reproduce')

    development = list(panel(DEVELOPMENT))
    development_scores = totals(development, MENU)
    selected = max(NEW, key=lambda name: (development_scores[name]['delivery_passes'],
                                          development_scores[name]['net_contribution']))
    test = list(panel(TEST))
    names = (*CONTROLS, *NEW)
    scores = totals(test, names)
    strongest = max(CONTROLS, key=lambda name: scores[name]['net_contribution'])
    best_fixed = max(names, key=lambda name: scores[name]['net_contribution'])
    delta = scores[selected]['net_contribution'] - scores[strongest]['net_contribution']
    return {
        'iteration': 47, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Measured executable first-healthy trial sizes and hindsight routing headroom.',
        'contract': 'generator-recovery-trial-menu-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': prior['policy_seed'],
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'controls': CONTROLS, 'control_identity': prior['arm_identity'], 'trial_menu': MENU, 'candidates': NEW,
        'menu_scope': 'No reserve. Every menu arm uses the same frozen expanded pacing after the trial. '
                      'The only menu choice is the bid multiplier on the first visibly healthy tick.',
        'trace_contract': prior['trace_contract'],
        'bound_scope': prior['bound_scope'],
        'routing_bound_scope': 'Evaluator chooses among realized complete menu arms at the common '
                               'trial observation using mature outcomes. Compare with the best pooled '
                               'fixed rule, including all menu arms and Stage 46 rules, and charge '
                               'one call per recovery event for the per-event cost calculation. '
                               'The covered-case delta restricts both sides to menu-feasible cases.',
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST,
        'fit_order': ['most development delivery and budget passes', 'highest pooled development contribution',
                      'first trial in menu order'],
        'selected_rule': selected, 'development_scores': development_scores,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the first-healthy trial menu contract'},
        'anchor': anchor, 'development': development, 'test': test,
        'test_summary': {
            'cases': len(test), 'arms': scores, 'strongest_frozen_control': strongest,
            'selected_net_delta': delta,
            'positive_gate': scores[selected]['delivery_passes'] == len(test) and delta > 0,
            'routing_bound': routing_bound(test, best_fixed),
            'nonoutage': {scenario: totals([row for row in test if row['case']['scenario'] == scenario], names)
                          for scenario in ('healthy', 'report_delay')},
        },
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
                raise ValueError('recovery trial menu report differs from replay')
            print('Verified recovery trial menu report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
