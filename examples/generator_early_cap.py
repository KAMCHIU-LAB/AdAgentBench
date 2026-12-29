"""Replay a higher early bid multiplier and bound full-case delivery on the known miss."""

import argparse
from functools import partial
import json
from pathlib import Path

from examples.generator_combined_early_pacing import early_override
from examples.generator_pretrial_pacing import (
    CANDIDATE as REFERENCE, CAP, CONTROL, EARLY_TICKS, PRIOR as STAGE_61,
    SCENARIOS, SOURCE, STAGE_59, STAGE_60, generate as replay,
)
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_economics import purchase_bound
from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_short_boost_headroom import compare
from examples.generator_recovery_tick_boost import metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-62-generator.json')
CANDIDATE = 'early_1_5x'
EARLY_CAP = 1.5
ARMS = ('A', 'B', CONTROL, REFERENCE, CANDIDATE)
BOUNDS = ('realized_quotes', 'feedback_envelope')


def audit(market, arm, floor, proposal_cap):
    """Relax purchase order and allow final labels to select purchases under fixed prices."""
    if market.opponent is not None or any(budget != arm['budget'] for budget in market.budgets):
        raise ValueError('full-case bound requires constant budget and fixed prices')
    prices = {name: ([], []) for name in BOUNDS}
    eligibility = []
    for step, (batch, tick) in enumerate(zip(market.batches, arm['trace'], strict=True)):
        ledger = tick['settlement']
        action = tick['health_action']
        actual_ratio = tick['effective_ratio']
        if step == 0:
            cap_ratio = actual_ratio
        else:
            if action == 'pause':
                multiplier = 0.0
            elif action == 'probe' or step >= arm['event']['step']:
                multiplier = CAP
            else:
                multiplier = EARLY_CAP if step < EARLY_TICKS else 1.0
            cap_ratio = proposal_cap * (1 + 1e-12) * multiplier
        if cap_ratio < actual_ratio:
            raise ValueError('realized quote exceeds full-case envelope')
        scales = dict(zip(BOUNDS, (actual_ratio * ledger['cpa'], cap_ratio * ledger['cpa']), strict=True))
        counts = dict.fromkeys(BOUNDS, 0)
        for value, price, converted in zip(batch.pvalues, batch.clearing_prices, batch.conversions, strict=True):
            for name, scale in scales.items():
                if 0 < scale * float(value) >= float(price):
                    prices[name][int(converted)].append(float(price))
                    counts[name] += 1
        if counts['realized_quotes'] != ledger['wins'] + ledger['budget_blocked_wins']:
            raise ValueError('realized quote eligibility differs from settlement')
        eligibility.append({'step': step, **counts})
    bounds = {
        name: purchase_bound(converting, nonconverting, floor, arm['budget'])
        for name, (nonconverting, converting) in prices.items()
    }
    return {'tick_eligibility': eligibility, **bounds}


def generate(stage59, stage60, stage61, prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if dumps(replay(stage59, stage60, stage61, bank, identity)) != dumps(prior):
        raise ValueError('Stage 62 report differs from replay')
    proposal_cap = stage61['frozen_proposal_cap']
    markets = {seed: generate_market(seed, 'nominal') for seed in prior['development_seeds']}
    rows, other_nets = [], []
    audited_nets = {name: [] for name in ('candidate_settlement', *BOUNDS)}
    for previous, stage60_row in zip(prior['development'], stage60['development'], strict=True):
        case = Case(**previous['case'])
        market = make_market(case, markets[case.seed])
        old = previous['arms'][REFERENCE]
        arm = run_arm(
            case, market, bank.make('generator_feedback', POLICY_SEED), run_episode,
            reserve_rule=partial(early_override, multiplier=EARLY_CAP),
            probe_multiplier=CAP, multiplier=CAP,
        )
        if arm['trace'][0]['observation'] != old['trace'][0]['observation']:
            raise ValueError('initial observations differ')
        for step, (tick, base) in enumerate(zip(arm['trace'], old['trace'], strict=True)):
            if (tick['health_action'] != base['health_action']
                    or tick['recovery_event'] != base['recovery_event']
                    or tick['observation']['opportunities'] != base['observation']['opportunities']
                    or (step >= EARLY_TICKS and tick['pacing_multiplier'] != base['pacing_multiplier'])):
                raise ValueError('early cap changes the common opportunity or action schedule')
        if previous['case'] != stage60_row['case']:
            raise ValueError('Stage 60 and 62 case identifiers differ')
        floor = previous['minimum_impressions']
        row = {
            'case': previous['case'], 'minimum_impressions': floor,
            'arms': {name: metrics(previous['arms'][name]) for name in ARMS[:-1]} | {CANDIDATE: arm},
        }
        rows.append(row)
        prior_arm = previous['arms'][REFERENCE]
        if fits_gate(prior_arm, floor):
            options = stage60_row['arms'] | previous['arms'] | {CANDIDATE: arm}
            other_nets.append(max(option['net_contribution'] for option in options.values()
                                  if fits_gate(option, floor)))
            continue
        if case.scenario != 'landing_outage' or arm['event'] is None:
            raise ValueError('expected a Stage 62 shortfall with recovery')
        bounds = audit(market, arm, floor, proposal_cap)
        row['audit'] = bounds
        audited_nets['candidate_settlement'].append(arm['net_contribution'] if fits_gate(arm, floor) else None)
        for name in BOUNDS:
            best = bounds[name]['best_feasible']
            audited_nets[name].append(None if best is None else best['net_contribution'])

    scores = totals(rows, ARMS)
    control_net = scores[CONTROL]['net_contribution']
    candidate = scores[CANDIDATE]
    delta = candidate['net_contribution'] - control_net
    return {
        'iteration': 63, 'outcome': 'experiment', 'contract': 'generator-early-cap-v1',
        'summary': 'Replayed 1.5x early pacing and audited full-case delivery and net on the Stage 62 miss.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_60), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': prior['development_seeds'], 'frozen_proposal_cap': proposal_cap,
        'scope': 'Twenty reused public development cases, including one Stage 62 miss. No reserved evaluation.',
        'rule': {'mode': 'deterministic_rule', 'early_ticks': EARLY_TICKS, 'early_multiplier': EARLY_CAP,
                 'trial_and_recovery_multiplier': CAP},
        'trace_contract': 'The candidate has full observations, actions and settlements. Frozen controls are '
                          'joined by case from their original reports.',
        'bounds_contract': 'On the Stage 62 miss, allow arbitrary purchases under constant budget, fixed prices, '
                           'and the candidate health actions. Use either its realized quotes or the frozen proposal '
                           'cap times the maximum phase multiplier, keeping the actual 1.5x quote at tick 0. Only '
                           'the evaluator uses clearing prices and mature conversions for purchase selection. Allow '
                           'the highest-net feasible archived or current rule in hindsight in the other cases. '
                           'The candidate-settlement comparison keeps the actual candidate ledger in the miss. '
                           'This relaxes uniform per-tick bids and does not validate an executable router.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the early cap contract'},
        'development': rows,
        'development_summary': {
            'cases': len(rows), 'arms': scores, 'audited_cases': len(rows) - len(other_nets),
            'net_delta_vs_isolating_control': candidate['net_contribution'] - scores[REFERENCE]['net_contribution'],
            'net_delta_vs_strongest_control': delta,
            'joint_gate_pass': candidate['delivery_passes'] == len(rows) and candidate['hard_overruns'] == 0 and delta > 0,
            'by_scenario': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario], ARMS)
                            for scenario in SCENARIOS},
            'optimistic_panel': {name: compare(nets, other_nets, control_net)
                                 for name, nets in audited_nets.items()},
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_59, STAGE_60, STAGE_61, PRIOR))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('early cap report differs from replay')
            print('Verified early cap report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
