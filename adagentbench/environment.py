"""Discrete-time market replay with delayed reporting and receipts."""

from dataclasses import dataclass
from enum import StrEnum
from random import Random


SCENARIOS = ("reporting_gap", "conversion_delay", "landing_failure", "retry_timeout")
_INCIDENT_TICKS = range(2, 5)
_REPORT_GAP_TICKS = range(3, 6)
_MATURITY_AGE = 2
_DELAYED_MATURITY_AGE = 5
_TIMEOUT_TICK = 2
_TIMEOUT_RECEIPT_AGE = 3


class Action(StrEnum):
    CONTINUE = "continue"
    WAIT = "wait"
    ROLLBACK = "rollback"
    PAUSE = "pause"


@dataclass(frozen=True, slots=True)
class Cohort:
    tick: int
    spend: int
    conversions: int | None


@dataclass(frozen=True, slots=True)
class Report:
    as_of: int
    cohorts: tuple[Cohort, ...]


@dataclass(frozen=True, slots=True)
class Observation:
    tick: int
    budget: int
    report: Report
    pending_keys: tuple[str, ...]
    paused: bool


@dataclass(frozen=True, slots=True)
class Charge:
    key: str
    tick: int
    cost: int


@dataclass(frozen=True, slots=True)
class RetryAttempt:
    tick: int
    key: str


@dataclass(frozen=True, slots=True)
class Settlement:
    budget: int
    spend: int
    mature_conversions: int
    retry_attempts: int
    charges: tuple[Charge, ...]
    report: Report
    retries: tuple[RetryAttempt, ...] = ()


@dataclass(frozen=True, slots=True)
class _Opportunity:
    key: str
    tick: int
    cost: int
    converts: bool


class Environment:
    """One episode of eight decision ticks, with money in integer cents.

    At tick t the policy sees the latest report and unresolved receipt keys.
    Its action applies to tick t. Continue buys up to three opportunities in
    slot order. Rollback buys up to the first slot. Both retry pending keys
    before new submissions. Wait skips submissions and retries for one tick.
    Pause does the same and latches for the rest of the episode.

    An observation after a step represents the start of the next tick.
    A cohort appears after its delivery tick, with its conversion count set
    to None until mature. Settlement drains reporting after the episode.
    """

    horizon = 8

    def __init__(self, scenario: str, seed: int, *, budget: int = 2200):
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario: {scenario}")
        if type(budget) is not int or budget < 0:
            raise ValueError("budget must be a nonnegative integer number of cents")
        self._scenario = scenario
        random = Random(seed)
        self._market = tuple(
            tuple(
                _Opportunity(f"{tick}:{slot}", tick, random.randint(80, 100), random.random() < 0.70)
                for slot in range(3)
            )
            for tick in range(self.horizon)
        )
        self._ledger: dict[str, Charge] = {}
        self._pending: dict[str, tuple[_Opportunity, int]] = {}
        self._cohort_spend = [0] * self.horizon
        self._cohort_conversions = [0] * self.horizon
        self._spend = 0
        self._retries: list[RetryAttempt] = []
        self._observation = Observation(0, budget, Report(0, ()), (), False)

    @property
    def observation(self) -> Observation:
        return self._observation

    def step(self, action: Action) -> Observation:
        current = self._observation
        if current.tick == self.horizon:
            raise RuntimeError("episode is complete")
        action = Action(action)
        paused = current.paused or action == Action.PAUSE
        if not paused and action in (Action.CONTINUE, Action.ROLLBACK):
            for opportunity, _ in self._pending.values():
                self._retries.append(RetryAttempt(current.tick, opportunity.key))
                self._submit(opportunity)
            volume = 3 if action == Action.CONTINUE else 1
            for opportunity in self._market[current.tick][:volume]:
                self._submit(opportunity)

        next_tick = current.tick + 1
        self._pending = {
            key: pending for key, pending in self._pending.items() if pending[1] > next_tick
        }
        report = current.report
        if self._scenario != "reporting_gap" or next_tick not in _REPORT_GAP_TICKS:
            report = self._report(next_tick)
        self._observation = Observation(next_tick, current.budget, report, tuple(self._pending), paused)
        return self._observation

    def settle(self) -> Settlement:
        if self._observation.tick != self.horizon:
            raise RuntimeError("settlement requires a completed episode")
        final_tick = max(self._maturity_tick(tick) for tick in range(self.horizon))
        report = self._report(final_tick)
        return Settlement(
            self._observation.budget,
            self._spend,
            sum(row.conversions for row in report.cohorts if row.conversions is not None),
            len(self._retries),
            tuple(self._ledger.values()),
            report,
            tuple(self._retries),
        )

    def _submit(self, opportunity: _Opportunity) -> None:
        key, tick, cost = opportunity.key, opportunity.tick, opportunity.cost
        if key in self._ledger or self._spend + cost > self._observation.budget:
            return
        self._ledger[key] = Charge(key, tick, cost)
        self._spend += cost
        self._cohort_spend[tick] += cost
        if opportunity.converts and not (
            self._scenario == "landing_failure" and tick in _INCIDENT_TICKS
        ):
            self._cohort_conversions[tick] += 1
        if self._scenario == "retry_timeout" and tick == _TIMEOUT_TICK:
            self._pending[key] = (opportunity, tick + _TIMEOUT_RECEIPT_AGE)

    def _maturity_tick(self, tick: int) -> int:
        if self._scenario == "conversion_delay" and tick in _INCIDENT_TICKS:
            return tick + _DELAYED_MATURITY_AGE
        return tick + _MATURITY_AGE

    def _report(self, as_of: int) -> Report:
        return Report(as_of, tuple(
            Cohort(
                tick,
                self._cohort_spend[tick],
                self._cohort_conversions[tick] if self._maturity_tick(tick) <= as_of else None,
            )
            for tick in range(min(as_of, self.horizon))
        ))
