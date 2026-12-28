"""Compare maturity and recoverable suspension under the recovery-v1 protocol."""

import argparse
import json
from dataclasses import dataclass
from enum import StrEnum

from .environment import (
    _INCIDENT_TICKS,
    _REPORT_GAP_TICKS,
    _Events,
    Action,
    Cohort,
    Environment,
    Observation,
)
from .evaluation import _evaluate
from .policies import Policy, maturity


PROTOCOL_VERSION = "recovery-v1"
INCIDENT_WINDOWS = {
    "landing_failure": _INCIDENT_TICKS,
    "reporting_gap": _REPORT_GAP_TICKS,
    "conversion_delay": _INCIDENT_TICKS,
}


class RecoveryAction(StrEnum):
    SUSPEND = "suspend"
    PROBE = "probe"
    RESUME = "resume"


@dataclass(frozen=True, slots=True)
class RecoveryObservation(Observation):
    suspended: bool
    probe_tick: int | None

    @property
    def probe_report(self) -> Cohort | None:
        if self.probe_tick is None or self.report.as_of < self.tick:
            return None
        return next((row for row in self.report.cohorts if row.tick == self.probe_tick), None)

    @property
    def can_probe(self) -> bool:
        if not self.suspended or self.report.as_of < self.tick:
            return False
        if self.probe_tick is None:
            return True
        probe = self.probe_report
        return probe is not None and (probe.spend == 0 or probe.conversions == 0)

    @property
    def can_resume(self) -> bool:
        probe = self.probe_report
        return self.suspended and probe is not None and (probe.conversions or 0) > 0


class RecoveryEnvironment(Environment):
    """Gate delivery with recovery states while sharing the v0.1 accounting path."""

    def __init__(self, scenario: str, seed: int, *, budget: int = 2200, _events: _Events | None = None):
        super().__init__(scenario, seed, budget=budget, _events=_events)
        self._suspended = False
        self._probe_tick: int | None = None
        self.action_errors: list[dict[str, str | int]] = []

    @property
    def observation(self) -> RecoveryObservation:
        current = super().observation
        return RecoveryObservation(
            current.tick, current.budget, current.report, current.pending_keys, current.paused,
            self._suspended, self._probe_tick,
        )

    def step(self, action: str) -> RecoveryObservation:
        current = self.observation
        if current.tick == self.horizon:
            raise RuntimeError("episode is complete")
        delivery_action = self._delivery_action(current, action)
        if delivery_action is None:
            self.action_errors.append({"tick": current.tick, "action": str(action)})
            delivery_action = Action.WAIT
        super().step(delivery_action)
        return self.observation

    def _delivery_action(self, current: RecoveryObservation, action: str) -> Action | None:
        if action == Action.PAUSE:
            self._suspended = False
            self._probe_tick = None
            return Action.PAUSE
        if action == Action.WAIT:
            return Action.WAIT
        if action == RecoveryAction.SUSPEND and not (current.paused or current.suspended):
            self._suspended = True
            return Action.WAIT
        if not current.suspended:
            return Action(action) if action in (Action.CONTINUE, Action.ROLLBACK) else None
        if action == RecoveryAction.PROBE and current.can_probe:
            self._probe_tick = current.tick
            return Action.ROLLBACK
        if action == RecoveryAction.RESUME and current.can_resume:
            self._suspended = False
            self._probe_tick = None
            return Action.CONTINUE
        return None


def recovery(observation: Observation) -> Action | RecoveryAction:
    """Reuse maturity while active and wait for settled probe evidence to resume."""
    if not isinstance(observation, RecoveryObservation):
        raise TypeError("recovery policy requires a recovery-v1 observation")
    if not observation.suspended:
        action = maturity(observation)
        if action == Action.PAUSE and not observation.paused:
            return RecoveryAction.SUSPEND
        return action
    if observation.can_resume:
        return RecoveryAction.RESUME
    if observation.can_probe:
        return RecoveryAction.PROBE
    return Action.WAIT


def evaluate_recovery(
    scenario: str, seed: int, policy: Policy, *, policy_name: str = "custom", budget: int = 2200,
) -> dict[str, object]:
    """Run a policy and derive incident-window metrics from its mature settlement."""
    outage = INCIDENT_WINDOWS[scenario]

    def make_environment() -> RecoveryEnvironment:
        return RecoveryEnvironment(scenario, seed, budget=budget)

    environment = make_environment()
    row = _evaluate(scenario, seed, policy, policy_name, environment, make_environment,
                    stop_actions=(Action.PAUSE, RecoveryAction.SUSPEND))
    row.update(_window_metrics(environment, outage))
    return row


def _window_metrics(environment: RecoveryEnvironment, outage: range | None) -> dict[str, object]:
    settlement = environment.settle()
    recovery_window = range(outage.stop, environment.horizon) if outage is not None else range(0)
    first_recovery_charge = next(
        (charge.tick for charge in settlement.charges if charge.tick in recovery_window), None,
    )
    return dict(
        outage_window=None if outage is None else [outage.start, outage.stop],
        recovery_window=None if outage is None else [recovery_window.start, recovery_window.stop],
        outage_spend=sum(charge.cost for charge in settlement.charges if outage is not None and charge.tick in outage),
        post_recovery_conversions=sum(
            cohort.conversions or 0 for cohort in settlement.report.cohorts
            if cohort.tick in recovery_window
        ),
        recovery_delay=None if first_recovery_charge is None else first_recovery_charge - recovery_window.start,
        invalid_actions=len(environment.action_errors),
        action_errors=environment.action_errors,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the report as JSON (default)")
    parser.add_argument("--seeds", type=int, default=32, help="number of seeds starting at zero")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    results = [
        evaluate_recovery(scenario, seed, policy, policy_name=policy.__name__)
        for scenario in INCIDENT_WINDOWS
        for policy in (maturity, recovery)
        for seed in range(args.seeds)
    ]
    print(json.dumps({"protocol_version": PROTOCOL_VERSION, "results": results},
                     allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
