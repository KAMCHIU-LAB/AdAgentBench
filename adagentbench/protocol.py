"""Turn an offline JSON request/reply handler into a Python policy callback."""

import json
from collections.abc import Callable
from dataclasses import asdict

from .environment import Action, Observation
from .policies import Policy


def json_policy(exchange: Callable[[str], str]) -> Policy:
    """Send one observation object and read one object with an action string."""
    def policy(observation: Observation) -> Action:
        request = json.dumps(asdict(observation), separators=(",", ":"))
        reply = json.loads(exchange(request))
        if not isinstance(reply, dict) or reply.keys() != {"action"}:
            raise ValueError("expected a JSON object containing only 'action'")
        return Action(reply["action"])

    return policy
