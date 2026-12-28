# AdAgentBench benchmark card

[简体中文](评测说明.md) · [Quick start](../README.md) · [Protocol and audit details](evaluation.md)

AdAgentBench evaluates sequential ad delivery decisions under incomplete or delayed evidence. It measures when to keep delivering, wait, roll back, suspend, probe or resume, and how those actions affect spend, mature conversions and recovery. Integer-cent budgets and business-key deduplication apply to every run.

## Tasks and inputs

| Run | Cases and public seeds | Strategies |
| --- | --- | --- |
| v0.1 | Four fixed incidents covering report freeze, late conversions, landing outage and late receipts. The example uses seeds 0–2, eight ticks and a 2,200-cent budget. | `threshold` and `maturity` rules. Both use a permanent pause. |
| `recovery-v1` | Fixed landing outage, report freeze and late conversion cases. Seeds 0–15 for development and 16–31 for retained validation, with eight ticks and a 2,200-cent budget. | Permanent-pause `maturity` and `recovery`, which can suspend, probe one opportunity and resume on mature evidence. |
| `stress-v1` | Six families covering the four incidents, a healthy control and compound faults. Twelve ticks, randomized incident schedules, and budgets of 900, 1,600 or 3,000 cents. The 16-case splits per family use even seeds 32–62 for development and odd seeds 33–63 for evaluation. | The same `maturity` and `recovery` rules. Each pair shares opportunities, incidents and budget. |
| Offline Agent (`agent-process-v1`) | Six `stress-v1` pairs at evaluation seed 37 and 3,000 cents, plus live protocol checks. | Python `maturity` baseline and `minimal_process_agent` rule script scored by the same evaluator. |
| Bid economics (`adagentbench.economics.v1`) | 96 matched synthetic cases across four scenarios, 24 public evaluation seeds and three budgets, plus a separate development split. | Numeric bidding rules and trusted local Python candidates receive the same opportunities. |

The [bid economics and delivery protocol](bidding-delivery.md) documents contribution, wins and delivery volume, and the separate local audit of exported control/treatment results. The reference delivery fixture uses synthetic data.

The market, incident schedules and checked-in JSON samples come from this project's seeded simulator. Policy observations contain the currently visible report and receipt state. Final ledgers, future events and reference replays are audit data. AD-Bench v2 informed trace auditability, and the Soku and Parallel AdsBench materials informed evaluation design. Their accounts, datasets and tasks are outside the benchmark inputs. [Primary sources and adoption decisions](research.md)

The candidate contains no explicit license grant for the generated sample data or the code. Record any authorization separately before treating either as licensed.

## Scoring

| Metric | Source and denominator |
| --- | --- |
| Spend and mature conversions | Sum charges from the final ledger and mature conversions from the final cohort report. CPA divides spend by mature conversions, pooled across the selected runs for an aggregate CPA. Budget utilization divides spend by the budget. |
| False stops | Keep the original action prefix and continue from the first pause or suspension. A positive mature conversion count in that tick's counterfactual cohort flags a false stop. The denominator is episodes with a first stop. |
| Incident spend and recovery | Sum charges in the half-open incident window and conversions attributed to cohorts delivered in the recovery window. Recovery delay counts ticks from recovery-window start to the first charged purchase, including probes. The mean uses runs with a recovery charge and records their count alongside all recovery-eligible episodes. |
| Episode failures | Zero mature conversions uses all episodes. Zero recovery conversions and no recovery delivery use all episodes with a recovery window, including budget-exhausted episodes. |
| Retries and duplicate charges | Attempts per retried key uses distinct retried keys. Duplicate charges are ledger rows above the number of distinct keys, and the rate uses all charge rows. |
| Invalid actions and Agent failures | Use decision steps as the denominator. Agent traces record status, the applied action and latency, including the fallback when a decision fails. |

Zero denominators yield undefined rates or CPA, represented by `null` where emitted. The stress report uses 2,000 budget-stratified bootstrap draws of whole episode pairs for descriptive 95% intervals of mean candidate-minus-baseline differences. Recompute totals from `trace.settlement` and verify decision evidence in `trace.steps`. The stress tests also reconstruct seeded opportunities, reports and receipts independently.

## Reproduce and extend

Run from the repository root on macOS or Linux with Python 3.12. The commands use the standard library and synthetic inputs offline.

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
python3.12 -B -m adagentbench.recovery --json --seeds 32
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16
python3.12 -B -m adagentbench.stress --json --split dev --seeds 16
python3.12 -B -m adagentbench.agent_eval --offline --json
```

Compare the deterministic commands with the [24-row v0.1 example](../reports/example.json), [192-row recovery report](../reports/recovery.json) and [192-row stress evaluation report](../reports/stress.json). The offline Agent run emits 12 rows and checks `valid_action`, `invalid_action` and `timeout`. Its latency and runtime metadata vary by host. [CI workflow](../.github/workflows/offline.yml)

Use [`evaluate` and `json_policy`](evaluation.md#python-和逐步-json-接入) for a Python callback or in-process JSON exchange. Use [`ProcessPolicy` with `evaluate_agent_case`](evaluation.md#agent-process-v1) for a local executable implementing the versioned single-turn JSON protocol. The process adapter expects trusted code. OS-level isolation is external. A model result requires an actual model run with recorded identity and configuration.

## Limits

The public seeds, single synthetic market, short horizons and small case counts limit inference to these replay tasks. Stress evaluation found a recovery benefit on isolated landing outages and a tie on compound faults. The offline Agent sample verifies integration and its landing-outage case increased incident spend. The results measure rules and scripts on these scenarios. They provide no evidence for live returns, external model rankings or cross-benchmark rankings.
