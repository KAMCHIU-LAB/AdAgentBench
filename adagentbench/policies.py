"""Rule baselines using only the observation available at decision time."""

from collections.abc import Callable

from .environment import Action, Observation


type Policy = Callable[[Observation], Action | str]
_CPA_LIMIT = 240  # cents per reported conversion
_EXPECTED_AGE = 2


def threshold(observation: Observation) -> Action:
    """Pause if the latest funded cohort old enough to report misses the CPA limit."""
    if observation.paused:
        return Action.PAUSE
    for row in reversed(observation.report.cohorts):
        if row.spend and observation.tick - row.tick >= _EXPECTED_AGE:
            conversions = row.conversions or 0
            if row.spend > _CPA_LIMIT * conversions:
                return Action.PAUSE
            break
    return Action.CONTINUE


def maturity(observation: Observation) -> Action:
    """Wait on stale data, limit spend during longer delays, and react to mature results."""
    if observation.paused:
        return Action.PAUSE
    if observation.report.as_of < observation.tick:
        return Action.WAIT

    funded = [row for row in observation.report.cohorts if row.spend]
    overdue_age = max(
        (observation.tick - row.tick for row in funded if row.conversions is None), default=0
    )
    if overdue_age == _EXPECTED_AGE:
        return Action.WAIT
    if overdue_age > _EXPECTED_AGE:
        return Action.ROLLBACK

    mature = [row for row in funded if row.conversions is not None]
    if [row.conversions for row in mature[-2:]] == [0, 0]:
        return Action.PAUSE
    if observation.pending_keys:
        return Action.ROLLBACK
    if mature and mature[-1].spend > _CPA_LIMIT * mature[-1].conversions:
        return Action.ROLLBACK
    return Action.CONTINUE


BASELINES: dict[str, Policy] = {"threshold": threshold, "maturity": maturity}
