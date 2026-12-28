"""One-shot Agent adapter that uses the existing offline example rule."""

import json
import sys

from adagentbench.process_policy import PROTOCOL_VERSION
from examples.minimal_agent import respond


def main() -> None:
    request = json.load(sys.stdin)
    if request["protocol_version"] != PROTOCOL_VERSION:
        raise ValueError("unsupported process protocol")
    decision = json.loads(respond(json.dumps(request["observation"])))
    print(json.dumps({"protocol_version": PROTOCOL_VERSION, "action": decision["action"]}))


if __name__ == "__main__":
    main()
