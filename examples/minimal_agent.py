"""Replace respond() with another offline handler for the same JSON protocol."""

import json
import sys


def respond(request: str) -> str:
    observation = json.loads(request)
    action = "continue"
    if observation["paused"]:
        action = "pause"
    elif observation["report"]["as_of"] < observation["tick"]:
        action = "wait"
    elif observation["pending_keys"]:
        action = "rollback"
    return json.dumps({"action": action})


if __name__ == "__main__":
    for line in sys.stdin:
        print(respond(line), flush=True)
