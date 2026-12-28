"""Bound the economics of reaching the delivery floor after a settled trial."""

import argparse
from dataclasses import asdict
from functools import partial
from itertools import accumulate
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import (
    MARGIN, Case, cases, delivery_floor, dumps, fits_gate, make_market, run_arm,
)
from examples.generator_recovery_reserve import THRESHOLD, reserve_pacing
from examples.generator_recovery_routing import PROBE, RESERVE, expanded_pacing
from examples.generator_recovery_settlement import (
    BASE, CAP, FIXED, PRIOR as STAGE_47, SOURCE, affordable, full_trace,
)
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-48-generator.json')
DEVELOPMENT = (27701, 27733)
ARMS = ('A', 'B', 'combined', BASE, FIXED)
ANCHOR = Case(27611, 'landing_outage', (16, 32), 2)
EPSILON = 1e-9


def purchase_bound(converting, nonconverting, required, budget):
    """Optimize the relaxed suffix over arbitrary subsets of fixed-price auctions."""
    prices = converting + nonconverting
    cheapest = minimum_spend(prices, required)
    cap = affordable(prices, budget)
    best = None
    if required <= cap:
        positive_costs = accumulate(sorted(converting), initial=0.0)
        negative_costs = list(accumulate(sorted(nonconverting), initial=0.0))
        for conversions, cost in enumerate(positive_costs):
            other = max(0, required - conversions)
            if other >= len(negative_costs):
                continue
            spend = cost + negative_costs[other]
            if spend > budget + EPSILON:
                continue
            net = MARGIN * conversions - spend
            if best is None or net > best['net_contribution']:
                best = {
                    'impressions': conversions + other, 'mature_conversions': conversions,
                    'ad_spend': spend, 'net_contribution': net,
                }
    return {
        'eligible_opportunities': len(prices), 'maximum_impressions': cap,
        'minimum_spend_at_floor': cheapest, 'best_feasible': best,
    }


def minimum_spend(prices, required):
    return fsum(sorted(prices)[:required]) if required <= len(prices) else None


def audit(market, fixed, floor):
    """Use the fixed 3x proposal path and post-settlement data in two relaxations."""
    if market.opponent is not None:
        raise ValueError('recovery economics requires fixed clearing prices')
    step = fixed['event']['step']
    prefix = fixed['trace'][:step]
    wins = sum(tick['settlement']['wins'] for tick in prefix)
    conversions = sum(tick['settlement']['conversions'] for tick in prefix)
    spend = prefix[-1]['settlement']['cumulative_spend']
    budget = fixed['budget'] - spend
    required = max(0, floor - wins)
    capped = ([], [])
    unrestricted = ([], [])
    unbought = []
    for batch, tick in zip(market.batches[step:], fixed['trace'][step:], strict=True):
        ledger = tick['settlement']
        scale = tick['effective_ratio'] * ledger['cpa']
        eligible = 0
        for value, price, conversion in zip(batch.pvalues, batch.clearing_prices, batch.conversions, strict=True):
            value, price, conversion = float(value), float(price), int(conversion)
            unrestricted[conversion].append(price)
            if 0 < scale * value >= price:
                capped[conversion].append(price)
                eligible += 1
                if eligible <= ledger['wins']:
                    continue
            unbought.append(price)
        if eligible != ledger['wins'] + ledger['budget_blocked_wins']:
            raise ValueError('3x quote eligibility differs from settlement')
    bounds = {}
    for name, (nonconverting, converting) in (('fixed_3x_quotes', capped), ('unrestricted_quotes', unrestricted)):
        bounds[name] = purchase_bound(converting, nonconverting, required, budget)
    shortfall = max(0, floor - fixed['impressions'])
    extra_spend = minimum_spend(unbought, shortfall)
    unused_budget = fixed['budget'] - fixed['ad_spend']
    return {
        'prefix_ticks': step, 'prefix_impressions': wins, 'prefix_mature_conversions': conversions,
        'prefix_spend': spend, 'remaining_budget': budget, 'required_suffix_impressions': required,
        'lower_bound_purchases_outside_fixed_3x_quotes': max(
            0, required - bounds['fixed_3x_quotes']['maximum_impressions']),
        'keep_actual_wins': {
            'shortfall': shortfall, 'unused_budget': unused_budget, 'minimum_extra_spend': extra_spend,
            'affordable_with_unrestricted_quotes': extra_spend is not None and extra_spend <= unused_budget + EPSILON,
        },
        **bounds,
    }


def paired(case, nominal, bank, settle):
    market = make_market(case, nominal)

    def run(**options):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **options)

    arms = {
        'A': run(original=True),
        'B': run(),
        'combined': run(reserve_rule=partial(reserve_pacing, target=RESERVE), probe_multiplier=PROBE,
                        pacing_rule=partial(adaptive_pacing, threshold=THRESHOLD)),
        BASE: run(probe_multiplier=CAP, pacing_rule=expanded_pacing),
        FIXED: run(probe_multiplier=CAP, multiplier=CAP),
    }
    floor = delivery_floor(arms['A'], arms['B'])
    fixed, adaptive = arms[FIXED], arms[BASE]
    event = fixed['event']
    step = event['step'] if event else len(fixed['trace'])
    if (event != adaptive['event'] or fixed['trace'][:step] != adaptive['trace'][:step]
            or (event is None and fixed['trace'] != arms['B']['trace'])):
        raise ValueError('recovery arms changed the shared prefix or acted without a recovery event')
    audit_row = audit(market, fixed, floor) if event else None

    base_trace = arms['B']['trace']
    for name in ('A', 'combined', BASE, FIXED):
        arm = arms[name]
        common = next((i for i, (left, right) in enumerate(zip(base_trace, arm['trace'], strict=True))
                       if left != right), len(base_trace))
        arms[name] = {**arm, 'shared_B_prefix_ticks': common, 'trace': arm['trace'][common:]}
    return {'case': asdict(case), 'arms': arms, 'minimum_impressions': floor, 'audit': audit_row}


def summarize_bound(rows, name, strongest):
    gains = []
    events = 0
    for row in rows:
        fixed = row['arms'][FIXED]
        diagnostic = row['audit']
        if diagnostic:
            events += 1
            best = diagnostic[name]['best_feasible']
            if best is None:
                continue
            net = MARGIN * diagnostic['prefix_mature_conversions'] - diagnostic['prefix_spend'] + best['net_contribution']
        elif fits_gate(fixed, row['minimum_impressions']):
            net = fixed['net_contribution']
        else:
            continue
        gains.append(net - row['arms'][strongest]['net_contribution'])
    delta = fsum(gains) if len(gains) == len(rows) else None
    return {
        'eligible_cases': len(gains), 'recovery_events': events,
        'covered_cases_delta': fsum(gains) if gains else None,
        'pooled_delta': delta,
        'optimistic_break_even_per_event': delta / events if events and delta is not None and delta > 0 else None,
    }


def generate(prior, trial_report, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 48 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['trial_and_recovery_cap'] != CAP or prior['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT):
        raise ValueError('stage 48 report uses a different generator or trial contract')
    rows = []
    for seed in DEVELOPMENT:
        market = generate_market(seed, 'nominal')
        rows.extend(paired(case, market, bank, run_episode) for case in cases((seed,)))
    scores = totals(rows, ARMS)
    strongest = max(ARMS, key=lambda name: scores[name]['net_contribution'])
    anchor_market = make_market(ANCHOR, generate_market(ANCHOR.seed, 'nominal'))
    anchor_key = json.loads(json.dumps(asdict(ANCHOR)))
    anchor = next(row for row in prior['test'] if row['case'] == anchor_key)
    trial = next(row for row in trial_report['test'] if row['case'] == anchor_key)
    fixed = run_arm(ANCHOR, anchor_market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                    probe_multiplier=CAP, multiplier=CAP)
    archived = anchor['arms'][FIXED]
    prefix = full_trace(trial, BASE)[:archived['shared_trial_prefix_ticks']]
    if fixed != {**{key: val for key, val in archived.items() if key != 'shared_trial_prefix_ticks'},
                 'trace': prefix + archived['trace']}:
        raise ValueError('stage 48 anchor differs from replay')
    return {
        'iteration': 49, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Measured the minimum delivery cost and optimistic mature economic ceiling after a shared 3x trial.',
        'contract': 'generator-recovery-economics-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'gate': 'Meet 98% of both A and B impressions in every case, avoid hard overspend, and exceed the '
                'highest pooled mature net contribution among the five replayed frozen controls.',
        'controls': {'A': 'original generator', 'B': 'visible health supervision',
                      'combined': 'frozen reserve, trial and adaptive rule',
                      BASE: 'no reserve, 3x trial, expanded adaptive suffix',
                      FIXED: 'no reserve, 3x trial, fixed 3x suffix' },
        'scope': 'New public development seeds only. No candidate fitted, no independent validation.',
        'trace_contract': 'For each compressed arm prepend shared_B_prefix_ticks from the same row’s B trace.',
        'audit_scope': 'Suffix-only metrics preserve the settled trial. Relax order and individual purchase selection '
                       'at the realized fixed 3x quotes, then also remove the quote restriction. Perfect final-price '
                       'and binary conversion knowledge is evaluator-only. The fixed-proposal bound is path-specific. '
                       'Minimum spend ignores affordability; best feasible enforces remaining budget and the floor. '
                       'Pooled bounds include unchanged non-recovery cases.',
        'development_seeds': DEVELOPMENT,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery economics audit contract'},
        'anchor': {'case': anchor_key, 'minimum_impressions': anchor['minimum_impressions'],
                   'fixed_impressions': fixed['impressions'], 'fixed_net_contribution': fixed['net_contribution'],
                   'audit': audit(anchor_market, fixed, anchor['minimum_impressions'])},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
            'bounds': {name: summarize_bound(rows, name, strongest)
                       for name in ('fixed_3x_quotes', 'unrestricted_quotes')},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(json.loads(PRIOR.read_text()), json.loads(STAGE_47.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery economics report differs from replay')
            print('Verified recovery economics report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
