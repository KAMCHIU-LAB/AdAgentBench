"""Audit the Stage 50 fixed-3x delivery miss with actual feedback replays."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from examples.generator_recovery_economics import audit, purchase_bound
from examples.generator_recovery_pacing import MARGIN, Case, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_quality import ARMS, CAP, FIXED, SOURCE, trace
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-50-generator.json')
ANCHOR = Case(27847, 'landing_outage', (16, 32), 2)
LOWER_MULTIPLIERS = (1.0, 2.0)


def weight_cap_bound(market, fixed, settled, proposal_cap):
    """Relax the generator's choice and auction order while preserving the weight cap."""
    # The generator computes exp(log(cap)) in floating point. Widen the cap
    # slightly so roundoff at the eligibility boundary cannot shrink the bound.
    safe_cap = proposal_cap * (1 + 1e-12)
    prices = ([], [])
    step = settled['prefix_ticks']
    for batch, tick in zip(market.batches[step:], fixed['trace'][step:], strict=True):
        scale = (safe_cap * CAP) * tick['settlement']['cpa']
        for value, price, conversion in zip(batch.pvalues, batch.clearing_prices, batch.conversions, strict=True):
            if 0 < scale * float(value) >= float(price):
                prices[int(conversion)].append(float(price))
    return purchase_bound(prices[1], prices[0], settled['required_suffix_impressions'],
                          settled['remaining_budget'])


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['iteration'] != 50 or prior['identity'] != identity or prior['policy_seed'] != POLICY_SEED
            or prior['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT):
        raise ValueError('stage 50 report uses a different generator or delivery contract')
    anchor = {**asdict(ANCHOR), 'window': list(ANCHOR.window)}
    row = next((row for row in prior['test'] if row['case'] == anchor), None)
    if row is None:
        raise ValueError('stage 50 report lacks the diagnostic case')
    market = make_market(ANCHOR, generate_market(ANCHOR.seed, 'nominal'))
    arms = row['arms']
    floor = delivery_floor(arms['A'], arms['B'])
    if floor != row['minimum_impressions']:
        raise ValueError('stage 50 delivery floor differs from A/B')

    def replay(**options):
        return run_arm(ANCHOR, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
                       probe_multiplier=CAP, multiplier=CAP, **options)

    fixed = replay()
    archived = {key: value for key, value in arms[FIXED].items() if key != 'shared_B_prefix_ticks'}
    if fixed != {**archived, 'trace': trace(row, FIXED)}:
        raise ValueError('stage 50 anchor differs from fixed 3x replay')
    settled = audit(market, fixed, floor)
    proposal_cap = float(bank._load_generator().cap.item())
    cap_bound = weight_cap_bound(market, fixed, settled, proposal_cap)
    first = settled['prefix_ticks']
    strongest = max(ARMS, key=lambda name: prior['test_summary']['arms'][name]['net_contribution'])
    reference = arms[strongest]['net_contribution']
    best_suffix = cap_bound['best_feasible']
    net_ceiling = (MARGIN * settled['prefix_mature_conversions'] - settled['prefix_spend']
                   + best_suffix['net_contribution']) if best_suffix else None
    headroom = net_ceiling - reference if net_ceiling is not None else None
    trials = []
    for step in range(first, len(fixed['trace'])):
        for multiplier in LOWER_MULTIPLIERS:
            def pace(visible, _event, _reference_load):
                return multiplier if visible.step == step else CAP

            arm = replay(pacing_rule=pace)
            if (arm['event'] != fixed['event'] or arm['trace'][:step] != fixed['trace'][:step]
                    or arm['trace'][step]['observation'] != fixed['trace'][step]['observation']):
                raise ValueError('single-tick replay diverged before the changed bid')
            trials.append({
                'changed_tick': step, 'multiplier': multiplier,
                'delivery_pass': fits_gate(arm, floor),
                'net_delta_vs_strongest_control': arm['net_contribution'] - reference,
                'arm': {**arm, 'trace': arm['trace'][step:]},
            })
    best_volume = max(trials, key=lambda trial: (trial['arm']['impressions'], trial['arm']['net_contribution']))
    eligible = [trial for trial in trials if trial['delivery_pass']]
    best_eligible = max(eligible, key=lambda trial: trial['net_delta_vs_strongest_control'], default=None)

    def identify(trial):
        return {key: trial[key] for key in ('changed_tick', 'multiplier')} if trial else None

    return {
        'iteration': 51, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Audited the fixed 3x delivery miss with the frozen generator cap and single-tick feedback replays.',
        'contract': 'generator-recovery-reach-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'identity': identity, 'policy_seed': POLICY_SEED, 'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'gate': prior['gate'],
        'scope': 'One previously observed miss. No fitting or new validation panel. The single-tick menu is chosen '
                 'after settlement and does not cover all legal pacing sequences.',
        'trace_contract': 'For each trial prepend the fixed arm trace before changed_tick. '
                          'The six Stage 50 arm traces for this case remain in the prior report.',
        'bound_contract': 'Keep the settled trial prefix. Relax suffix purchases at the actual fixed-3x proposals, '
                          'then at the frozen weight cap times 3 for every tick, then without quote limits. '
                          'The middle bound allows any proposal up to the frozen generator cap irrespective of '
                          'feedback. All relaxations use evaluator-only final prices and mature conversions.',
        'case': row['case'], 'minimum_impressions': floor, 'strongest_frozen_control': strongest,
        'control_scores': {name: {key: value for key, value in arm.items() if key != 'trace'}
                           for name, arm in arms.items()},
        'fixed': fixed, 'audit': settled, 'frozen_proposal_cap': proposal_cap, 'weight_cap_quotes': cap_bound,
        'trials': trials,
        'diagnostic_summary': {
            'trials': len(trials), 'delivery_passes': len(eligible),
            'hard_overruns': sum(trial['arm']['hard_overrun'] != 0 for trial in trials),
            'case_joint_passes': sum(trial['net_delta_vs_strongest_control'] > 0 for trial in eligible),
            'best_volume': identify(best_volume), 'best_eligible': identify(best_eligible),
            'maximum_replayed_impressions': best_volume['arm']['impressions'],
            'weight_cap_case_net_ceiling_at_floor': net_ceiling,
            'weight_cap_net_headroom_vs_strongest_control': headroom,
            'optimistic_break_even_for_this_event': headroom if headroom is not None and headroom > 0 else None,
        },
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery reach diagnostic contract'},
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
                raise ValueError('recovery reach report differs from replay')
            print('Verified recovery reach report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
