"""Separate first-healthy bids from the post-trial boost in frozen auction replays."""

import argparse
from math import fsum
from pathlib import Path

from examples.generator_recovery_pacing import (
    MULTIPLIERS, Case, cases, delivery_ceiling, dumps, fits_gate, run_arm,
)
from examples.generator_recovery_reserve import (
    CANDIDATES, CONTROLS, evaluate, report_row,
)
from examples.generator_supervision import (
    ACTIONS, DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED, REFUNDS, REVENUE,
    generator_root, load_upstream,
)

SOURCE = 'https://arxiv.org/abs/2605.27811v1'
PRIOR_MISSES = (26903, 26921)
TEST = (27011, 27031)
RESERVE, PROBE = 0.90, 0.50  # Frozen in Stage 42.
OLD_ARMS = (*CONTROLS, *CANDIDATES)
FIXED = {
    'standard_at_cap': (ACTIONS['probe'], MULTIPLIERS[-1]),
    'early_at_cap': (1.0, MULTIPLIERS[-1]),
    'early_above_cap': (1.0, 3.0),
}
ROUTING_MENU = ('early_full', 'early_at_cap', 'early_above_cap')


def paired(case, nominal, bank, settle):
    evaluated = evaluate(case, nominal, bank, settle, (RESERVE,), (PROBE, 1.0))
    row = report_row(evaluated, RESERVE, PROBE)
    market = evaluated['market']
    base = row['arms']['B']['trace']
    for name, (probe, multiplier) in FIXED.items():
        arm = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                      probe_multiplier=probe, multiplier=multiplier)
        if arm['event'] is not None:
            row['relaxed_delivery_ceilings'][name] = {
                'before_probe': row['relaxed_delivery_ceilings']['early_full']['before_probe'],
                'after_probe': delivery_ceiling(market, arm),
            }
        prefix = next((i for i, (left, right) in enumerate(zip(base, arm['trace'], strict=True))
                       if left != right), len(base))
        row['arms'][name] = {**arm, 'shared_B_prefix_ticks': prefix, 'trace': arm['trace'][prefix:]}
    return row


def diagnose(row):
    """Separate the trial and later recovery ticks, including true budget blocks."""
    floor = row['minimum_impressions']
    base = row['arms']['B']['trace']
    result = {}
    for name in (*OLD_ARMS[1:], *FIXED):
        arm = row['arms'][name]
        ticks = base[:arm.get('shared_B_prefix_ticks', 0)] + arm['trace']
        full_step = arm['event']['step']
        trial = ticks[full_step - 1]['settlement']
        full = ticks[full_step:]
        result[name] = {
            'delivery_shortfall': max(0, floor - arm['impressions']),
            'trial_impressions': trial['wins'],
            'later_impressions': sum(tick['settlement']['wins'] for tick in full),
            'later_ticks_at_stage_42_cap': sum(tick['pacing_multiplier'] == MULTIPLIERS[-1]
                                              for tick in full),
            'later_ticks': len(full),
            'post_signal_budget_blocked_wins': trial['budget_blocked_wins'] + sum(
                tick['settlement']['budget_blocked_wins'] for tick in full
            ),
            'unused_budget': arm['budget'] - arm['ad_spend'],
        }
    return result


def totals(rows, names):
    result = {}
    for name in names:
        arms = [row['arms'][name] for row in rows]
        result[name] = {
            field: fsum(arm[field] for arm in arms)
            for field in ('ad_spend', 'outage_spend', 'net_contribution')
        }
        result[name].update({
            field: sum(arm[field] for arm in arms)
            for field in ('impressions', 'mature_conversions', 'healthy_pause_ticks')
        })
        result[name]['hard_overruns'] = sum(arm['hard_overrun'] != 0 for arm in arms)
        result[name]['delivery_passes'] = sum(
            fits_gate(arm, row['minimum_impressions']) for row, arm in zip(rows, arms, strict=True)
        )
        result[name]['recovery_delays'] = [arm['recovery_delay_ticks']
                                            for row, arm in zip(rows, arms, strict=True)
                                            if row['case']['scenario'] == 'landing_outage']
        conversions = result[name]['mature_conversions']
        result[name]['cpa'] = result[name]['ad_spend'] / conversions if conversions else None
    return result


def routing_bound(rows, strongest_net):
    """Optimistic one choice after the shared full-bid trial, scored with hindsight."""
    picks = []
    events = 0
    for row in rows:
        arms = row['arms']
        event = arms['early_full']['event']
        events += event is not None
        names = ROUTING_MENU if event else ('early_full',)
        eligible = [name for name in names if fits_gate(arms[name], row['minimum_impressions'])]
        best = max(eligible, key=lambda name: arms[name]['net_contribution'], default=None)
        picks.append(None if best is None else arms[best]['net_contribution'])
    eligible_cases = sum(pick is not None for pick in picks)
    gain = fsum(picks) - strongest_net if eligible_cases == len(rows) else None
    return {
        'options': ROUTING_MENU, 'eligible_cases': eligible_cases, 'recovery_events': events,
        'net_headroom_over_strongest_control': gain,
        'optimistic_break_even_per_event': gain / events if events and gain is not None and gain > 0 else None,
    }


def generate(bank, identity):
    from scenario_market import generate_market, run_episode

    def replay(case, market):
        return paired(case, market, bank, run_episode)

    diagnostics = []
    for seed in PRIOR_MISSES:
        row = replay(Case(seed, 'landing_outage', (16, 32), 2), generate_market(seed, 'nominal'))
        diagnostics.append({**row, 'recovery_attribution': diagnose(row)})

    test = []
    for seed in TEST:
        market = generate_market(seed, 'nominal')
        test.extend(replay(case, market) for case in cases((seed,)))
    arms = totals(test, (*OLD_ARMS, *FIXED))
    strongest = max(OLD_ARMS, key=lambda name: arms[name]['net_contribution'])
    strongest_net = arms[strongest]['net_contribution']
    return {
        'iteration': 43, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Isolated the recovery bid cap from the trial bid on paired frozen-market cases.',
        'prior_iteration': 'reports/iteration-42-generator.json',
        'contract': 'generator-recovery-pacing-v4', 'source': 'synthetic',
        'identity': identity, 'policy_seed': POLICY_SEED,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'gate': 'Meet 98% of both A and B impressions in every case, stay within the hard budget, '
                'and exceed the highest pooled mature net contribution among all Stage 42 arms.',
        'fixed_rule_identity': {
            name: {'trial_multiplier': probe, 'post_trial_multiplier': boost}
            for name, (probe, boost) in FIXED.items()
        },
        'frozen_stage_42_arms': OLD_ARMS,
        'trace_contract': 'A and B store every tick. Prepend shared_B_prefix_ticks from B to each other trace. '
                          'Only each tick observation and prior actions are available to the rules.',
        'ceiling_scope': 'Settled prefix plus cheapest-first remaining opportunities under the hard budget. '
                         'Prices and future availability are available only to the completed replay.',
        'diagnostic_seeds': PRIOR_MISSES, 'test_seeds': TEST,
        'test_scope': 'New public seeds. Fixed ablations selected before running this panel, with no fit.',
        'routing_scope': 'Hindsight choice of complete rules after a common 1x trial, one choice per recovery. '
                         'Uses mature outcomes to bound this menu, with all recovery events counted.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery-cap contract'},
        'diagnostics': diagnostics,
        'test': test,
        'test_summary': {
            'cases': len(test), 'arms': arms, 'strongest_frozen_control': strongest,
            'positive_gate': {
                name: arms[name]['delivery_passes'] == len(test) and
                arms[name]['net_contribution'] > strongest_net for name in FIXED
            },
            'routing_bound': routing_bound(test, strongest_net),
            'nonoutage': {
                scenario: totals([row for row in test if row['case']['scenario'] == scenario], arms)
                for scenario in ('healthy', 'report_delay')
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery capacity report differs from replay')
            print('Verified recovery capacity report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
