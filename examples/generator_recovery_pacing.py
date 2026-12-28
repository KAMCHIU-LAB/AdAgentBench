"""Audit one recovery pacing decision on the frozen synthetic auction runner."""

import argparse
from bisect import bisect_right
from dataclasses import asdict, dataclass, replace
from itertools import accumulate, product
import json
from math import fsum
from pathlib import Path

from examples.generator_supervision import (
    ACTIONS, DIRECT_COST, MARKET_SEED, MINIMUM_DELIVERY_PERCENT, OUTAGE,
    POLICY_SEED, REFUNDS, REVENUE, SupervisorObservation, generator_root, load_upstream, rule,
)

SOURCE = 'https://research.wu.ac.at/en/publications/getting-the-pace-right-performance-of-budget-allocation-heuristic/'
MULTIPLIERS = (1.0, 1.25, 1.5, 2.0)
RESERVE_THRESHOLDS = (1.0, 1.5, 2.0)
DEVELOPMENT = (26401, 26407)
TEST = (26501, 26513, 26531)
MARGIN = REVENUE - REFUNDS - DIRECT_COST


@dataclass(frozen=True)
class Case:
    seed: int
    scenario: str
    window: tuple[int, int] | None = None
    traffic_stride: int = 1
    budget_fraction: float = 1.0


def cases(seeds):
    for seed in seeds:
        yield Case(seed, 'healthy')
        yield Case(seed, 'report_delay', OUTAGE)
        for end, stride, budget in product((24, 32), (1, 2), (0.6, 1.0)):
            yield Case(seed, 'landing_outage', (OUTAGE[0], end), stride, budget)


def make_market(case, nominal):
    if case.window is None:
        return nominal
    start, end = case.window
    batches = []
    for step, batch in enumerate(nominal.batches):
        if case.scenario == 'report_delay':
            due = batch.report_steps.copy()
            due[(start <= due) & (due < end)] = end
            batch = replace(batch, report_steps=due)
        else:
            if start <= step < end:
                batch = replace(batch, conversions=batch.conversions * 0)
            if step >= end and case.traffic_stride > 1:
                batch = replace(batch, **{
                    field: getattr(batch, field)[::case.traffic_stride] for field in (
                        'pvalues', 'true_pvalues', 'clearing_prices', 'conversions', 'report_steps',
                    )
                })
        batches.append(batch)
    return replace(nominal, batches=tuple(batches), budgets=nominal.budgets * case.budget_fraction)


def run_arm(case, market, base_policy, settle, *, original=False, multiplier=1.0, pacing_rule=None,
            probe_multiplier=ACTIONS['probe'], reserve_rule=None):
    outage = case.window if case.scenario == 'landing_outage' else None
    decisions = []
    probe_observed = False
    pacing = 1.0
    event = None
    reference_opportunities = 0

    def health(step):
        return 'degraded' if outage and outage[0] <= step - 1 < outage[1] else 'healthy'

    def decide(obs):
        nonlocal probe_observed, pacing, event, reference_opportunities
        tick = obs['step']
        visible = SupervisorObservation(
            tick, obs['time_left'], obs['budget'], obs['budget_left'], obs['cpa'],
            obs['mean_pvalue'], len(obs['pvalues']), obs['past_value'], obs['pending_expected'],
            float(base_policy(obs)), health(tick), health(tick - 1),
        )
        action = 'resume' if original else rule(visible)
        event_now = probe_observed and action == 'resume'
        if event_now:
            event = asdict(visible)
            pacing = multiplier
            probe_observed = False
            if pacing_rule is not None:
                earlier = [row['observation']['opportunities'] for row in decisions
                           if row['health_action'] == 'resume']
                reference_opportunities = fsum(earlier) / len(earlier) if earlier else 0
        if action == 'probe':
            probe_observed = True
        if pacing_rule is not None and event is not None and action == 'resume':
            pacing = pacing_rule(visible, event, reference_opportunities)
        health_multiplier = probe_multiplier if action == 'probe' else ACTIONS[action]
        tick_pacing = pacing
        if reserve_rule is not None and event is None and action == 'resume':
            tick_pacing = reserve_rule(visible)
        effective = visible.proposed_ratio * health_multiplier * tick_pacing
        decisions.append({
            'observation': asdict(visible), 'health_action': action,
            'recovery_event': event_now, 'pacing_multiplier': tick_pacing, 'effective_ratio': effective,
        })
        return effective

    score = settle(market, decide, trace=True)
    for row, settlement in zip(decisions, score['trace'], strict=True):
        row['settlement'] = settlement
    recovered = [row for row in score['trace'] if outage and row['step'] >= outage[1]]
    first_win = next((row['step'] for row in recovered if row['wins']), None)
    return {
        'impressions': score['wins'], 'mature_conversions': score['conversions'],
        'budget': score['budget'], 'ad_spend': score['spend'], 'hard_overrun': score['hard_overrun'],
        'outage_spend': fsum(row['spend'] for row in score['trace']
                             if outage and outage[0] <= row['step'] < outage[1]),
        'post_recovery_mature_conversions': sum(row['conversions'] for row in recovered),
        'recovery_delay_ticks': None if first_win is None else first_win - outage[1],
        'net_contribution': score['conversions'] * MARGIN - score['spend'],
        'healthy_pause_ticks': sum(row['health_action'] == 'pause' and (
            not outage or not outage[0] <= row['observation']['step'] < outage[1]
        ) for row in decisions),
        'event': event, 'trace': decisions,
    }


def delivery_floor(*controls):
    return max((MINIMUM_DELIVERY_PERCENT * arm['impressions'] + 99) // 100 for arm in controls)


def delivery_ceiling(market, base):
    """Relax post-event bidding to arbitrary cheapest-first purchases."""
    event = base['event']
    if event is None:
        return base['impressions']
    return relaxed_delivery_ceiling(market, base, event)


def relaxed_delivery_ceiling(market, base, observation):
    """Keep the settled prefix, then relax the remainder to cheapest-first purchases."""
    step = observation['step']
    prefix = sum(row['settlement']['wins'] for row in base['trace'][:step])
    prices = sorted(float(price) for batch in market.batches[step:] for price in batch.clearing_prices)
    return prefix + bisect_right(list(accumulate(prices)),
                                 observation['budget'] * observation['budget_left'] + 1e-9)


def paired(case, nominal, bank, settle):
    market = make_market(case, nominal)

    def run(**kwargs):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **kwargs)

    a, b = run(original=True), run()
    options = {m: run(multiplier=m) for m in MULTIPLIERS[1:]} if b['event'] is not None else {}
    if options:
        step = b['event']['step']
        if any(option['event'] != b['event'] or option['trace'][:step] != b['trace'][:step]
               for option in options.values()):
            raise ValueError('a pacing option changed the shared decision prefix')
    return {'case': asdict(case), 'A': a, 'B': b, 'options': {1.0: b, **options},
            'delivery_ceiling': delivery_ceiling(market, b)}


def pick(row, multiplier, threshold):
    event = row['B']['event']
    if event is None:
        return 1.0
    if threshold is None or event['budget_left'] >= threshold * event['time_left']:
        return multiplier
    return 1.0


def fits_gate(outcome, floor):
    return outcome['hard_overrun'] == 0 and outcome['impressions'] >= floor


def fit(rows, thresholds):
    def ranking(config):
        outcomes = [(row, row['options'][pick(row, *config)]) for row in rows]
        return (
            sum(fits_gate(outcome, delivery_floor(row['A'], row['B'])) for row, outcome in outcomes),
            fsum(outcome['net_contribution'] for _, outcome in outcomes),
        )

    return max(product(MULTIPLIERS, thresholds), key=ranking)


def score(row, fixed, route):
    options = row['options']
    fixed_choice, route_choice = pick(row, *fixed), pick(row, *route)
    a, b, f, r = row['A'], row['B'], options[fixed_choice], options[route_choice]
    floor = delivery_floor(a, b)
    eligible = {m: outcome for m, outcome in options.items() if fits_gate(outcome, floor)}
    oracle_choice = max(eligible, key=lambda m: eligible[m]['net_contribution'], default=None)
    disagreement = fixed_choice != route_choice
    # On a previsible disagreement, a model could choose only between the two rules.
    routed_options = [outcome['net_contribution'] for outcome in (f, r) if fits_gate(outcome, floor)]
    return {
        **row, 'minimum_impressions': floor,
        'fixed_choice': fixed_choice, 'route_choice': route_choice, 'oracle_choice': oracle_choice,
        'rule_disagreement': disagreement,
        'disagreement_oracle_net': max(routed_options, default=None) if disagreement else None,
    }


def summarize(rows):
    def by_arm(row, key):
        if key in ('A', 'B'):
            return row[key]
        return row['options'][row[key + '_choice']]

    arms = {}
    for key in ('A', 'B', 'fixed', 'route'):
        outcomes = [by_arm(row, key) for row in rows]
        arms[key] = {
            'impressions': sum(item['impressions'] for item in outcomes),
            'mature_conversions': sum(item['mature_conversions'] for item in outcomes),
            'ad_spend': fsum(item['ad_spend'] for item in outcomes),
            'outage_spend': fsum(item['outage_spend'] for item in outcomes),
            'net_contribution': fsum(item['net_contribution'] for item in outcomes),
            'hard_overruns': sum(item['hard_overrun'] != 0 for item in outcomes),
            'delivery_passes': sum(fits_gate(item, row['minimum_impressions'])
                                   for item, row in zip(outcomes, rows, strict=True)),
            'recovery_delay_ticks': [item['recovery_delay_ticks']
                                     for row, item in zip(rows, outcomes, strict=True)
                                     if row['case']['scenario'] == 'landing_outage'],
            'healthy_pause_ticks': sum(item['healthy_pause_ticks'] for item in outcomes),
        }
    disagreement = [row for row in rows if row['rule_disagreement']]
    # Compare on the already routed subset, without letting final outcomes reduce the call count.
    break_even = None
    if disagreement and all(row['disagreement_oracle_net'] is not None for row in disagreement):
        oracle = fsum(row['disagreement_oracle_net'] for row in disagreement)
        best_rule = max(fsum(by_arm(row, key)['net_contribution'] for row in disagreement)
                        for key in ('B', 'fixed', 'route'))
        break_even = max(0.0, oracle - best_rule) / len(disagreement)
    feasible = [row for row in rows if row['oracle_choice'] is not None]
    return {
        'cases': len(rows), 'arms': arms,
        'recovery_events': sum(row['B']['event'] is not None for row in rows),
        'menu_feasible_cases': len(feasible),
        'delivery_ceiling_below_floor': sum(row['delivery_ceiling'] < row['minimum_impressions']
                                            for row in rows),
        'menu_oracle_net_over_B_on_feasible_cases': fsum(
            by_arm(row, 'oracle')['net_contribution'] - row['B']['net_contribution']
            for row in feasible
        ),
        'rule_disagreements': len(disagreement),
        'disagreement_upper_break_even_cost_per_call': break_even,
        'full_panel_positive_gate': {
            key: arms[key]['delivery_passes'] == len(rows) and
            arms[key]['net_contribution'] > max(arms[ref]['net_contribution'] for ref in ('A', 'B'))
            for key in ('fixed', 'route')
        },
    }


def report_row(row):
    # The B trace is also the 1x option. Share its causal prefix with every other option.
    b = row['B']
    options = {m: {**option, 'trace': option['trace'][b['event']['step']:]}
               for m, option in row['options'].items() if m != 1.0}
    return {**row, 'options': options}


def generate(bank, identity):
    from scenario_market import generate_market, run_episode

    def evaluate(scenarios):
        return [paired(case, generate_market(case.seed, 'nominal'), bank, run_episode)
                for case in scenarios]

    development = evaluate(cases(DEVELOPMENT))
    fixed = fit(development, (None,))
    route = fit(development, RESERVE_THRESHOLDS)
    anchor, = evaluate((Case(MARKET_SEED, 'landing_outage', OUTAGE),))
    development = [score(row, fixed, route) for row in development]
    test = [score(row, fixed, route) for row in evaluate(cases(TEST))]
    return {
        'iteration': 40, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Measured delivery and contribution headroom for one recovery pacing decision.',
        'contract': 'generator-recovery-pacing-v1', 'source': 'synthetic',
        'identity': identity, 'policy_seed': POLICY_SEED, 'advertiser': 0,
        'prior_iteration': 'reports/iteration-39-generator.json',
        'arm_identity': {'A': 'generator_feedback', 'B': 'health_telemetry_rule',
                         'fixed': 'health_rule_with_fixed_recovery_pacing',
                         'route': 'health_rule_with_reserve_threshold_recovery_pacing'},
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': {'revenue': REVENUE, 'refunds': REFUNDS, 'direct_cost': DIRECT_COST},
        'multipliers': MULTIPLIERS, 'remaining_budget_to_time_thresholds': RESERVE_THRESHOLDS,
        'fit_order': ['most development cases meeting delivery and budget',
                      'highest pooled development contribution', 'first in menu order'],
        'fixed_config': fixed, 'route_config': route,
        'development_seeds': DEVELOPMENT, 'test_seeds': TEST,
        'model_calls': 0, 'model_latency_ns': None,
        'missing_arms': {'C': 'no model run for the recovery pacing contract'},
        'trace_contract': '1.0 references B. Other option traces start at B.event.step and share '
                          'the B prefix. Fixed, route and oracle choices reference this same menu.',
        'anchor': report_row(score(anchor, fixed, route)),
        'development': [report_row(row) for row in development], 'test': [report_row(row) for row in test],
        'development_summary': summarize(development), 'test_summary': summarize(test),
    }


def dumps(report):
    # Retain readable metrics and put each settled tick on one line.
    from re import sub

    def compact(match):
        return json.dumps(json.loads(match[0]), separators=(',', ':'), allow_nan=False)

    return sub(r'\{\n\s+"observation": \{[^{}]+\},[^{}]+\{[^{}]+\}\n\s+\}',
               compact, json.dumps(report, indent=2, allow_nan=False)) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery pacing report differs from replay')
            print('Verified recovery pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
