"""Bound delivery and mature net while preserving ordered tick settlement."""

import argparse
from functools import lru_cache
import json
from itertools import accumulate, groupby, product
from math import floor as integer_floor, fsum, inf, isfinite, nextafter
from pathlib import Path

from examples.generator_full_horizon_bound import CAP, CONTROL, EARLY_CAP, PATHS, SOURCE, STAGE_60
from examples.generator_recovery_pacing import MARGIN, Case, delivery_floor, dumps, make_market
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import generator_root, load_upstream

PRIOR = Path('reports/iteration-71-generator.json')
MENU = Path('reports/iteration-70-generator.json')
DELIVERY_PRICES = (0, 8, 12, 16, 20, 24, 28, 32, 40, 48, 64, 96)
NET_PRICES = (0, 0.5, 1.5, 3)
FLOOR_PRICES = (0, 0.04, 0.08, 0.16, 0.32, 0.64)
ROUNDING = 1e-7


def cutoff(price, value):
    """Smallest binary64 scale whose rounded product clears the price."""
    scale = price / value
    while scale * value < price:
        scale = nextafter(scale, inf)
    previous = nextafter(scale, 0)
    while previous * value >= price:
        scale = previous
        previous = nextafter(scale, 0)
    return scale


def tick_offers(batch, scale_cap):
    offers = []
    if scale_cap:
        for value, price, conversion in zip(
            batch.pvalues, batch.clearing_prices, batch.conversions, strict=True,
        ):
            price, value, conversion = float(price), float(value), int(conversion)
            if not isfinite(price) or price <= 0 or not isfinite(value) or conversion not in (0, 1):
                raise ValueError('expected positive fixed prices, finite pValues and binary mature labels')
            if value > 0 and scale_cap * value >= price:
                offers.append((cutoff(price, value), price, conversion))
    ordered = sorted(range(len(offers)), key=lambda index: offers[index][0])
    groups = tuple(tuple(indices) for _, indices in groupby(ordered, key=lambda index: offers[index][0]))
    return tuple((price, conversion) for _, price, conversion in offers), groups


# Scenario variants with the same seed often share identical eligible ticks.
@lru_cache(maxsize=8192)
def tick_score(offers, groups, impression_value, conversion_value, spend_price):
    """Maximum adjusted score with a full quote or any ordered budget prefix."""
    if not offers:
        return 0.0, 0.0, 0.0
    size = 1 << (len(offers) - 1).bit_length()
    totals, prefixes = [0.0] * (2 * size), [0.0] * (2 * size)
    full = prefix = density = 0.0
    for group in groups:
        for index in group:
            price, conversion = offers[index]
            value = impression_value + conversion_value * conversion - spend_price * price
            density = max(density, value / price)
            node = size + index
            totals[node], prefixes[node] = value, max(0.0, value)
            while node > 1:
                node //= 2
                left, right = 2 * node, 2 * node + 1
                totals[node] = totals[left] + totals[right]
                prefixes[node] = max(prefixes[left], totals[left] + prefixes[right])
        # Tied cutoffs activate together, before inspecting any prefix.
        full, prefix = max(full, totals[1]), max(prefix, prefixes[1])
    return full, prefix, density


def dual_bound(ticks, budget, required, *, delivery, budget_price, floor_price):
    impression_value, conversion_value = (1, 0) if delivery else (floor_price, MARGIN)
    spend_price = budget_price if delivery else 1 + budget_price
    scores = [tick_score(*tick, impression_value, conversion_value, spend_price) for tick in ticks]
    preceding = list(accumulate((full for full, _, _ in scores), initial=0.0))
    suffix_density = list(reversed(list(accumulate(
        (density for _, _, density in reversed(scores)), max, initial=0.0,
    ))))
    best = preceding[-1]
    for step, (offers, _) in enumerate(ticks):
        if offers:
            cap = max(price for price, _ in offers)
            # The first rejected win costs more than the remaining budget. Later
            # ticks can spend at most that residual, even with arbitrary selection.
            best = max(best, preceding[step] + scores[step][1]
                       + (cap + ROUNDING) * suffix_density[step + 1])
    return best + budget_price * (budget + ROUNDING) - floor_price * required + ROUNDING


def case_bounds(market, control, prior, floor, proposal_cap):
    budget = control['budget']
    if market.opponent is not None or any(float(value) != budget for value in market.budgets):
        raise ValueError('ordered bound requires fixed clearing prices and a constant budget')
    recovery_step = control['event']['step'] if control['event'] else len(market.batches)
    ticks, eligibility = [], []
    for step, (batch, cpa, archived, previous) in enumerate(zip(
        market.batches, market.cpas, control['trace'], prior['eligibility_by_tick'], strict=True,
    )):
        action = archived['health_action']
        multiplier = CAP if action == 'probe' or step >= recovery_step else EARLY_CAP
        scale_cap = (proposal_cap * (1 + 1e-12) * multiplier) * float(cpa) if action != 'pause' else 0
        tick = tick_offers(batch, scale_cap)
        if (previous['step'] != step or previous['health_action'] != action
                or len(tick[0]) != previous['eligible_opportunities']['phase_cap']):
            raise ValueError('ordered eligibility disagrees with stage 71')
        ticks.append(tick)
        eligibility.append({
            'step': step, 'health_action': action, 'eligible_opportunities': len(tick[0]),
            'distinct_positive_cutoffs': len(tick[1]),
        })
    delivery_upper, delivery_price = min(
        (dual_bound(ticks, budget, floor, delivery=True, budget_price=price, floor_price=0), price)
        for price in DELIVERY_PRICES
    )
    relaxed = prior['bounds']['phase_cap']
    impressions = min(integer_floor(delivery_upper), relaxed['maximum_impressions'])
    net = None
    if impressions >= floor:
        best_net, price, floor_price = min(
            (dual_bound(ticks, budget, floor, delivery=False, budget_price=price, floor_price=extra), price, extra)
            for price, extra in product(NET_PRICES, FLOOR_PRICES)
        )
        net = {
            'upper_bound': min(best_net, relaxed['best_feasible']['net_contribution'] + ROUNDING),
            'ordered_dual_bound': best_net, 'budget_price': price, 'floor_price': floor_price,
        }
    return {
        'maximum_impressions_upper_bound': impressions, 'ordered_delivery_dual_bound': delivery_upper,
        'delivery_budget_price': delivery_price, 'net_at_floor': net, 'eligibility_by_tick': eligibility,
    }


def generate(stage60, menu, prior, identity, proposal_cap):
    from scenario_market import generate_market

    if (not isfinite(proposal_cap) or proposal_cap <= 0 or prior['frozen_proposal_cap'] != proposal_cap
            or any(report['iteration'] != stage or report['identity'] != identity
                   or report['policy_seed'] != prior['policy_seed']
                   or report['development_seeds'] != prior['development_seeds']
                   or report['strongest_frozen_control'] != CONTROL
                   for stage, report in ((60, stage60), (70, menu), (71, prior)))):
        raise ValueError('archive differs from the frozen generator or development panel')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows, gains = [], []
    for frozen, replayed, previous in zip(stage60['development'], menu['development'], prior['development'], strict=True):
        case = Case(**previous['case'])
        controls = frozen['arms']
        floor = delivery_floor(controls['A'], controls['B'])
        arms = previous['arms']
        if (frozen['case'] != previous['case'] or replayed['case'] != previous['case']
                or floor != previous['minimum_impressions'] or floor != replayed['minimum_impressions']
                or arms != {name: metrics(run) for name, run in replayed['arms'].items()}
                or any(arms[name] != metrics(controls[name]) for name in ('A', 'B', CONTROL))):
            raise ValueError('archived cases, floors or scores disagree')
        ordered = case_bounds(make_market(case, markets[case.seed]), controls[CONTROL], previous, floor, proposal_cap)
        net = ordered['net_at_floor']
        for name in PATHS:
            arm = arms[name]
            if (arm['impressions'] > ordered['maximum_impressions_upper_bound']
                    or (arm['impressions'] >= floor and arm['net_contribution'] > net['upper_bound'])):
                raise ValueError('ordered upper bound excludes an observed stage 70 result')
        gain = net['upper_bound'] - arms[CONTROL]['net_contribution'] if net else None
        if gain is not None and (case.scenario == 'landing_outage' or gain >= -ROUNDING):
            gains.append(gain)
        rows.append({
            'case': previous['case'], 'minimum_impressions': floor, 'arms': arms,
            'stage_70_menu_impressions': previous['stage_70_menu_impressions'],
            'stage_71_phase_cap': previous['bounds']['phase_cap'],
            'ordered_bound': ordered, 'net_delta_upper_bound_vs_control': gain,
        })

    delta = fsum(gains) if len(gains) == len(rows) else None
    ruled_out = delta is None or delta <= 0
    return {
        'iteration': 72, 'outcome': 'experiment', 'contract': 'generator-ordered-auction-bound-v1',
        'summary': 'Tightened the whole-episode bound with common tick quotes and ordered settlement.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'control_reports': [str(STAGE_60), str(MENU), str(PRIOR)],
        'strongest_frozen_control': CONTROL, 'frozen_proposal_cap': proposal_cap,
        **{key: prior[key] for key in ('policy_seed', 'development_seeds', 'minimum_delivery_percent', 'gate',
                                      'additional_gate', 'synthetic_per_conversion')},
        'bound_contract': {
            'scope': 'Same twenty public development cases, health actions and phase quote caps as stage 71.',
            'settlement': 'One scalar quote per tick. Affordable wins follow original auction order. '
                          'Relax the first budget-blocked tick to any ordered prefix of a quote. '
                          'After that tick allow arbitrary purchases within its residual budget, '
                          'bounded by the largest eligible price in the blocked tick.',
            'dual': 'Nonnegative prices for budget and delivery constraints give upper bounds, '
                    'using the best bound on each fixed grid and intersecting with stage 71. '
                    'A ceiling above a gate does not establish feasibility. Mature labels and '
                    'prices are evaluator-only. Quote selection relaxes generator feedback and causal information.',
        },
        'rounding_slack': ROUNDING, 'delivery_budget_prices': DELIVERY_PRICES,
        'net_budget_prices': NET_PRICES, 'net_floor_prices': FLOOR_PRICES,
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the ordered auction bound contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'delivery_cases_not_ruled_out': sum(row['ordered_bound']['net_at_floor'] is not None
                                                                  for row in rows),
            'cases_not_ruled_out_by_per_case_gates': len(gains),
            'pooled_net_delta_upper_bound': delta, 'joint_gate_ruled_out': ruled_out,
            'inference_cost_headroom': 0 if ruled_out else None,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = [json.loads(path.read_text()) for path in (STAGE_60, MENU, PRIOR)]
        payload = dumps(generate(*archives, identity, float(bank._load_generator().cap.item())))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('ordered auction bound report differs from replay')
            print('Verified ordered auction bound report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
