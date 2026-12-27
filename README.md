# AdAgentBench v0.1

[简体中文](README.zh-CN.md)

AdAgentBench is an offline CPU benchmark for deciding whether to continue, wait for evidence, roll back, or pause when an ad report deteriorates. It replays the same synthetic opportunities for each policy in a given scenario and seed.

## Reproduce

Use Python 3.12 from the repository root. The benchmark and tests use the standard library, synthetic inputs, and no network access or paid APIs.

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
```

The second command emits one JSON object to stdout, with 24 rows in `results` for four scenarios, two policies, and seeds 0 through 2. The checked-in [example report](reports/example.json) is the exact output. Both commands run in a read-only working directory.

```sh
python3.12 -B -m adagentbench --json --seeds 3 |
  python3.12 -B -c 'from pathlib import Path; import sys; assert sys.stdin.buffer.read() == Path("reports/example.json").read_bytes()'
```

## Simulation and policy interface

| Scenario | Simulated event |
| --- | --- |
| `reporting_gap` | The report stops updating while eligible purchases can still incur spend. |
| `conversion_delay` | Spend arrives on time. Conversions arrive late in their original cohort. |
| `landing_failure` | Purchases during the outage incur spend and yield zero conversions. |
| `retry_timeout` | Receipts arrive late. Retries reuse the original business key. |

Each episode has eight decision ticks. `continue` attempts up to three purchases and `rollback` attempts only the first. Both retry pending keys first. `wait` skips purchases and retries for one tick. `pause` latches until the episode ends. The environment enforces a hard budget and charges each business key at most once.

```mermaid
flowchart LR
    Market["Seeded synthetic market"] --> Env["Environment"]
    Env --> Obs["Current observation"]
    Obs --> Policy["Policy callback or JSON handler"]
    Policy -->|action| Env
    Env -->|after the episode| Ledger["Mature settlement and ledger"]
    Market --> Replay["Reference replays"]
    Ledger --> Score["Independent scoring"]
    Replay --> Score
    Score --> Report["JSON results and audit traces"]
```

`threshold` uses the latest eligible cohort and treats missing conversion counts as zero. `maturity` accounts for report freshness, conversion maturity, and pending receipts. Both are deterministic rule baselines. A custom Python callback receives only the current observation. The JSON adapter sends the same fields one tick at a time. See the [protocol and replay examples](docs/evaluation.md) and the [replaceable minimal Agent](examples/minimal_agent.py).

## Metrics and example

| Metric | How to interpret it |
| --- | --- |
| Budget and spend | Integer cents. Spend is the sum of ledger charges, and the budget is the denominator for budget utilization. |
| Mature conversions and CPA | CPA is spend divided by mature conversions, or `null` when there are zero conversions. |
| False stops | Replay the same actions before the first pause, then continue from the pause tick. Count a false stop if that tick's cohort would have produced a mature conversion. Across episodes the denominator is the count of first pauses. |
| Conversion loss | Mature conversions from always continuing minus actual mature conversions under the same budget and seed. The reference conversion count is the denominator for a relative loss. Zero-conversion cohort spend is reported separately. |
| Retries and duplicate charges | Retries count resubmissions, with distinct retried keys as the denominator for attempts per retried key. Duplicate charges are ledger rows above the distinct business-key count, with all ledger rows as the denominator for a duplicate-charge rate. |

In `conversion_delay` with seed 0, find the `threshold` row in the example report. At tick 4, `trace.steps[4]` shows cohort 2 with 260 cents of spend and `null` conversions. The policy pauses. The final settlement credits 2 conversions to cohort 2. The matched pause replay also produces 2 conversions on tick 4, so the pause counts as a false stop. `maturity` waits and then rolls back, finishing with 9 conversions on 1,370 cents versus 7 on 1,092 cents for `threshold`.

The simulator uses fixed incident schedules, one possible conversion per purchase, and a short horizon. The baselines and example Agent are rule scripts. These synthetic results measure the specified replay tasks and cannot establish live ad returns or rank real language models.

[Development record](docs/EVOLUTION.md)
