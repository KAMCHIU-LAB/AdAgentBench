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


@dataclass(frozen=True, slots=True)
class _Events:
    landing: range = range(0)
    reporting: range = range(0)
    conversion: range = range(0)
    maturity_age: int = _DELAYED_MATURITY_AGE
    receipt_tick: int | None = None
    receipt_age: int = _TIMEOUT_RECEIPT_AGE


_FIXED_EVENTS = {
    "landing_failure": _Events(landing=_INCIDENT_TICKS),
    "reporting_gap": _Events(reporting=_REPORT_GAP_TICKS),
    "conversion_delay": _Events(conversion=_INCIDENT_TICKS),
    "retry_timeout": _Events(receipt_tick=_TIMEOUT_TICK),
}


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

    def __init__(self, scenario: str, seed: int, *, budget: int = 2200, _events: _Events | None = None):
        if _events is None and scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario: {scenario}")
        if type(budget) is not int or budget < 0:
            raise ValueError("budget must be a nonnegative integer number of cents")
        self._events = _FIXED_EVENTS[scenario] if _events is None else _events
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

    def step(self, action: str) -> Observation:
        current = self._observation
        if current.tick == self.horizon:
            raise RuntimeError("episode is complete")
        action = Action(action)
        paused = current.paused or action == Action.PAUSE
        if not paused and action in (Action.CONTINUE, Action.ROLLBACK):
            self._retry_pending()
            volume = 3 if action == Action.CONTINUE else 1
            for opportunity in self._market[current.tick][:volume]:
                self._submit(opportunity)

        next_tick = current.tick + 1
        self._pending = {
            key: pending for key, pending in self._pending.items() if pending[1] > next_tick
        }
        report = current.report
        if next_tick not in self._events.reporting:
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

    def _retry_pending(self, keys: tuple[str, ...] | None = None) -> None:
        for key in self._pending if keys is None else keys:
            opportunity, _ = self._pending[key]
            self._retries.append(RetryAttempt(self._observation.tick, opportunity.key))
            self._submit(opportunity)

    def _submit(self, opportunity: _Opportunity) -> None:
        key, tick, cost = opportunity.key, opportunity.tick, opportunity.cost
        if key in self._ledger or self._spend + cost > self._observation.budget:
            return
        self._ledger[key] = Charge(key, tick, cost)
        self._spend += cost
        self._cohort_spend[tick] += cost
        if opportunity.converts and tick not in self._events.landing:
            self._cohort_conversions[tick] += 1
        push_tick = self._receipt_push_tick(tick)
        if push_tick is not None:
            self._pending[key] = (opportunity, push_tick)

    def _receipt_push_tick(self, tick: int) -> int | None:
        if tick == self._events.receipt_tick:
            return tick + self._events.receipt_age
        return None

    def _maturity_tick(self, tick: int) -> int:
        if tick in self._events.conversion:
            return tick + self._events.maturity_age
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
