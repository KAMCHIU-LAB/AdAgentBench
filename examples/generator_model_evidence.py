"""Check that saved model decisions match the requests and actions used for settlement."""

import argparse
import json
from hashlib import sha256
from pathlib import Path


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def verify_decision(entry, model, instructions, payload, action):
    request = {'study': model, 'instructions': instructions, 'request': encode(payload)}
    if entry['observation_sha256'] != sha256(encode(request).encode()).hexdigest():
        raise ValueError('decision request hash mismatch')
    if entry['action'] != action:
        raise ValueError('saved model action differs from the evaluated action')
    if type(entry['latency_ns']) is not int or entry['latency_ns'] <= 0:
        raise ValueError('invalid decision latency')
    usage = entry['token_usage']
    if usage is not None and (type(usage['totalTokens']) is not int or usage['totalTokens'] <= 0):
        raise ValueError('invalid model token usage')


def verify_supervision(report, evidence):
    model = report['arm_identity']['C']
    if not model or model != evidence['model_identity']:
        raise ValueError('supervisor model identity mismatch')
    rows = [(name, row) for name in ('healthy', 'landing_outage')
            for row in report['scenarios'][name]['C']['trace']]
    for (name, row), entry in zip(rows, evidence['decisions'], strict=True):
        if (entry['scenario'] != name or entry['step'] != row['observation']['step']
                or entry['latency_ns'] != row['model_call_latency_ns'] or not row['valid_action']):
            raise ValueError('supervisor trace does not match logged model decision')
        verify_decision(entry, model, evidence['instructions'], row['observation'], row['effective_action'])
    return len(rows)


def verify_feedback(panel, report, evidence):
    from examples.generator_feedback_panel import compare_agent

    model = report['model_identity']
    if not model or model != evidence['model_identity']:
        raise ValueError('configuration model identity mismatch')
    routed = [row for row in panel['held_out']
              if row['B_context_rule']['feedback_fraction'] != panel['fixed_control']]
    for row, entry in zip(routed, report['decisions'], strict=True):
        if entry['case'] != [row['seed'], row['scenario'], row['advertiser']]:
            raise ValueError('configuration decision case mismatch')
        request = {'observation': row['observation'],
                   'context_rule_action': row['B_context_rule']['feedback_fraction']}
        verify_decision(entry, model, evidence['instructions'], request, str(entry['feedback_fraction']))
    if compare_agent(panel, model, report['decisions']) != report:
        raise ValueError('configuration aggregate differs from paired panel')
    return len(routed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report_dir', nargs='?', type=Path, default=Path('reports'))
    parser.add_argument('--study', choices=('supervision', 'feedback'), required=True)
    args = parser.parse_args()

    def load(name):
        return json.loads((args.report_dir / f'{name}.json').read_text())

    try:
        if args.study == 'supervision':
            calls = verify_supervision(load('generator-live-agent'), load('generator-live-agent-evidence'))
        else:
            calls = verify_feedback(load('generator-feedback-panel'), load('generator-feedback-agent'),
                                    load('generator-feedback-agent-evidence'))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f'Verified request and action evidence for {calls} model calls')


if __name__ == '__main__':
    main()
