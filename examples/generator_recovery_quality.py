"""Test a visible-value pacing rule after the shared recovery trial."""

import argparse
from functools import partial
from itertools import product
import json
from math import fsum
from pathlib import Path

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_economics import ARMS, BASE, CAP, FIXED, SOURCE, paired
from examples.generator_recovery_pacing import Case, cases, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-49-generator.json')
TEST = (27803, 27817, 27847)
GRID = tuple(product((0.90, 1.00), (1.5, 2.0)))
FROZEN = 'quality_rule'


def quality_pacing(visible, event, reference, *, threshold, weak_multiplier):
    """Reduce the bid multiplier when this batch's mean pValue falls below the event anchor."""
    if visible.mean_pvalue < threshold * event['mean_pvalue']:
        return weak_multiplier
    return CAP


def trace(row, name):
    arm = row['arms'][name]
    return row['arms']['B']['trace'][:arm.get('shared_B_prefix_ticks', 0)] + arm['trace']


def candidate(row, market, bank, settle, config):
    threshold, weak_multiplier = config
    arm = run_arm(Case(**row['case']), market, bank.make('generator_feedback', POLICY_SEED), settle,
                  probe_multiplier=CAP, pacing_rule=partial(
                      quality_pacing, threshold=threshold, weak_multiplier=weak_multiplier))
    fixed = row['arms'][FIXED]
    fixed_trace = trace(row, FIXED)
    event = fixed['event']
    step = event['step'] if event else len(fixed_trace)
    if arm['event'] != event or arm['trace'][:step] != fixed_trace[:step]:
        raise ValueError('quality rule changed the shared recovery prefix')
    base = row['arms']['B']['trace']
    common = next((i for i, (a, b) in enumerate(zip(base, arm['trace'], strict=True)) if a != b), len(base))
    return {**arm, 'shared_B_prefix_ticks': common, 'trace': arm['trace'][common:]}


def ranking(score):
    return score['delivery_passes'], score['net_contribution']


def test_summary(rows):
    scores = totals(rows, (*ARMS, FROZEN))
    strongest = max(ARMS, key=lambda name: scores[name]['net_contribution'])
    challenger = scores[FROZEN]
    delta = challenger['net_contribution'] - scores[strongest]['net_contribution']
    eligible = []
    events = 0
    for row in rows:
        arms = row['arms']
        events += arms[FIXED]['event'] is not None
        choices = [name for name in (BASE, FIXED, FROZEN) if fits_gate(arms[name], row['minimum_impressions'])]
        if choices:
            eligible.append(max(arms[name]['net_contribution'] for name in choices))
    headroom = fsum(eligible) - scores[strongest]['net_contribution'] if len(eligible) == len(rows) else None
    non_outage = [row for row in rows if row['case']['scenario'] != 'landing_outage']
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'net_delta': delta, 'joint_gate_pass': challenger['delivery_passes'] == len(rows) and delta > 0,
        'non_outage': {
            scenario: totals([row for row in non_outage if row['case']['scenario'] == scenario], ('B', FROZEN))
            for scenario in ('healthy', 'report_delay')
        },
        'hindsight_menu': {
            'options': (BASE, FIXED, FROZEN), 'eligible_cases': len(eligible), 'recovery_events': events,
            'net_headroom_over_strongest_control': headroom,
            'optimistic_break_even_per_event': headroom / events if events and headroom is not None and headroom > 0
            else None,
        },
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 49 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT
            or set(prior['development_seeds']) & set(TEST)):
        raise ValueError('stage 49 report uses a different generator or panel contract')
    menu = dict(zip(('quality_1', 'quality_2', 'quality_3', 'quality_4'), GRID, strict=True))
    development = []
    nominal_by_seed = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    for old in prior['development']:
        case = Case(**old['case'])
        market = make_market(case, nominal_by_seed[case.seed])
        if old['minimum_impressions'] != delivery_floor(old['arms']['A'], old['arms']['B']):
            raise ValueError('development floor differs from A/B traces')
        development.append({
            'case': old['case'], 'minimum_impressions': old['minimum_impressions'],
            'arms': {**old['arms'], **{
                name: candidate(old, market, bank, run_episode, config) for name, config in menu.items()
            }},
        })
    dev_scores = totals(development, (*ARMS, *menu))
    selected = max(menu, key=lambda name: ranking(dev_scores[name]))

    test = []
    for seed in TEST:
        nominal = generate_market(seed, 'nominal')
        for case in cases((seed,)):
            row = paired(case, nominal, bank, run_episode)
            del row['audit']
            market = make_market(case, nominal)
            row['arms'][FROZEN] = candidate(row, market, bank, run_episode, menu[selected])
            test.append(row)
    return {
        'iteration': 50, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Tested a visible pValue threshold for post-trial pacing against five frozen same-market controls.',
        'contract': 'generator-recovery-quality-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'gate': 'Meet 98% of A and B impressions in every case with zero hard overspend and exceed the '
                'highest pooled mature net contribution among the five frozen controls.',
        'controls': prior['controls'],
        'rule': 'After the same 3x trial, use the weak multiplier if current mean pValue is strictly below '
                'threshold times first post-trial mean pValue, otherwise 3x. Only visible observations inform pacing.',
        'menu_fields': ('relative_mean_pvalue_threshold', 'weak_multiplier'),
        'menu': menu, 'fit_order': ('delivery and budget passes', 'pooled mature contribution', 'first in menu order'),
        'selected': selected, 'development_seeds': prior['development_seeds'], 'test_seeds': TEST,
        'trace_contract': prior['trace_contract'],
        'hindsight_scope': 'One complete same-prefix rule per case chosen after settlement. Any per-event '
                           'break-even is an upper bound for this rule menu, conditional on every case meeting the gate.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery quality contract'},
        'development': development, 'development_summary': {'cases': len(development), 'arms': dev_scores},
        'test': test, 'test_summary': test_summary(test),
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
                raise ValueError('recovery quality report differs from replay')
            print('Verified recovery quality report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
