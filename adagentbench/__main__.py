"""Run the seeded reference evaluation and emit one JSON object."""

import argparse
import json

from .environment import SCENARIOS
from .evaluation import evaluate
from .policies import BASELINES


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the report as JSON (default)")
    parser.add_argument("--seeds", type=int, default=3, help="number of seeds starting at zero")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    results = [
        evaluate(scenario, seed, policy, policy_name=name)
        for scenario in SCENARIOS
        for name, policy in BASELINES.items()
        for seed in range(args.seeds)
    ]
    print(json.dumps({"results": results}, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
