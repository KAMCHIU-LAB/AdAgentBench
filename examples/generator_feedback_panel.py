"""Measure headroom for one mid-flight configuration change on paired synthetic markets."""

import argparse
import json
from math import fsum
from pathlib import Path

from examples.generator_supervision import (DIRECT_COST, MINIMUM_DELIVERY_PERCENT, POLICY_SEED,
                                            REFUNDS, REVENUE, generator_root, load_upstream)

CANDIDATES = (0.0, 0.25, 0.5, 1.0)
SWITCH_STEP = 12
SCENARIOS = ('nominal', 'delayed', 'pcvr_high', 'pcvr_low', 'small_budget', 'responsive_opponents')
SEEDS = {'development': (701, 709, 719, 727), 'test': (1009, 1013, 1019, 1021)}
ADVERTISERS = (1, 4)


def context(obs):
    return {
        'budget': obs['budget'], 'budget_remaining_fraction': obs['budget_left'],
        'target_cpa': obs['cpa'], 'time_remaining_fraction': obs['time_left'],
        'mean_pcvr': obs['mean_pvalue'], 'reported_conversions': obs['past_value'],
        'past_expected_wins': obs['past_expected_wins'], 'pending_expected': obs['pending_expected'],
        'opportunities': len(obs['pvalues']),
    }


def pending_share(observation):
    return observation['pending_expected'] / max(observation['past_expected_wins'], 1e-12)


def candidate_run(bank, market, select):
    from scenario_market import run_episode

    def make(fraction):
        return bank.make('generator_feedback', POLICY_SEED, feedback_fraction=fraction)

    observation, fraction, policy = None, 0.0, make(0.0)
    warmup = []

    def decide(obs):
        nonlocal observation, fraction, policy
        if obs['step'] < SWITCH_STEP:
            warmup.append(obs)
        elif obs['step'] == SWITCH_STEP:
            observation = context(obs)
            fraction = select(observation)
            if fraction != 0.0:
                policy = make(fraction)
                for earlier in warmup:
                    policy(earlier)
        return policy(obs)

    score = run_episode(market, decide)
    return observation, {
        'feedback_fraction': fraction, 'impressions': score['wins'],
        'mature_conversions': score['conversions'], 'ad_spend': score['spend'],
        'net_contribution': score['conversions'] * (REVENUE - REFUNDS - DIRECT_COST) - score['spend'],
        'hard_overrun': score['hard_overrun'],
    }


def paired_cases(bank, split):
    from scenario_market import generate_market

    rows = []
    for seed in SEEDS[split]:
        for scenario in SCENARIOS:
            for advertiser in ADVERTISERS:
                market = generate_market(seed, scenario, advertiser, opponent_split=split)
                candidates = []
                for fraction in CANDIDATES:
                    observed, result = candidate_run(bank, market, lambda _, f=fraction: f)
                    if candidates and observed != observation:
                        raise ValueError('warm-up changed before the configuration decision')
                    observation = observed
                    candidates.append(result)
                rows.append({'seed': seed, 'scenario': scenario, 'advertiser': advertiser,
                             'observation': observation, 'candidates': candidates})
    return rows


def at(row, fraction):
    return row['candidates'][CANDIDATES.index(fraction)]


def eligible(result, *controls):
    return result['hard_overrun'] == 0 and all(
        100 * result['impressions'] >= MINIMUM_DELIVERY_PERCENT * item['impressions']
        for item in controls
    )


def net(rows, select):
    return fsum(at(row, select(row))['net_contribution'] for row in rows)


def fit(rows):
    def fixed(fraction):
        return lambda _: fraction

    def allowed(select):
        return all(eligible(at(row, select(row)), at(row, 0.0)) for row in rows)

    selected = max((f for f in CANDIDATES if allowed(fixed(f))), key=lambda f: net(rows, fixed(f)))
    best_rule = {'minimum_pending_share': 0.0, 'maximum_pacing_ratio': 0.0,
                 'default': selected, 'adjusted': selected}
    best_net = net(rows, fixed(selected))
    for pending in (0.1, 0.25, 0.5, 0.65, 0.75):
        for pacing in (0.4, 0.6, 0.8, 1.0, 1.25, 2.0):
            for fraction in CANDIDATES:
                rule = {'minimum_pending_share': pending, 'maximum_pacing_ratio': pacing,
                        'default': selected, 'adjusted': fraction}

                def pick(row):
                    return apply_rule(rule, row['observation'])

                if allowed(pick) and (profit := net(rows, pick)) > best_net:
                    best_net = profit
                    best_rule = rule
    return selected, best_rule


def apply_rule(rule, observation):
    elapsed = 1 - observation['time_remaining_fraction']
    pacing = (1 - observation['budget_remaining_fraction']) / elapsed
    if (pending_share(observation) >= rule['minimum_pending_share']
            and pacing <= rule['maximum_pacing_ratio']):
        return rule['adjusted']
    return rule['default']


def score(row, fixed, rule):
    a, b = at(row, 0.0), at(row, fixed)
    b2 = at(row, apply_rule(rule, row['observation']))
    options = [outcome for outcome in row['candidates'] if eligible(outcome, a, b, b2)]
    oracle = max(options, key=lambda x: x['net_contribution'], default=None)
    return {**row, 'A': a, 'B_fixed': b, 'B_context_rule': b2, 'oracle': oracle}


def generate(bank, identity):
    development = paired_cases(bank, 'development')
    fixed, rule = fit(development)
    holdout = [score(row, fixed, rule) for row in paired_cases(bank, 'test')]
    controls = {arm: fsum(row[arm]['net_contribution'] for row in holdout)
                for arm in ('A', 'B_fixed', 'B_context_rule')}
    oracle = (None if any(row['oracle'] is None for row in holdout)
              else fsum(row['oracle']['net_contribution'] for row in holdout))
    headroom = None if oracle is None else oracle - max(controls.values())
    return {
        'protocol': 'feedback-fraction-panel-v1', 'source': 'synthetic',
        'identity': identity, 'candidates': CANDIDATES, 'switch_step': SWITCH_STEP,
        'seeds': SEEDS, 'scenarios': SCENARIOS, 'advertisers': ADVERTISERS,
        'minimum_delivery_percent_per_market': MINIMUM_DELIVERY_PERCENT,
        'net_margin_before_spend_per_mature_conversion': REVENUE - REFUNDS - DIRECT_COST,
        'fixed_control': fixed, 'context_rule': rule,
        'development': development, 'held_out': holdout, 'totals': controls,
        'oracle_total': oracle, 'oracle_headroom_over_strongest_control': headroom,
        'oracle_headroom_per_campaign_decision': None if headroom is None else headroom / len(holdout),
        'oracle_uses_outcomes': True, 'agent_model_calls': 0,
    }


def compare_agent(panel, model_identity, decisions):
    """Recompute a gated Agent's outcomes from a frozen panel and saved decisions."""
    arms = ('A', 'B_fixed', 'B_context_rule')
    rows = []
    consumed = 0
    for row in panel['held_out']:
        rule = row['B_context_rule']['feedback_fraction']
        routed = rule != panel['fixed_control']
        if routed:
            if consumed >= len(decisions):
                raise ValueError('missing decision on a routed campaign')
            decision = decisions[consumed]
            consumed += 1
            if decision['case'] != [row['seed'], row['scenario'], row['advertiser']]:
                raise ValueError('decision order does not match held-out campaign order')
            fraction = decision['feedback_fraction']
            if type(fraction) not in (int, float) or fraction not in CANDIDATES:
                raise ValueError('invalid feedback fraction')
        else:
            fraction = rule
        outcome = at(row, fraction)
        rows.append({
            'case': [row['seed'], row['scenario'], row['advertiser']],
            'model_called': routed, 'C': outcome,
            'passes_delivery_and_budget': eligible(outcome, *(row[arm] for arm in arms)),
            'paired_contribution_deltas': {arm: outcome['net_contribution'] - row[arm]['net_contribution']
                                           for arm in arms},
        })
    if len(decisions) != consumed or consumed == 0:
        raise ValueError('invalid number of routed decisions')
    controls = panel['totals']
    net_contribution = fsum(row['C']['net_contribution'] for row in rows)
    advantage = net_contribution - max(controls.values())
    delivery = all(row['passes_delivery_and_budget'] for row in rows)
    return {
        'protocol': panel['protocol'], 'model_identity': model_identity, 'decisions': decisions,
        'checked_cases': len(rows), 'model_calls': consumed, 'cases': rows,
        'control_totals': controls, 'agent_net_before_model_cost': net_contribution,
        'advantage_before_model_cost': advantage, 'delivery_and_budget_pass': delivery,
        'cost_per_call': None, 'break_even_cost_per_call': advantage / consumed if advantage > 0 else None,
        'admitted': None if delivery and advantage > 0 else False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    parser.add_argument('--verify-agent', type=Path)
    args = parser.parse_args()
    bank, identity = load_upstream(generator_root())
    report = generate(bank, identity)
    text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    if args.verify_agent is not None:
        saved = json.loads(args.verify_agent.read_text())
        replay = compare_agent(report, saved['model_identity'], saved['decisions'])
        if replay != saved:
            parser.error('agent feedback panel replay differs from saved report')
        print(f'Verified {replay["checked_cases"]} cases with recorded model decisions')
    if args.verify_report is not None:
        if json.loads(text) != json.loads(args.verify_report.read_text()):
            parser.error('feedback panel replay differs from saved report')
        print(f'Verified {len(report["development"])} development and {len(report["held_out"])} held-out cases')
    elif args.verify_agent is None:
        print(text)


if __name__ == '__main__':
    main()
