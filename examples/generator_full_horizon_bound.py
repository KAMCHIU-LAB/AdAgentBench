"""Bound whole-episode delivery under fixed traffic, clearing prices and budgets."""

import argparse
import json
from math import fsum, isfinite
from pathlib import Path

from examples.generator_multi_pulse import ARMS, CAP, CONTROL, EARLY_CAP, PATHS, SOURCE, STAGE_60
from examples.generator_recovery_economics import EPSILON, purchase_bound
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, make_market
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-70-generator.json')
ENVELOPES = ('phase_cap', 'all_active_3x', 'active_unrestricted_quotes', 'all_traffic')


def horizon_bounds(market, control, floor, proposal_cap):
    """Allow arbitrary subsets within successively wider eligibility envelopes."""
    budget = control['budget']
    if market.opponent is not None or any(float(value) != budget for value in market.budgets):
        raise ValueError('whole-episode bound requires fixed clearing prices and a constant budget')
    if not isfinite(proposal_cap) or proposal_cap <= 0:
        raise ValueError('invalid frozen proposal cap')
    # The frozen generator exponentiates log(cap), so widen the eligibility check for roundoff.
    safe_cap = proposal_cap * (1 + 1e-12)
    prices = {name: ([], []) for name in ENVELOPES}
    recovery_step = control['event']['step'] if control['event'] else len(market.batches)
    ticks = []
    for step, (batch, cpa, tick) in enumerate(zip(
        market.batches, market.cpas, control['trace'], strict=True,
    )):
        action = tick['health_action']
        if action not in ('pause', 'probe', 'resume') or step != tick['settlement']['step']:
            raise ValueError('invalid archived health action or tick')
        phase_multiplier = CAP if action == 'probe' or step >= recovery_step else EARLY_CAP
        phase_scale = (safe_cap * phase_multiplier) * float(cpa)
        generous_scale = (safe_cap * CAP) * float(cpa)
        active = action != 'pause'
        counts = dict.fromkeys(ENVELOPES, 0)
        for value, price, conversion in zip(batch.pvalues, batch.clearing_prices, batch.conversions, strict=True):
            value, price, conversion = float(value), float(price), int(conversion)
            eligibility = (
                active and 0 < phase_scale * value >= price,
                active and 0 < generous_scale * value >= price,
                active,
                True,
            )
            for name, allowed in zip(ENVELOPES, eligibility, strict=True):
                if allowed:
                    prices[name][conversion].append(price)
                    counts[name] += 1
        ticks.append({'step': step, 'health_action': action, 'eligible_opportunities': counts})
    return {
        name: purchase_bound(converting, nonconverting, floor, budget)
        for name, (nonconverting, converting) in prices.items()
    }, ticks


def summarize(rows, name):
    eligible = []
    for row in rows:
        best = row['bounds'][name]['best_feasible']
        if best is None:
            continue
        gain = best['net_contribution'] - row['arms'][CONTROL]['net_contribution']
        if row['case']['scenario'] == 'landing_outage' or gain >= -EPSILON:
            eligible.append(gain)
    delta = fsum(eligible) if len(eligible) == len(rows) else None
    return {
        'delivery_feasible_cases': sum(row['bounds'][name]['best_feasible'] is not None for row in rows),
        'eligible_cases': len(eligible),
        'pooled_net_delta_upper_bound': delta,
        'joint_gate_ruled_out': delta is None or delta <= 0,
    }


def generate(stage60, prior, identity, proposal_cap):
    from scenario_market import generate_market

    if (stage60['iteration'] != 60 or prior['iteration'] != 70
            or any(report['identity'] != identity or report['policy_seed'] != POLICY_SEED
                   or report['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT
                   or report['strongest_frozen_control'] != CONTROL for report in (stage60, prior))
            or stage60['development_seeds'] != prior['development_seeds']):
        raise ValueError('archive differs from the frozen generator or delivery contract')
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows = []
    for frozen, previous in zip(stage60['development'], prior['development'], strict=True):
        case = Case(**frozen['case'])
        controls = frozen['arms']
        floor = delivery_floor(controls['A'], controls['B'])
        menu = max(previous['arms'][name]['impressions'] for name in PATHS)
        if (frozen['case'] != previous['case'] or floor != previous['minimum_impressions']
                or menu != previous['menu_impression_ceiling']
                or any(previous['arms'][name] != metrics(controls[name]) for name in ('A', 'B', CONTROL))):
            raise ValueError('archived paired controls or delivery floor disagree')
        market = make_market(case, markets[case.seed])
        bounds, ticks = horizon_bounds(market, controls[CONTROL], floor, proposal_cap)
        if menu > bounds['phase_cap']['maximum_impressions']:
            raise ValueError('a replayed pacing path exceeds the relaxed bound')
        rows.append({
            'case': frozen['case'], 'minimum_impressions': floor, 'stage_70_menu_impressions': menu,
            'arms': {name: metrics(previous['arms'][name]) for name in ARMS},
            'bounds': bounds, 'eligibility_by_tick': ticks,
        })
    summary = {name: summarize(rows, name) for name in ENVELOPES}
    return {
        'iteration': 71, 'outcome': 'experiment', 'contract': 'generator-full-horizon-bound-v1',
        'summary': 'Bounded whole-episode delivery and at-floor contribution before expanding early pacing.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)],
        'strongest_frozen_control': CONTROL, 'development_seeds': prior['development_seeds'],
        'scope': 'Twenty reused public development cases. Upper bounds only, with no new policy arm.',
        **{key: prior[key] for key in ('minimum_delivery_percent', 'gate', 'additional_gate',
                                      'synthetic_per_conversion')},
        'frozen_proposal_cap': proposal_cap, 'pre_trial_active_multiplier_cap': EARLY_CAP,
        'trial_and_recovery_multiplier_cap': CAP,
        'bound_contract': {
            'phase_cap': 'Keep health actions fixed. Allow any proposal up to the frozen model cap at every tick. '
                         'Allow a multiplier of 1.5 before trial and 3 at trial and after it.',
            'all_active_3x': 'Also allow up to 3 at every active tick.',
            'active_unrestricted_quotes': 'Also remove the quote cap at active ticks.',
            'all_traffic': 'Also include paused ticks. Outage conversions stay zero.',
            'accounting': 'Use the entire case budget for arbitrary subsets at fixed clearing prices. '
                          'Cheapest-first gives maximum volume. Net contribution is optimized separately '
                          'over subsets meeting the floor. Neither calculation preserves auction order, '
                          'generator feedback or causal information. Prices and labels stay evaluator-only.',
        },
        'trace_contract': 'Stage 70 identifies the source trace for each replayed arm. Eligibility counts here '
                          'describe relaxed purchase sets rather than policy decisions or settlements.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under a whole-episode pacing contract'},
        'development': rows, 'development_summary': {'cases': len(rows), 'bounds': summary},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        proposal_cap = float(bank._load_generator().cap.item())
        archives = [json.loads(path.read_text()) for path in (STAGE_60, PRIOR)]
        payload = dumps(generate(*archives, identity, proposal_cap))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('whole-episode bound report differs from replay')
            print('Verified whole-episode bound report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
