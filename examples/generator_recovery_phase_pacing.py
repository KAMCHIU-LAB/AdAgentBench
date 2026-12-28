"""Separate first healthy trial and later recovery pacing on a shared prefix."""

import argparse
from functools import partial
import json
from math import fsum
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import CANDIDATES, CONTROLS, PRIOR as STAGE_52, early_override
from examples.generator_early_pacing import DEVELOPMENT, SOURCE
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_pacing import MARGIN, Case, cases, delivery_floor, dumps, fits_gate, make_market, run_arm
from examples.generator_recovery_reserve import THRESHOLD
from examples.generator_recovery_routing import PROBE
from examples.generator_recovery_settlement import CAP
from examples.generator_supervision import MINIMUM_DELIVERY_PERCENT, POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-53-generator.json')
REFERENCE = 'combined_early_reserve'
OPTIONS = {
    REFERENCE: (PROBE, 'adaptive'),
    'higher_trial': (CAP, 'adaptive'),
    'higher_suffix': (PROBE, 'fixed'),
    'higher_both': (CAP, 'fixed'),
}


def segment(ticks):
    ledger = [tick['settlement'] for tick in ticks]
    spend = fsum(row['spend'] for row in ledger)
    conversions = sum(row['conversions'] for row in ledger)
    return {'impressions': sum(row['wins'] for row in ledger), 'mature_conversions': conversions,
            'ad_spend': spend, 'net_contribution': MARGIN * conversions - spend}


def replay(case, control, previous, nominal, bank, settle):
    market = make_market(case, nominal)
    floor = delivery_floor(control['arms']['A'], control['arms']['B'])
    if floor != control['minimum_impressions'] or floor != previous['minimum_impressions']:
        raise ValueError('archived delivery floor differs from A/B')
    arms = {}
    for name, (trial, suffix) in OPTIONS.items():
        pacing = partial(adaptive_pacing, threshold=THRESHOLD) if suffix == 'adaptive' else None
        arms[name] = run_arm(
            case, market, bank.make('generator_feedback', POLICY_SEED), settle,
            reserve_rule=partial(early_override, multiplier=CANDIDATES[REFERENCE]),
            probe_multiplier=trial, multiplier=CAP, pacing_rule=pacing,
        )
    reference = arms[REFERENCE]
    if reference != previous['arms'][REFERENCE]:
        raise ValueError('stage 53 early reserve differs from replay')
    trial_step = next((step for step, tick in enumerate(reference['trace']) if tick['health_action'] == 'probe'), None)
    phases = {}
    for name, arm in arms.items():
        ticks = arm['trace']
        if trial_step is None:
            if arm != reference:
                raise ValueError('recovery pacing changed a case without a trial')
            continue
        if (ticks[:trial_step] != reference['trace'][:trial_step]
                or ticks[trial_step]['observation'] != reference['trace'][trial_step]['observation']
                or ticks[trial_step]['health_action'] != 'probe'
                or arm['event']['step'] != trial_step + 1):
            raise ValueError('recovery pacing changed the shared pretrial state or health timing')
        phases[name] = {
            'trial': segment(ticks[trial_step:trial_step + 1]),
            'suffix': segment(ticks[trial_step + 1:]),
        }
    if trial_step is not None:
        for first, second in ((REFERENCE, 'higher_suffix'), ('higher_trial', 'higher_both')):
            if (arms[first]['trace'][trial_step] != arms[second]['trace'][trial_step]
                    or arms[first]['event'] != arms[second]['event']):
                raise ValueError('suffix changed its trial or first post-trial observation')
    eligible = [name for name, arm in arms.items() if fits_gate(arm, floor)]
    best = max(eligible, key=lambda name: arms[name]['net_contribution'], default=None)
    return {'case': previous['case'], 'minimum_impressions': floor, 'arms': arms,
            'trial_step': trial_step, 'phases': phases, 'best_feasible_menu_arm': best}


def summarize(rows, stage52, stage53):
    paired = [{**row, 'arms': {**earlier['arms'], **previous['arms'], **row['arms']}}
              for row, earlier, previous in zip(rows, stage52, stage53, strict=True)]
    controls = (*CONTROLS, *CANDIDATES)
    names = (*controls, *(name for name in OPTIONS if name not in controls))
    scores = totals(paired, names)
    strongest = max(controls, key=lambda name: scores[name]['net_contribution'])
    delta = {name: scores[name]['net_contribution'] - scores[strongest]['net_contribution'] for name in OPTIONS}
    covered = [row for row in rows if row['best_feasible_menu_arm'] is not None]
    gain = None
    if len(covered) == len(rows):
        gain = fsum(row['arms'][row['best_feasible_menu_arm']]['net_contribution'] for row in rows)
        gain -= scores[strongest]['net_contribution']
    events = sum(row['trial_step'] is not None for row in rows)
    return {
        'cases': len(rows), 'arms': scores, 'strongest_frozen_control': strongest,
        'net_delta_vs_strongest_control': delta,
        'joint_gate_pass': {name: scores[name]['delivery_passes'] == len(rows) and delta[name] > 0 for name in OPTIONS},
        'menu_hindsight': {
            'delivery_cases': len(covered), 'trial_events': events, 'pooled_delta_at_floor': gain,
            'optimistic_break_even_per_event': gain / events if gain is not None and gain > 0 and events else None,
        },
        'by_scenario': {
            scenario: totals([row for row in paired if row['case']['scenario'] == scenario], names)
            for scenario in ('healthy', 'report_delay', 'landing_outage')
        },
    }


def generate(stage52, stage53, bank, identity):
    from scenario_market import generate_market, run_episode

    for iteration, archived in ((52, stage52), (53, stage53)):
        if (archived['iteration'] != iteration or archived['identity'] != identity
                or archived['policy_seed'] != POLICY_SEED or tuple(archived['development_seeds']) != DEVELOPMENT
                or archived['minimum_delivery_percent'] != MINIMUM_DELIVERY_PERCENT):
            raise ValueError(f'stage {iteration} uses a different experiment contract')
    markets = {seed: generate_market(seed, 'nominal') for seed in DEVELOPMENT}
    rows = []
    for case, control, previous in zip(cases(DEVELOPMENT), stage52['development'], stage53['development'], strict=True):
        archived = previous['case']
        window = archived['window']
        if control['case'] != archived or case != Case(**{**archived, 'window': tuple(window) if window else None}):
            raise ValueError('archived case differs from the frozen development panel')
        rows.append(replay(case, control, previous, markets[case.seed], bank, run_episode))
    return {
        'iteration': 54, 'outcome': 'experiment', 'sources': [SOURCE],
        'summary': 'Isolated trial and recovery suffix pacing on the stage 53 early reserve prefix.',
        'contract': 'generator-recovery-phase-pacing-v1', 'source': 'synthetic', 'prior_iteration': str(PRIOR),
        'frozen_control_reports': [str(STAGE_52), str(PRIOR)], 'identity': identity, 'policy_seed': POLICY_SEED,
        'minimum_delivery_percent': MINIMUM_DELIVERY_PERCENT,
        'synthetic_per_conversion': stage53['synthetic_per_conversion'],
        'gate': 'Meet 98% of both A and B impressions without hard overspend in every case and exceed the '
                'highest pooled mature net contribution among the nine frozen stage 52 and 53 arms.',
        'scope': 'Twenty previously observed public development cases. No fitted router or independent validation.',
        'development_seeds': DEVELOPMENT, 'early_multiplier': CANDIDATES[REFERENCE], 'options': OPTIONS,
        'phase_contract': 'All options share the same settled prefix to the first visible healthy trial. '
                          'Adaptive or fixed pacing takes effect on the next tick. Each replay uses its own feedback. '
                          'Phase settlement and final conversion values are evaluator-only.',
        'hindsight_contract': 'Select from the four full-run outcomes by final net after enforcing delivery and budget. '
                              'The pooled delta is defined only with full case coverage. Its positive value divided by '
                              'all trial events is a synthetic upper break-even for this menu, with one choice per event. '
                              'The menu is not a bound over other legal pacing sequences.',
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the recovery phase pacing contract'},
        'development': rows, 'development_summary': summarize(rows, stage52['development'], stage53['development']),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-report', type=Path)
    args = parser.parse_args()
    try:
        bank, identity = load_upstream(generator_root())
        payload = dumps(generate(json.loads(STAGE_52.read_text()), json.loads(PRIOR.read_text()), bank, identity))
        if args.verify_report:
            if args.verify_report.read_text() != payload:
                raise ValueError('recovery phase pacing report differs from replay')
            print('Verified recovery phase pacing report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
