"""Audit delivery headroom after the frozen recovery trial."""

import argparse
from bisect import bisect_right
from functools import partial
from itertools import accumulate
import json
from math import fsum, isfinite
from pathlib import Path

from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import Case, dumps, fits_gate, make_market
from examples.generator_recovery_routing import MENU, SOURCE, combined_arm
from examples.generator_supervision import generator_root, load_upstream

PRIOR = Path('reports/iteration-44-generator.json')
MODES = ('combined', 'expanded', 'fixed_after_trial')


def delivery_bound(batches, cpas, trace, step, *, ratio_cap=None):
    """Allow arbitrary purchases at clearing prices after a settled prefix."""
    observation = trace[step]['observation']
    budget = observation['budget'] * observation['budget_left']
    wins = sum(tick['settlement']['wins'] for tick in trace[:step])
    prices = []
    for batch, cpa in zip(batches[step:], cpas[step:], strict=True):
        if ratio_cap is None:
            prices.extend(map(float, batch.clearing_prices))
        else:
            for value, price in zip(batch.pvalues, batch.clearing_prices, strict=True):
                bid = (ratio_cap * float(cpa)) * float(value)
                if bid > 0 and bid >= price:
                    prices.append(float(price))
    costs = list(accumulate(sorted(prices)))
    return {
        'step': step, 'prefix_impressions': wins, 'remaining_budget': budget,
        'reachable_opportunities': len(costs),
        'maximum_impressions': wins + bisect_right(costs, budget + 1e-9),
    }


def audit_case(row, market, bank, settle, proposal_cap):
    if market.opponent is not None:
        raise ValueError('delivery bounds require fixed clearing prices')
    arms = row['arms']
    base = arms['B']['trace']
    combined = arms['combined']
    trace = base[:combined.get('shared_B_prefix_ticks', 0)] + combined['trace']
    event = combined['event']
    stop = event['step'] if event else len(trace)
    fixed = combined_arm(Case(**row['case']), market, bank, settle, lambda *_: MENU[-1])
    if (fixed['event'] != event or fixed['trace'][:stop] != trace[:stop]
            or (event and fixed['trace'][stop]['observation'] != event)):
        raise ValueError('fixed rule changed the shared prefix or recovery observation')
    if any(tick['observation']['proposed_ratio'] > proposal_cap for tick in fixed['trace'] + trace):
        raise ValueError('observed proposal exceeds the frozen generator cap')

    bounds = None
    if event:
        if base[stop - 1]['health_action'] != 'probe' or trace[stop - 1]['health_action'] != 'probe':
            raise ValueError('expected both prefixes to trial at the same tick')
        bound = partial(delivery_bound, market.batches, market.cpas)
        bounds = {
            'B_before_trial': bound(base, stop - 1),
            'combined_before_trial': bound(trace, stop - 1),
            'combined_after_trial': bound(trace, stop),
            'combined_after_trial_2x': bound(trace, stop, ratio_cap=proposal_cap * MENU[-2]),
            'combined_after_trial_3x': bound(trace, stop, ratio_cap=proposal_cap * MENU[-1]),
        }
    return {
        'case': row['case'], 'minimum_impressions': row['minimum_impressions'],
        'bounds': bounds, 'routed_mode': row['routed_mode'],
        'arms': {**arms, 'fixed_after_trial': {**fixed, 'trace': fixed['trace'][stop:],
                                              'shared_combined_prefix_ticks': stop}},
    }


def summarize(rows, controls):
    all_names = (*controls, 'fixed_after_trial')
    scores = totals(rows, all_names)
    strongest = max(controls, key=lambda name: scores[name]['net_contribution'])
    candidate = scores['fixed_after_trial']
    delta = candidate['net_contribution'] - scores[strongest]['net_contribution']

    eligible_net = []
    events = 0
    triggered_eligible_cases = 0
    for row in rows:
        events += row['bounds'] is not None
        feasible = {name: row['arms'][name]['net_contribution'] for name in MODES
                    if fits_gate(row['arms'][name], row['minimum_impressions'])}
        triggered_eligible_cases += (
            bool(feasible) if row['routed_mode'] == 'expanded' else 'combined' in feasible
        )
        if feasible:
            eligible_net.append(max(feasible.values()))
    best_rule_net = max(score['net_contribution'] for score in scores.values())
    headroom = fsum(eligible_net) - best_rule_net if len(eligible_net) == len(rows) else None
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'candidate_net_delta': delta,
        'positive_gate': candidate['delivery_passes'] == len(rows) and delta > 0,
        'nonoutage': {scenario: totals([row for row in rows if row['case']['scenario'] == scenario],
                                       (*MODES, 'A', 'B'))
                      for scenario in ('healthy', 'report_delay')},
        'menu_bound': {
            'eligible_cases': len(eligible_net), 'recovery_events': events,
            'eligible_cases_at_stage_44_trigger': triggered_eligible_cases,
            'net_headroom_over_best_rule': headroom,
            'optimistic_break_even_per_recovery': (
                headroom / events if events and headroom is not None and headroom > 0 else None
            ),
        },
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if prior['iteration'] != 44 or prior['identity'] != identity:
        raise ValueError('stage 44 replay uses a different generator identity')
    # Frozen proposals are sampled in log space and clipped at this checkpoint buffer.
    proposal_cap = float(bank._load_generator().cap.item())
    # exp(log(cap)) can round above the buffer, so widen the cap conservatively.
    if not isfinite(proposal_cap) or proposal_cap <= 0:
        raise ValueError('expected a positive finite generator cap')
    proposal_cap *= 1 + 1e-12
    rows = []
    nominal = {}
    for row in prior['test']:
        case = Case(**row['case'])
        if case.seed not in nominal:
            nominal[case.seed] = generate_market(case.seed, 'nominal')
        market = make_market(case, nominal[case.seed])
        rows.append(audit_case(row, market, bank, run_episode, proposal_cap))
    controls = (*prior['controls'], 'routed')
    summary = summarize(rows, controls)
    return {
        'iteration': 45, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Audited recovery delivery bounds and replayed a 3x bid with the shared reserve and trial.',
        'prior_iteration': str(PRIOR), 'contract': 'generator-recovery-headroom-v1', 'source': 'synthetic',
        'scope': 'Diagnostic reuse of the complete Stage 44 reserved panel, with no fit or new holdout claim.',
        'identity': identity, 'policy_seed': prior['policy_seed'], 'test_seeds': prior['test_seeds'],
        'minimum_delivery_percent': prior['minimum_delivery_percent'], 'gate': prior['gate'],
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'controls': controls, 'candidate_multiplier': MENU[-1], 'generator_proposal_ceiling': proposal_cap,
        'bound_scope': 'Keep each prefix fixed, then buy the cheapest eligible remaining opportunities. '
                       'The capped bounds filter by the maximum bid implied by the checkpoint cap and CPA. '
                       'All bounds relax ordering and actual future proposal draws. Evaluator only.',
        'menu_scope': 'Select a qualifying shared-prefix rule in hindsight at every recovery and count '
                      'every event in the cost denominator. For the frozen Stage 44 trigger, keep combined '
                      'on all other cases.',
        'trace_contract': 'Other arms refer to the corresponding Stage 44 case. Prepend the indicated '
                          'number of reconstructed combined ticks to the fixed rule suffix.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the shared-prefix diagnostic contract'},
        'test_summary': summary,
        'test': [{**row, 'arms': {'fixed_after_trial': row['arms']['fixed_after_trial']}} for row in rows],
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
                raise ValueError('recovery headroom report differs from replay')
            print('Verified recovery headroom report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
