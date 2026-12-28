"""Evaluate a local JSON-process rule script on matched synthetic stress cases."""

import argparse
import json
import platform
import sys
from collections import Counter
from time import perf_counter_ns

from .environment import Action, Observation
from .policies import Policy, maturity
from .process_policy import PROTOCOL_VERSION, Decision, ProcessPolicy
from .stress import PROTOCOL_VERSION as CASE_VERSION
from .stress import SCENARIOS, Case, evaluate_case, make_case


OFFLINE_FIXTURE_TIMEOUT_SECONDS = 5.0


def evaluate_agent_case(
    case: Case, policy: Policy | ProcessPolicy, *, policy_name: str, policy_kind: str,
) -> dict:
    """Add decision diagnostics to the unmodified stress replay and score."""
    process = isinstance(policy, ProcessPolicy)
    exchanges = []

    def record(observation: Observation) -> str:
        started = perf_counter_ns()
        decision = policy.decide(observation) if isinstance(policy, ProcessPolicy) else Decision(policy(observation))
        exchanges.append({
            "status": decision.status,
            "latency_ns": perf_counter_ns() - started,
            "applied_action": decision.action,
        })
        return decision.action

    row = evaluate_case(case, record, policy_name=policy_name)
    for error in row["action_errors"]:
        exchanges[error["tick"]].update(status="invalid_state", applied_action=Action.WAIT)
    for step, exchange in zip(row["trace"]["steps"], exchanges, strict=True):
        step["decision"] = exchange
    failures = Counter(entry["status"] for entry in exchanges if entry["status"] != "ok")
    row.update(
        policy_identity={"name": policy_name, "kind": policy_kind},
        run_config={
            "case_version": CASE_VERSION,
            "python_version": platform.python_version(),
            "decisions": len(exchanges),
            "transport": "json-process" if process else "python",
            "process": policy.configuration() if process else None,
        },
        invalid_actions=row["invalid_actions"] + failures["invalid_action"],
        decision_failures=dict(failures),
        fallback_decisions=sum(failures.values()),
        decision_latency_ns=sum(entry["latency_ns"] for entry in exchanges),
    )
    return row


def offline_report() -> dict:
    # One public evaluation seed per scenario keeps this a small integration run.
    example = ProcessPolicy(
        (sys.executable, "-B", "-m", "examples.process_agent"),
        timeout_seconds=OFFLINE_FIXTURE_TIMEOUT_SECONDS,
    )
    cases = [make_case(scenario, 37) for scenario in SCENARIOS]
    results = [
        evaluate_agent_case(case, policy, policy_name=name, policy_kind=kind)
        for case in cases
        for policy, name, kind in (
            (maturity, "maturity", "rule_baseline"),
            (example, "minimal_process_agent", "rule_script"),
        )
    ]
    observation = make_case("healthy", 37).environment().observation
    invalid_reply = json.dumps({"protocol_version": PROTOCOL_VERSION, "action": "unknown"})
    invalid = ProcessPolicy((
        sys.executable, "-B", "-c", f"import sys; sys.stdin.read(); print({invalid_reply!r})",
    ), timeout_seconds=OFFLINE_FIXTURE_TIMEOUT_SECONDS)
    slow = ProcessPolicy((
        sys.executable, "-B", "-c", "import sys, time; sys.stdin.read(); time.sleep(5)",
    ), timeout_seconds=0.2)
    first = results[1]["trace"]["steps"][0]["decision"]
    checks = {
        "valid_action": first["status"] == "ok" and first["applied_action"] == Action.CONTINUE,
        "invalid_action": invalid.decide(observation) == Decision(Action.WAIT, "invalid_action"),
        "timeout": slow.decide(observation) == Decision(Action.WAIT, "timeout"),
    }
    return {"mode": "offline", "protocol_version": PROTOCOL_VERSION, "results": results, "checks": checks}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", required=True, help="run local rule scripts")
    parser.add_argument("--json", action="store_true", help="emit one JSON object (default)")
    parser.parse_args()
    report = offline_report()
    print(json.dumps(report, allow_nan=False, separators=(",", ":")))
    failed_checks = [name for name, passed in report["checks"].items() if not passed]
    failed_cases = [
        {key: row[key] for key in ("scenario", "seed", "policy", "decision_failures")}
        for row in report["results"] if row["decision_failures"]
    ]
    if failed_checks or failed_cases:
        print(json.dumps({"failed_checks": failed_checks, "failed_cases": failed_cases}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
