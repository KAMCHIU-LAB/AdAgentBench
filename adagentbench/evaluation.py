"""Replay one policy and score its settled ledger against matched reference runs."""

from dataclasses import asdict

from .environment import Action, Environment, Settlement
from .policies import Policy


def evaluate(
    scenario: str, seed: int, policy: Policy, *, policy_name: str = "custom", budget: int = 2200
) -> dict[str, object]:
    """Call policy once per decision tick with only the current Observation."""
    environment = Environment(scenario, seed, budget=budget)
    actions: list[Action] = []
    steps = []
    for _ in range(environment.horizon):
        observation = environment.observation
        action = Action(policy(observation))
        actions.append(action)
        steps.append({"observation": asdict(observation), "action": action.value})
        environment.step(action)
    settled = environment.settle()

    reference = _continue_replay(scenario, seed, budget)
    pause_tick = actions.index(Action.PAUSE) if Action.PAUSE in actions else None
    pause_replay = None
    if pause_tick is not None:
        pause_replay = _continue_replay(scenario, seed, budget, actions[:pause_tick])
    return {
        "scenario": scenario,
        "policy": policy_name,
        "seed": seed,
        **_score(settled, reference, pause_tick, pause_replay),
        "trace": {
            "steps": steps,
            "final_observation": asdict(environment.observation),
            "settlement": asdict(settled),
            "reference": asdict(reference),
            "pause_replay": asdict(pause_replay) if pause_replay is not None else None,
        },
    }


def _continue_replay(
    scenario: str, seed: int, budget: int, prefix: list[Action] | None = None
) -> Settlement:
    environment = Environment(scenario, seed, budget=budget)
    if prefix is not None:
        for action in prefix:
            environment.step(action)
    while environment.observation.tick < environment.horizon:
        environment.step(Action.CONTINUE)
    return environment.settle()


def _score(
    settled: Settlement, reference: Settlement, pause_tick: int | None, pause_replay: Settlement | None
) -> dict[str, int | float | None]:
    recoverable = conversions_at_pause = 0
    if pause_replay is not None and pause_tick is not None:
        cohorts = pause_replay.report.cohorts[pause_tick:]
        conversions_at_pause = cohorts[0].conversions or 0
        recoverable = sum(row.conversions or 0 for row in cohorts)
    unique_charge_keys = len({charge.key for charge in settled.charges})
    conversions = settled.mature_conversions
    return {
        "budget": settled.budget,
        "spend": settled.spend,
        "mature_conversions": conversions,
        "cpa": settled.spend / conversions if conversions else None,
        "pause_tick": pause_tick,
        "pauses": int(pause_tick is not None),
        "false_stops": int(conversions_at_pause > 0),
        "recoverable_conversions_on_pause_tick": conversions_at_pause,
        "recoverable_conversions_after_pause": recoverable,
        "budget_remaining": settled.budget - settled.spend,
        "reference_spend": reference.spend,
        "reference_mature_conversions": reference.mature_conversions,
        "conversion_loss": reference.mature_conversions - conversions,
        "zero_conversion_spend": sum(row.spend for row in settled.report.cohorts
                                     if row.conversions == 0),
        "retry_attempts": settled.retry_attempts,
        "retried_keys": len({retry.key for retry in settled.retries}),
        "charge_count": len(settled.charges),
        "duplicate_charges": len(settled.charges) - unique_charge_keys,
    }
