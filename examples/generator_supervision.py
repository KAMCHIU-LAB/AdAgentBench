"""Offline comparator using an authorized local generator checkout."""

import argparse
from dataclasses import asdict, dataclass
from hashlib import file_digest
from importlib import import_module
import json
import os
from math import fsum, isclose, isfinite
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

from adagentbench.process_policy import ProcessPolicy

CONTRACT = "generator-supervision-v1"
ACTIONS = {"pause": 0.0, "probe": 0.25, "resume": 1.0}
OUTAGE = (16, 32)
MARKET_SEED = 26_260
POLICY_SEED = 11
MINIMUM_DELIVERY_PERCENT = 98
# Scoring assumptions in synthetic auction units, per mature conversion.
REVENUE, REFUNDS, DIRECT_COST = 20, 1, 9
SUPERVISOR_STATUSES = {
    "python": {"ok", "invalid_action", "supervisor_error"},
    "json-process": {"ok", "invalid_action", "request_too_large", "response_too_large",
                     "timeout", "process_error", "malformed_response"},
}


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def generator_root():
    configured = os.environ.get("ADAGENTBENCH_GENERATOR_ROOT")
    if not configured or not configured.strip():
        raise ValueError("set ADAGENTBENCH_GENERATOR_ROOT to an authorized frozen generator checkout")
    root = Path(configured).resolve()
    if not root.is_dir():
        raise ValueError("ADAGENTBENCH_GENERATOR_ROOT must point to an existing directory")
    return root


def load_upstream(root):
    git = ["git", "-C", str(root)]
    try:
        prefix, revision = subprocess.check_output(
            [*git, "rev-parse", "--show-prefix", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).splitlines()
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise ValueError("ADAGENTBENCH_GENERATOR_ROOT must point to the root of a Git checkout") from error
    if prefix:
        raise ValueError("ADAGENTBENCH_GENERATOR_ROOT must point to the root of a Git checkout")
    if not revision.startswith("d6fed52"):
        raise ValueError("expected frozen generator checkout revision d6fed52")
    tracked = ("candidate_policies.py", "controller.py", "policy.py",
               "public_replay.py", "scenario_market.py")
    if subprocess.run([*git, "diff", "--quiet", "HEAD", "--", *tracked],
                      stderr=subprocess.DEVNULL).returncode:
        raise ValueError("cannot verify clean frozen generator sources")
    sys.path.insert(0, str(root))
    import torch
    from candidate_policies import ARTIFACT, PolicyBank

    torch.set_num_threads(1)
    spec = json.loads(ARTIFACT.read_text())["generator"]
    return PolicyBank(), {
        "revision": revision,
        "policy": "PolicyBank.make(generator_feedback, seed)",
        "feedback_fraction": 0.0,
        "candidate_artifact_sha256": sha256(ARTIFACT),
        "weights": spec,
    }


def public_report(root, bank, identity):
    import numpy as np
    from public_replay import public_episode
    from replay import ADS

    scores = []
    caches = {}
    opportunities = 0
    for period in range(7, 13):
        path = root / "data" / f"period{period}-selected-v2.npz"
        caches[str(period)] = sha256(path)
        if caches[str(period)] != path.with_suffix(".sha256").read_text().strip():
            raise ValueError(f"public cache hash mismatch for period {period}")
        with np.load(path, allow_pickle=False) as data:
            for seat in ADS:
                steps = [data[f"{seat}_{tick}"] for tick in range(48)]
                budget, cpa = map(float, data[f"meta_{seat}"])
                opportunities += sum(len(step) for step in steps)
                seed = 11 + 1000 * seat
                for name in ("generator_feedback", "pacing"):
                    summary, _ = public_episode(steps, seat, budget, cpa, bank.make(name, seed))
                    scores.append({"period": period, "seat": seat, "seed": seed, "policy": name,
                                   "target_cpa": cpa, **summary})
    totals = {name: fsum(r["score"] for r in scores if r["policy"] == name)
              for name in ("generator_feedback", "pacing")}
    expected = {"generator_feedback": 12225.481252824195, "pacing": 11672.334586557934}
    if opportunities != 17_999_184 or any(
        not isclose(totals[name], value, rel_tol=0, abs_tol=1e-8)
        for name, value in expected.items()
    ) or any(row["hard_overrun"] for row in scores):
        raise ValueError("public replay differs from the frozen reference")
    return {"source": "public_competition_log_replay", "identity": identity,
            "cache_sha256": caches, "opportunities": opportunities, "totals": totals,
            "metric": "expected pValue conversions with original CPA penalty", "results": scores}


@dataclass(frozen=True)
class SupervisorObservation:
    step: int
    time_left: float
    budget: float
    budget_left: float
    target_cpa: float
    mean_pvalue: float
    opportunities: int
    reported_conversions: int
    pending_expected: float
    proposed_ratio: float
    landing_health: str
    previous_health: str


class GeneratorProcessSupervisor(ProcessPolicy):
    """Ask a trusted local process for a single tick's supervision action."""

    protocol_version = "generator-supervisor-process-v1"
    fallback_action = "pause"

    def decide(self, observation: SupervisorObservation):
        return self._decide(observation, tuple(ACTIONS))

    def configuration(self):
        config = super().configuration()
        # Keep the local launch command out of shareable reports.
        del config["argv"]
        return {"transport": "json-process", **config}


def _recorded_transport(config, scenario, arm):
    transport = config.get("transport") if isinstance(config, dict) else None
    if not isinstance(transport, str) or transport not in SUPERVISOR_STATUSES:
        raise ValueError(f"invalid supervisor transport in {scenario}/{arm}")
    if transport == "python":
        if config.keys() != {"transport"}:
            raise ValueError(f"invalid supervisor_config in {scenario}/{arm}: unexpected fields")
        return transport

    timeout = config.get("timeout_seconds")
    request_limit = config.get("max_request_bytes")
    response_limit = config.get("max_response_bytes")
    checks = {
        "protocol_version": config.get("protocol_version") == GeneratorProcessSupervisor.protocol_version,
        "fallback_action": config.get("fallback_action") == GeneratorProcessSupervisor.fallback_action,
        "timeout_seconds": type(timeout) in (int, float) and 0 < timeout <= sys.float_info.max,
        "max_request_bytes": type(request_limit) is int and request_limit > 0,
        "max_response_bytes": type(response_limit) is int and response_limit > 0,
    }
    for field, valid in checks.items():
        if not valid:
            raise ValueError(f"invalid supervisor_config in {scenario}/{arm}: {field}")
    # Local reports from older versions can still contain argv. Replay never uses it.
    if config.keys() - {"transport", "argv"} != checks.keys():
        raise ValueError(f"invalid supervisor_config in {scenario}/{arm}: unexpected fields")
    return transport


def rule(observation):
    if observation.landing_health == "degraded":
        return "pause"
    if observation.previous_health == "degraded":
        return "probe"
    return "resume"


def health(outage, step):
    # Telemetry samples the preceding tick. It cannot show the current fault truth.
    return "degraded" if outage and OUTAGE[0] <= step - 1 < OUTAGE[1] else "healthy"


def episode(market, run_episode, base_policy, supervisor, *, arm, outage, replay=None):
    decisions = []
    process = isinstance(supervisor, GeneratorProcessSupervisor)
    supervised = arm in {"C", "rule_stub"}
    latency_field = "supervisor_call_latency_ns" if arm == "rule_stub" else "model_call_latency_ns"
    if replay is not None:
        scenario = "landing_outage" if outage else "healthy"
        transport = _recorded_transport(replay.get("supervisor_config"), scenario, arm)
        allowed_statuses = SUPERVISOR_STATUSES[transport]

    def decide(obs):
        step = obs["step"]
        visible = SupervisorObservation(
            step, obs["time_left"], obs["budget"], obs["budget_left"], obs["cpa"],
            obs["mean_pvalue"], len(obs["pvalues"]), obs["past_value"],
            obs["pending_expected"], float(base_policy(obs)),
            health(outage, step), health(outage, step - 1),
        )
        if replay is not None:
            recorded = replay["trace"][step]
            action, status = recorded["effective_action"], recorded["decision_status"]
            elapsed = recorded[latency_field]
            if not isinstance(status, str) or status not in allowed_statuses:
                raise ValueError(f"invalid decision_status for {transport} in "
                                 f"{scenario}/{arm} at tick {step}")
            if action not in ACTIONS or type(elapsed) is not int or elapsed < 0:
                raise ValueError(f"invalid recorded decision at tick {step}")
        else:
            started = perf_counter_ns() if supervised else None
            if process:
                reply = supervisor.decide(visible)
                action, status = reply.action, reply.status
            else:
                try:
                    action = supervisor(visible)
                except Exception:
                    if not supervised:
                        raise
                    action, status = "pause", "supervisor_error"
                else:
                    status = "ok" if isinstance(action, str) and action in ACTIONS else "invalid_action"
            elapsed = perf_counter_ns() - started if started is not None else None
        valid = status == "ok"
        applied = action if valid else "pause"
        ratio = visible.proposed_ratio * ACTIONS[applied]
        decisions.append({"observation": asdict(visible), "effective_action": applied,
                          "effective_ratio": ratio, "valid_action": valid,
                          latency_field: elapsed})
        if supervised:
            decisions[-1]["decision_status"] = status
        return ratio

    score = run_episode(market, decide, trace=True)
    for decision, settled in zip(decisions, score["trace"], strict=True):
        decision["settlement"] = settled
    fault_rows = [row for row in score["trace"] if outage and OUTAGE[0] <= row["step"] < OUTAGE[1]]
    recovery = [row for row in score["trace"] if outage and row["step"] >= OUTAGE[1]]
    first_win = next((row["step"] for row in recovery if row["wins"]), None)
    conversions = score["conversions"]
    result = {
        "arm": arm, "budget": score["budget"], "impressions": score["wins"],
        "opportunities": score["opportunities"], "mature_conversions": conversions,
        "ad_spend": score["spend"], "cpa": score["effective_cpa"],
        "original_cpa_score": score["score"], "hard_overrun": score["hard_overrun"],
        "synthetic_revenue": conversions * REVENUE, "synthetic_refunds": conversions * REFUNDS,
        "synthetic_direct_cost": conversions * DIRECT_COST,
        "net_contribution_before_model_cost": conversions * (REVENUE - REFUNDS - DIRECT_COST)
        - score["spend"],
        "outage_spend": fsum(row["spend"] for row in fault_rows),
        "post_recovery_mature_conversions": sum(row["conversions"] for row in recovery),
        "recovery_delay_ticks": None if first_win is None else first_win - OUTAGE[1],
        "healthy_pause_ticks": sum(
            row["effective_action"] == "pause"
            and not (outage and OUTAGE[0] <= tick < OUTAGE[1])
            for tick, row in enumerate(decisions)
        ),
        "invalid_actions": sum(not row["valid_action"] for row in decisions),
        "model_calls": len(decisions) if arm == "C" else 0,
        "model_call_latency_ns": (sum(row["model_call_latency_ns"] for row in decisions)
                                  if arm == "C" else None),
        "trace": decisions,
    }
    if replay is not None:
        result["supervisor_config"] = replay["supervisor_config"]
    elif supervised:
        result["supervisor_config"] = (
            supervisor.configuration() if process else {"transport": "python"}
        )
    if arm == "rule_stub":
        result["supervisor_calls"] = len(decisions)
        result[latency_field] = sum(row[latency_field] for row in decisions)
    return result


def compare_agent(scenarios, cost):
    delivery = all(
        100 * arms["C"]["impressions"] >= MINIMUM_DELIVERY_PERCENT * arms[control]["impressions"]
        for arms in scenarios.values() for control in ("A", "B")
    )
    totals = {arm: fsum(arms[arm]["net_contribution_before_model_cost"]
                        for arms in scenarios.values()) for arm in ("A", "B", "C")}
    headroom = totals["C"] - max(totals["A"], totals["B"])
    calls = sum(arms["C"]["model_calls"] for arms in scenarios.values())
    after_cost = None if cost is None else headroom - cost * calls
    complete = all(arms["C"]["invalid_actions"] == 0 for arms in scenarios.values())
    # A nonnegative call cost cannot rescue a failed gate.
    admitted = False
    if complete and delivery and headroom > 0:
        admitted = None if after_cost is None else after_cost > 0
    return {
        "all_supervisor_decisions_valid": complete,
        "delivery_floor_pass": delivery,
        "contribution_totals_before_model_cost": totals,
        "contribution_advantage_before_model_cost": headroom,
        "break_even_cost_per_supervisor_call": headroom / calls if headroom >= 0 else None,
        "cost_per_supervisor_call": cost,
        "contribution_advantage_after_model_cost": after_cost,
        "admitted": admitted,
    }


def synthetic_report(bank, identity, *, agent_factory=None, model_identity=None,
                     rule_stub_identity=None, cost=None, replay=None):
    from dataclasses import replace
    from scenario_market import generate_market, run_episode

    identities = sum(value is not None for value in (model_identity, rule_stub_identity))
    if identities != int(agent_factory is not None or replay is not None) or (
        cost is not None and (model_identity is None or not isfinite(cost) or cost < 0)
    ):
        raise ValueError("supply one supervisor identity with its factory, and cost only for a model")
    nominal = generate_market(MARKET_SEED, "nominal")
    # Freeze the identical forecast/price tape, changing only realized incident outcomes.
    blackout = replace(nominal, batches=tuple(
        replace(batch, conversions=batch.conversions * 0) if OUTAGE[0] <= step < OUTAGE[1]
        else batch for step, batch in enumerate(nominal.batches)
    ))
    scenarios = {}
    setup_errors = {}
    for name, market in (("healthy", nominal), ("landing_outage", blackout)):
        supervisors = {"A": lambda _: "resume", "B": rule}
        recorded = {}
        arm = "C" if model_identity is not None else "rule_stub"
        if agent_factory is not None:
            try:
                supervisors[arm] = agent_factory()
            except Exception:
                setup_errors[name] = "supervisor_init_error"
        elif replay is not None:
            if name in replay.get("supervisor_setup_errors", {}):
                setup_errors[name] = "supervisor_init_error"
            else:
                saved_arms = replay["scenarios"][name]
                saved_arm = "C_attempt" if arm == "C" and "C_attempt" in saved_arms else arm
                recorded[arm] = saved_arms[saved_arm]
                supervisors[arm] = None
        scenarios[name] = {
            arm: episode(market, run_episode, bank.make("generator_feedback", POLICY_SEED),
                         supervisor, arm=arm, outage=name == "landing_outage",
                         replay=recorded.get(arm))
            for arm, supervisor in supervisors.items()
        }

    comparison = None
    unavailable = []
    if model_identity is not None:
        for name, arms in scenarios.items():
            if name in setup_errors:
                continue
            attempted = arms["C"]
            if attempted["invalid_actions"] == len(attempted["trace"]):
                arms["C_attempt"] = arms.pop("C")
                unavailable.append(name)
    missing = {}
    if model_identity is None:
        missing["C"] = "no authorized offline model supervisor configured"
    elif setup_errors or unavailable:
        reasons = []
        if setup_errors:
            reasons.append("supervisor initialization failed in " + ", ".join(setup_errors))
        if unavailable:
            reasons.append("no valid supervisor decisions in " + ", ".join(unavailable))
        missing["C"] = "; ".join(reasons)
    if not missing:
        comparison = compare_agent(scenarios, cost)
    arm_identity = {"A": "unmodified generator_feedback", "B": "health_telemetry_rule",
                    "C": model_identity}
    if rule_stub_identity is not None:
        arm_identity["rule_stub"] = rule_stub_identity
    return {
        "source": "synthetic", "contract": CONTRACT, "identity": identity,
        "arm_identity": arm_identity,
        "missing_arms": missing,
        "market_seed": MARKET_SEED, "policy_seed": POLICY_SEED, "advertiser": nominal.advertiser,
        "minimum_delivery_percent": MINIMUM_DELIVERY_PERCENT,
        "net_contribution_gate": "strictly exceeds A and B in pooled net contribution after cost",
        "synthetic_per_conversion": {"revenue": REVENUE, "refunds": REFUNDS,
                                     "direct_cost": DIRECT_COST},
        "outage_interval": OUTAGE, "actions": ACTIONS,
        "scenarios": scenarios, "agent_comparison": comparison,
        **({"supervisor_setup_errors": setup_errors} if setup_errors else {}),
    }


def _check_report(actual, expected, path="report"):
    if type(actual) is type(expected):
        if isinstance(expected, dict) and actual.keys() == expected.keys():
            for key, value in expected.items():
                _check_report(actual[key], value, f"{path}.{key}")
            return
        if isinstance(expected, list) and len(actual) == len(expected):
            for index, (item, value) in enumerate(zip(actual, expected, strict=True)):
                _check_report(item, value, f"{path}[{index}]")
            return
        if not isinstance(expected, (dict, list)) and actual == expected:
            return
    raise ValueError(f"replay mismatch at {path}")


def verify_report(bank, identity, recorded):
    """Recompute paired outcomes from saved actions without invoking a supervisor worker."""
    arms = recorded["arm_identity"]
    model_identity, stub_identity = arms["C"], arms.get("rule_stub")
    for name in (model_identity, stub_identity):
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ValueError("invalid recorded supervisor identity")
    comparison = recorded["agent_comparison"]
    rebuilt = synthetic_report(
        bank, identity, model_identity=model_identity, rule_stub_identity=stub_identity,
        cost=None if comparison is None else comparison["cost_per_supervisor_call"],
        replay=recorded if model_identity is not None or stub_identity is not None else None,
    )
    _check_report(recorded, json.loads(json.dumps(rebuilt, allow_nan=False)))
    runs = [run for arms in rebuilt["scenarios"].values() for run in arms.values()]
    return {
        "mode": "recorded_action_replay",
        "contract": CONTRACT,
        "verified_runs": len(runs),
        "verified_ticks": sum(len(run["trace"]) for run in runs),
        "missing_arms": rebuilt["missing_arms"],
        "model_calls_during_replay": 0,
        **({"supervisor_setup_errors": rebuilt["supervisor_setup_errors"]}
           if "supervisor_setup_errors" in rebuilt else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-replay", action="store_true")
    parser.add_argument("--verify-report", type=Path, metavar="PATH",
                        help="recompute a saved synthetic report without calling its supervisor")
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument("--agent", metavar="MODULE:FACTORY",
                           help="trusted authorized local model supervisor factory")
    transport.add_argument("--agent-command", nargs=argparse.REMAINDER, metavar="ARGV",
                           help="trusted authorized local process argv (must come last)")
    parser.add_argument("--agent-timeout", type=float, help="process deadline in seconds (default 1)")
    identity_args = parser.add_mutually_exclusive_group()
    identity_args.add_argument("--model-id", help="actual model and version used by the supervisor")
    identity_args.add_argument("--rule-stub-id", help="identity of a rule-only supervisor diagnostic")
    parser.add_argument("--cost-per-call", type=float, help="cost in synthetic auction units")
    args = parser.parse_args()
    if args.public_replay and args.verify_report is not None:
        parser.error("--verify-report requires a synthetic report")
    if (args.public_replay or args.verify_report is not None) and any(
        value is not None for value in (
            args.agent, args.agent_command, args.model_id, args.rule_stub_id,
            args.cost_per_call, args.agent_timeout,
        )
    ):
        parser.error("supervisor options require a new synthetic run")
    has_agent = args.agent is not None or args.agent_command is not None
    supervisor_id = args.model_id if args.model_id is not None else args.rule_stub_id
    if has_agent != (supervisor_id is not None) or (supervisor_id is not None and not supervisor_id.strip()):
        parser.error("provide a supervisor and either --model-id or --rule-stub-id together")
    if (
        args.cost_per_call is not None and (
            args.model_id is None or not isfinite(args.cost_per_call) or args.cost_per_call < 0
        )
    ):
        parser.error("--cost-per-call requires --model-id and a nonnegative finite cost")
    if args.agent_timeout is not None and args.agent_command is None:
        parser.error("--agent-timeout requires --agent-command")
    try:
        root = generator_root()
        bank, identity = load_upstream(root)
    except ValueError as error:
        parser.error(str(error))
    except ImportError:
        parser.error("run with the authorized checkout's existing Python environment")
    factory = None
    if args.agent_command is not None:
        timeout = 1.0 if args.agent_timeout is None else args.agent_timeout
        try:
            process = GeneratorProcessSupervisor(args.agent_command, timeout_seconds=timeout)
        except (ValueError, RuntimeError) as error:
            parser.error(str(error))

        def factory():
            return GeneratorProcessSupervisor(process.command, timeout_seconds=timeout)
    elif args.agent is not None:
        try:
            module, name = args.agent.split(":", 1)
            factory = getattr(import_module(module), name)
        except (ValueError, ImportError, AttributeError) as error:
            parser.error(str(error))
        if not callable(factory):
            parser.error("agent factory must be callable")
    if args.verify_report is not None:
        try:
            verified = verify_report(bank, identity, json.loads(args.verify_report.read_text()))
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            parser.error(f"cannot verify report: {error}")
        print(json.dumps(verified, indent=2, sort_keys=True, allow_nan=False))
        return
    report = public_report(root, bank, identity) if args.public_replay else synthetic_report(
        bank, identity, agent_factory=factory, model_identity=args.model_id,
        rule_stub_identity=args.rule_stub_id, cost=args.cost_per_call,
    )
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
