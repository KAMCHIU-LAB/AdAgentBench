"""Replay a frozen two-tick recovery boost on paired synthetic development cases."""

import argparse
from dataclasses import asdict
from functools import partial
import json
from pathlib import Path

from examples.generator_adaptive_recovery import adaptive_pacing
from examples.generator_combined_early_pacing import CANDIDATES, early_override
from examples.generator_recovery_capacity import totals
from examples.generator_recovery_event_menu import (
    CAP, CANDIDATE as ADAPTIVE, SWITCH_STEP, THRESHOLD, delayed_multiplier,
)
from examples.generator_recovery_pacing import Case, cases, delivery_floor, dumps, make_market, run_arm
from examples.generator_recovery_tick_boost import PRIOR as STAGE_58, metrics
from examples.generator_supervision import POLICY_SEED, generator_root, load_upstream

PRIOR = Path('reports/iteration-59-generator.json')
SOURCE = 'https://www.sciencedirect.com/science/article/pii/S0167811625000850'
DEVELOPMENT = (28001, 28019)
CONTROL = 'higher_trial'
CANDIDATE = 'short_low_flow_boost'
ARMS = ('A', 'B', CONTROL, ADAPTIVE, CANDIDATE)
BOOST_TICKS = 2
MAX_LOAD = 0.75


def short_boost(visible, event, reference):
    """Boost only in the first two post-trial ticks with low visible load."""
    if 0 <= visible.step - event['step'] < BOOST_TICKS and 0 < visible.opportunities <= MAX_LOAD * reference:
        return CAP
    return adaptive_pacing(visible, event, reference, threshold=THRESHOLD)


def paired(case, nominal, bank, settle):
    market = make_market(case, nominal)

    def run(**options):
        return run_arm(case, market, bank.make('generator_feedback', POLICY_SEED), settle, **options)

    adaptive = partial(adaptive_pacing, threshold=THRESHOLD)
    shared = {'reserve_rule': partial(delayed_multiplier, start=SWITCH_STEP),
              'probe_multiplier': CAP, 'multiplier': CAP}
    arms = {
        'A': run(original=True),
        'B': run(),
        CONTROL: run(
            reserve_rule=partial(early_override, multiplier=CANDIDATES['combined_early_reserve']),
            probe_multiplier=CAP, multiplier=CAP, pacing_rule=adaptive,
        ),
        ADAPTIVE: run(**shared, pacing_rule=adaptive),
        CANDIDATE: run(**shared, pacing_rule=short_boost),
    }
    base, candidate = (arms[name] for name in (ADAPTIVE, CANDIDATE))
    step = base['event']['step'] if base['event'] else len(base['trace'])
    if (candidate['event'] != base['event']
            or candidate['trace'][:step] != base['trace'][:step]
            or [tick['health_action'] for tick in candidate['trace']] !=
            [tick['health_action'] for tick in base['trace']]):
        raise ValueError('short boost changed trial, common prefix or health actions')
    return {
        'case': asdict(case), 'minimum_impressions': delivery_floor(arms['A'], arms['B']),
        'boost_steps': [tick['observation']['step'] for tick in candidate['trace'][step:]
                        if tick['pacing_multiplier'] == CAP],
        'arms': arms,
    }


def summarize(rows):
    scores = totals(rows, ARMS)
    candidate = scores[CANDIDATE]
    delta = candidate['net_contribution'] - scores[CONTROL]['net_contribution']
    passed = candidate['delivery_passes'] == len(rows) and candidate['hard_overruns'] == 0 and delta > 0
    return {
        'cases': len(rows), 'arms': scores, 'boost_events': sum(bool(row['boost_steps']) for row in rows),
        'boost_ticks': sum(len(row['boost_steps']) for row in rows),
        'net_delta_vs_strongest_control': delta,
        'net_delta_vs_same_prefix_adaptive': candidate['net_contribution'] - scores[ADAPTIVE]['net_contribution'],
        'joint_gate_pass': passed,
    }


def generate(prior, bank, identity):
    from scenario_market import generate_market, run_episode

    if (prior['identity'] != identity or prior['development_summary']['strongest_frozen_control'] != CONTROL):
        raise ValueError('frozen identity or strongest control differs from Stage 59')
    seeds = (*prior['development_seeds'], *DEVELOPMENT)
    markets = {seed: generate_market(seed, 'nominal') for seed in seeds}

    def evaluate(case):
        return paired(case, markets[case.seed], bank, run_episode)

    anchors = []
    for miss in prior['misses']:
        row = evaluate(Case(**miss['case']))
        archived = {name: {key: value for key, value in miss['arms'][name].items()
                           if key != 'shared_B_prefix_ticks'} for name in ARMS[:-1]}
        if (row['minimum_impressions'] != miss['minimum_impressions']
                or any(metrics(row['arms'][name]) != values for name, values in archived.items())):
            raise ValueError('known delivery miss differs from Stage 59')
        anchors.append(row)
    development = [evaluate(case) for case in cases(DEVELOPMENT)]
    summary = summarize(development)
    return {
        'iteration': 60, 'outcome': 'experiment', 'contract': 'generator-recovery-short-boost-v1',
        'summary': 'Tested a frozen two-tick low-flow recovery boost on new paired development cases.',
        'source': 'synthetic', 'sources': [SOURCE], 'identity': identity, 'policy_seed': POLICY_SEED,
        'control_reports': [str(STAGE_58), str(PRIOR)], 'strongest_frozen_control': CONTROL,
        'minimum_delivery_percent': prior['minimum_delivery_percent'],
        'gate': 'Meet 98% of both A and B impressions with zero hard overspend in every new development '
                'case and strictly exceed the pooled mature net of the historically strongest frozen rule.',
        'synthetic_per_conversion': prior['synthetic_per_conversion'],
        'development_seeds': DEVELOPMENT,
        'scope': 'Two known Stage 59 misses for diagnosis and a separate public development panel. '
                 'No independent reserved evaluation.',
        'rule': {'mode': 'deterministic_rule', 'boost_ticks': BOOST_TICKS, 'max_load': MAX_LOAD,
                 'boost_multiplier': CAP, 'switch_step': SWITCH_STEP, 'adaptive_threshold': THRESHOLD,
                 'reference': 'Mean visible opportunities in resume ticks before the post-trial event'},
        'model_calls': 0, 'model_latency_ns': None, 'model_cost': None,
        'missing_arms': {'C': 'no model run under the short recovery boost contract'},
        'anchors': anchors, 'development': development, 'development_summary': summary,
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
                raise ValueError('short recovery boost report differs from replay')
            print('Verified short recovery boost report')
        else:
            print(payload, end='')
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
