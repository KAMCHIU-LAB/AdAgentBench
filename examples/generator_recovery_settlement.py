"""Audit the post-trial delivery gap and replay a fixed 3x recovery suffix."""

import argparse
from bisect import bisect_right
from itertools import accumulate
import json
from math import fsum
from pathlib import Path

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_routing import SOURCE, expanded_pacing
from examples.generator_recovery_trial_menu import full_trace
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-47-generator.json')
BASE = 'trial_3x'
FIXED = 'fixed_3x_suffix'
CAP = 3.0


def affordable(prices, budget):
    return bisect_right(list(accumulate(sorted(prices))), budget + 1e-9)


def audit(market, trace, step):
    """Hold observed proposals fixed while relaxing order and then eligibility."""
    prefix_wins = sum(tick['settlement']['wins'] for tick in trace[:step])
    observation = trace[step]['observation']
    budget = observation['budget'] * observation['budget_left']
    all_prices, capped_prices, actual_prices = [], [], []
    ticks = []
    for batch, tick in zip(market.batches[step:], trace[step:], strict=True):
        obs, ledger = tick['observation'], tick['settlement']
        actual_scale = tick['effective_ratio'] * ledger['cpa']
        capped_scale = (obs['proposed_ratio'] * CAP) * ledger['cpa']
        if not 0 <= actual_scale <= capped_scale:
            raise ValueError('post-trial action is outside the audited cap')
        actual, capped = [], []
        for value, price in zip(batch.pvalues, batch.clearing_prices, strict=True):
            value, price = float(value), float(price)
            all_prices.append(price)
            if 0 < capped_scale * value >= price:
                capped.append(price)
            if 0 < actual_scale * value >= price:
                actual.append(price)
        if len(actual) != ledger['wins'] + ledger['budget_blocked_wins']:
            raise ValueError('observed quote eligibility differs from settlement')
        actual_prices.extend(actual)
        capped_prices.extend(capped)
        ticks.append({
            'step': obs['step'], 'opportunities': obs['opportunities'],
            'eligible_at_actual_quote': len(actual), 'eligible_at_capped_quote': len(capped),
            'actual_wins': ledger['wins'], 'budget_blocked': ledger['budget_blocked_wins'],
        })

    actual = prefix_wins + sum(tick['actual_wins'] for tick in ticks)
    ordered_relaxation = prefix_wins + affordable(actual_prices, budget)
    cap_relaxation = prefix_wins + affordable(capped_prices, budget)
    all_relaxation = prefix_wins + affordable(all_prices, budget)
    if not actual <= ordered_relaxation <= cap_relaxation <= all_relaxation:
        raise ValueError('delivery bounds must be nested')
    return {
        'step': step, 'prefix_impressions': prefix_wins, 'remaining_budget': budget,
        'actual_impressions': actual, 'actual_quotes_cheapest_first': ordered_relaxation,
        'capped_quotes_cheapest_first': cap_relaxation, 'unrestricted_cheapest_first': all_relaxation,
        'gap_from_budget_order': ordered_relaxation - actual,
        'gap_from_pacing_below_cap': cap_relaxation - ordered_relaxation,
        'gap_from_quote_cap': all_relaxation - cap_relaxation,
        'ticks': ticks,
    }


def compare(row, market, bank, settle):
    if market.opponent is not None:
        raise ValueError('settlement audit requires fixed clearing prices')
    case = Case(**row['case'])
    base = full_trace(row, BASE)
    replay = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                     probe_multiplier=CAP, pacing_rule=expanded_pacing)
    archived = row['arms'][BASE]
    expected = {key: val for key, val in archived.items() if key != 'shared_B_prefix_ticks'}
    if replay != {**expected, 'trace': base}:
        raise ValueError('stage 47 adaptive trial arm differs from replay')

    fixed = run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle,
                    probe_multiplier=CAP, multiplier=CAP)
    event = replay['event']
    step = event['step'] if event else len(base)
    if (fixed['event'] != event or fixed['trace'][:step] != base[:step]
            or (event and fixed['trace'][step]['observation'] != event)):
        raise ValueError('fixed pacing changed the shared trial prefix or observation')
    audits = None
    if event:
        audits = {BASE: audit(market, base, step), FIXED: audit(market, fixed['trace'], step)}
        if audits[BASE]['unrestricted_cheapest_first'] != row['bounds'][BASE]['after_trial']['maximum_impressions']:
            raise ValueError('stage 47 unrestricted ceiling differs from audit')
    return {
        'case': row['case'], 'minimum_impressions': row['minimum_impressions'],
        'arms': {FIXED: {**fixed, 'trace': fixed['trace'][step:], 'shared_trial_prefix_ticks': step}},
        'audit': audits,
    }


def routing_bound(pairs, strongest):
    """Choose a full suffix with hindsight at the common post-trial observation."""
    choices, gains = [], []
    events = 0
    for row, prior in pairs:
        events += row['audit'] is not None
        arms = {BASE: prior['arms'][BASE], **row['arms']}
        names = (BASE, FIXED) if row['audit'] else (BASE,)
        eligible = [name for name in names if fits_gate(arms[name], row['minimum_impressions'])]
        best = max(eligible, key=lambda name: arms[name]['net_contribution'], default=None)
        choices.append(best)
        if best is not None:
            gains.append(arms[best]['net_contribution'] - prior['arms'][strongest]['net_contribution'])
    delta = fsum(gains)
    full_delta = delta if len(gains) == len(pairs) else None
    return {
        'eligible_cases': len(gains), 'recovery_events': events, 'choices_in_case_order': choices,
        'covered_cases_delta_over_strongest_control': delta if gains else None,
        'net_headroom_over_strongest_control': full_delta,
        'optimistic_break_even_per_recovery': full_delta / events if events and full_delta and full_delta > 0 else None,
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 47 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['trial_menu'][BASE] != CAP or prior['minimum_delivery_percent'] != 98):
        raise ValueError('stage 47 report uses a different generator or trial contract')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['test_seeds']}
    rows = []
    for row in prior['test']:
        case = Case(**row['case'])
        market = make_market(case, markets[case.seed])
        rows.append(compare(row, market, bank, run_episode))

    references = prior['test_summary']['arms']
    strongest = max(references, key=lambda name: references[name]['net_contribution'])
    fixed = totals(rows, (FIXED,))[FIXED]
    delta = fixed['net_contribution'] - references[strongest]['net_contribution']
    return {
        'iteration': 48, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Decomposed the post-trial delivery gap and replayed a same-cap fixed recovery rule.',
        'contract': 'generator-recovery-settlement-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED,
        'minimum_delivery_percent': 98,
        'gate': 'Meet 98% of both A and B impressions in every case, stay within the hard budget, '
                'and exceed the highest pooled mature net contribution among all Stage 47 arms.',
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'scope': 'Stage 47 public reserved cases reused for diagnosis. No fit or independent validation.',
        'reference_arm': BASE, 'candidate': FIXED, 'trial_and_recovery_cap': CAP,
        'trace_contract': 'Match cases by key in Stage 47 test. Prepend shared_trial_prefix_ticks '
                          'from its reconstructed trial_3x trace to the fixed suffix.',
        'audit_scope': 'After the settled trial, first buy cheapest eligible at actual quotes, '
                       'then at the cap applied to realized proposals, then without quote limits. '
                       'These are evaluator-only relaxations using final prices and holding each '
                       'realized proposal path fixed. A changed policy can change later proposals.',
        'routing_scope': 'Choose among the two complete shared-trial suffixes using mature outcomes. '
                         'Charge one hypothetical decision per recovery and compare against the '
                         'strongest pooled Stage 47 control, including on the covered subset.',
        'test_seeds': prior['test_seeds'],
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the post-trial settlement audit contract'},
        'test': rows,
        'test_summary': {
            'cases': len(rows), 'arms': {**references, FIXED: fixed}, 'strongest_frozen_control': strongest,
            'candidate_net_delta': delta,
            'positive_gate': fixed['delivery_passes'] == len(rows) and delta > 0,
            'routing_bound': routing_bound(list(zip(rows, prior['test'], strict=True)), strongest),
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
                raise ValueError('recovery settlement report differs from replay')
            print('Verified recovery settlement report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
