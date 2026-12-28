"""Audit the two stage 54 misses from the first visible healthy tick."""

import argparse
import json
from math import fsum
from pathlib import Path

from examples.generator_recovery_economics import purchase_bound
from examples.generator_recovery_pacing import Case, delivery_floor, dumps, fits_gate, make_market
from examples.generator_recovery_phase_pacing import (
    PRIOR as STAGE_53, REFERENCE, STAGE_52, generate as replay_panel, segment,
)
from examples.generator_recovery_settlement import CAP
from examples.generator_supervision import generator_root, load_upstream

PRIOR = Path('reports/iteration-54-generator.json')
FIXED = 'higher_both'
SOURCE = 'https://arxiv.org/abs/2605.27811v1'
BOUNDARIES = ('after_trial', 'from_trial')


def bound(market, fixed, floor, trial, start, proposal_cap):
    """Allow hindsight purchase selection under fixed prices and a quote envelope."""
    if market.opponent is not None:
        raise ValueError('trial headroom requires fixed clearing prices')
    trace = fixed['trace']
    prefix = segment(trace[:start])
    remaining = fixed['budget'] - prefix['ad_spend']
    required = max(0, floor - prefix['impressions'])
    actual_prices = ([], [])
    cap_prices = ([], [])
    rows = []
    for step in range(start, len(trace)):
        tick, batch = trace[step], market.batches[step]
        ledger = tick['settlement']
        if step == trial:
            if tick['health_action'] != 'probe' or tick['effective_ratio'] != tick['observation']['proposed_ratio'] * CAP:
                raise ValueError('expected maximum trial quote on the shared observation')
        elif tick['health_action'] != 'resume' or tick['pacing_multiplier'] != CAP:
            raise ValueError('expected 3x recovery pacing after the trial')
        actual_scale = tick['effective_ratio'] * ledger['cpa']
        # At the trial, feedback is fixed by the common prefix. Later proposals
        # may change with purchases. Widen the weight cap for exp/log roundoff.
        cap_scale = actual_scale if step == trial else (proposal_cap * (1 + 1e-12) * CAP) * ledger['cpa']
        if cap_scale < actual_scale:
            raise ValueError('replayed quote exceeds the envelope')
        actual_count = cap_count = 0
        for value, price, conversion in zip(batch.pvalues, batch.clearing_prices, batch.conversions, strict=True):
            price, value = float(price), float(value)
            if 0 < actual_scale * value >= price:
                actual_prices[int(conversion)].append(price)
                actual_count += 1
            if 0 < cap_scale * value >= price:
                cap_prices[int(conversion)].append(price)
                cap_count += 1
        if actual_count != ledger['wins'] + ledger['budget_blocked_wins']:
            raise ValueError('realized quote eligibility differs from settlement')
        rows.append({'step': step, 'actual_quote_eligible': actual_count, 'envelope_eligible': cap_count})

    results = {}
    for name, (nonconverting, converting) in (('actual_quotes', actual_prices), ('quote_envelope', cap_prices)):
        result = purchase_bound(converting, nonconverting, required, remaining)
        best = result['best_feasible']
        results[name] = {
            **result,
            'whole_case_maximum_impressions': prefix['impressions'] + result['maximum_impressions'],
            'whole_case_net_ceiling_at_floor': prefix['net_contribution'] + best['net_contribution'] if best else None,
        }
    return {'prefix_ticks': start, 'prefix': prefix, 'remaining_budget': remaining,
            'required_impressions': required, 'tick_eligibility': rows, **results}


def generate(stage52, stage53, prior, bank, identity):
    from scenario_market import generate_market

    replayed = replay_panel(stage52, stage53, bank, identity)
    if dumps(replayed) != dumps(prior):
        raise ValueError('stage 54 panel differs from replay')
    strongest = prior['development_summary']['strongest_frozen_control']
    if strongest != REFERENCE:
        raise ValueError('expected the shared-prefix arm as strongest control')
    proposal_cap = float(bank._load_generator().cap.item())
    misses = []
    for row, controls in zip(prior['development'], stage52['development'], strict=True):
        if row['best_feasible_menu_arm'] is not None:
            if not fits_gate(row['arms'][strongest], row['minimum_impressions']):
                raise ValueError('the unchanged control must meet delivery in all other cases')
            continue
        case = row['case']
        trial = row['trial_step']
        if trial is None:
            raise ValueError('expected a visible healthy trial in the missed case')
        market_case = Case(**{**case, 'window': tuple(case['window'])})
        market = make_market(market_case, generate_market(case['seed'], 'nominal'))
        arms = {name: controls['arms'][name] for name in ('A', 'B')} | row['arms']
        floor = delivery_floor(arms['A'], arms['B'])
        if floor != row['minimum_impressions']:
            raise ValueError('archived floor differs from A/B')
        audits = {name: bound(market, arms[FIXED], floor, trial, start, proposal_cap)
                  for name, start in zip(BOUNDARIES, (trial + 1, trial), strict=True)}
        deltas = {}
        for name, audit in audits.items():
            ceiling = audit['quote_envelope']['whole_case_net_ceiling_at_floor']
            deltas[name] = ceiling - arms[strongest]['net_contribution'] if ceiling is not None else None
        misses.append({
            'case': case, 'trial_step': trial, 'minimum_impressions': floor,
            'actual': {name: {key: value for key, value in arm.items()
                              if key not in ('trace', 'event', 'shared_B_prefix_ticks')}
                       for name, arm in arms.items()},
            'bounds': audits, 'net_headroom_vs_strongest_control': deltas,
        })
    if len(misses) != 2:
        raise ValueError('expected the two stage 54 menu misses')
    summaries = {}
    for name in BOUNDARIES:
        gains = [row['net_headroom_vs_strongest_control'][name] for row in misses]
        paired_delta = fsum(gains) if None not in gains else None
        break_even = paired_delta / len(misses) if paired_delta is not None and paired_delta > 0 else None
        summaries[name] = {
            'cases_reachable_in_envelope': sum(gain is not None for gain in gains),
            'conditional_panel_net_delta_ceiling': paired_delta,
            'optimistic_break_even_per_event': break_even,
        }
    return {
        'iteration': 55, 'outcome': 'experiment', 'contract': 'generator-recovery-trial-headroom-v1',
        'summary': 'Bounded delivery and mature net on both stage 54 misses starting at the first visible healthy trial.',
        'sources': [SOURCE], 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'actual_trace_reports': [str(STAGE_52), str(PRIOR)], 'identity': identity, 'policy_seed': prior['policy_seed'],
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'], 'frozen_proposal_cap': proposal_cap,
        'scope': 'Two previously observed misses from the twenty-case public development panel.',
        'bound_contract': 'Preserve higher_both settlement before the selected boundary. Use its exact 3x quote on the '
                          'shared trial observation and allow suffix quotes up to 3x the frozen proposal cap. The '
                          'actual-quotes alternative holds its realized proposal path fixed. Both relax purchase '
                          'order and allow arbitrary subsets under the remaining budget. Final prices and mature '
                          'conversions are evaluator-only. Maximum delivery and maximum net at the floor can use '
                          'different subsets.',
        'conditional_panel_contract': 'Hold the strongest frozen control on the other eighteen cases and apply the '
                                      'envelope only to the two known misses. The break-even divides positive '
                                      'pooled headroom by two hypothetical calls, one per known miss. Identifying '
                                      'these misses ahead of settlement has not been validated.',
        'strongest_frozen_control': strongest, 'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the trial headroom contract'},
        'misses': misses, 'diagnostic_summary': summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        archives = (json.loads(path.read_text()) for path in (STAGE_52, STAGE_53, PRIOR))
        payload = dumps(generate(*archives, bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('trial headroom report differs from replay')
            print('Verified recovery trial headroom report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
