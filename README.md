# AdAgentBench

[简体中文](README.zh-CN.md) · [Agent bidding architecture](docs/agent-bidding.md) · [Benchmark card](docs/benchmark-card.md)

AdAgentBench is an offline CPU benchmark for numeric ad bidding, delivery economics and sequential fault recovery. It measures delivery, mature conversions and contribution after ad spend on matched synthetic cases, and can audit exported control and treatment results.

## Current scope and progress

AdAgentBench is an engineering benchmark for testing an additional decision layer on top of a frozen bidder. Stages 40–57 cover budget reserves, fault recovery, pacing, and the trade-off between recovering impressions and preserving mature net contribution. Stage 57 is a reproducible rule experiment on 20 synthetic development cases. Two of four delayed-acceleration variants met the impression floor in every case. All four stayed within budget and fell short of the strongest frozen rule on net contribution.

[Stage 57 report](reports/iteration-57-generator.json) · [Progress log (Chinese)](PROGRESS.md) · [Engineering record](docs/EVOLUTION.md) · [Design, literature and evidence limits](docs/agent-bidding.md)

```mermaid
flowchart LR
    M["Matched market and budget"] --> O["Current visible state"]
    O --> B["Frozen bidder and feedback selector"]
    B --> S["Supervisor applies the action"]
    S --> A["Auction and hard-budget checks"]
    A --> L["Spend, wins and conversion ledger"]
    L -->|Visible feedback| O
    L --> E["Mature settlement and paired score"]
```

The [supervision entry point](examples/generator_supervision.py) runs this loop. The [configuration experiment](examples/generator_feedback_panel.py) instead selects a feedback weight after the common warm-up. These studies measure incremental contribution over rules within their stated conditions.


## Quick start

Use Python 3.12 on macOS or Linux from the repository root. The benchmark and tests use the standard library and synthetic inputs. They run offline without account credentials.

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
python3.12 -B -m adagentbench.recovery --json --seeds 32
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16
python3.12 -B -m adagentbench.agent_eval --offline --json
```

Each evaluation emits one JSON object to stdout. The v0.1 invocation emits 24 rows for four scenarios, two policies and seeds 0 through 2. The bare `python3.12 -B -m adagentbench` command also reproduces the [example report](reports/example.json). The [CI workflow](.github/workflows/offline.yml) runs the offline suite and checks report equality.

```sh
python3.12 -B -m adagentbench --json --seeds 3 |
  python3.12 -B -c 'from pathlib import Path; import sys; assert sys.stdin.buffer.read() == Path("reports/example.json").read_bytes()'
```

## Bidding, delivery and profit

Stage 25 acceptance reproduced both frozen reports byte for byte and exercised historical import with the synthetic fixture.

```sh
python3.12 -B -m adagentbench.economics --json --split eval --seeds 24
python3.12 -B -m adagentbench.delivery --input examples/delivery_fixture.csv --source synthetic --currency CNY --as-of 2026-12-20 --maturity-days 30 --json
```

[Auction replay](adagentbench/economics.py) gives each policy the same synthetic market and budget. A policy sends an integer bid or zero to skip. A qualifying bid clears at a hidden market price only if the budget can cover it. The final ledger deducts refunds, direct costs and ad spend from gross revenue. It reports bids, wins, impressions, mature conversions, spend, ROAS, CPA and net contribution. The [96-case report](reports/economics.json) pools amounts and includes scenario and budget breakdowns.

| Rule | Impressions | Mature conversions | Ad spend (cents) | Net contribution (cents) |
| --- | ---: | ---: | ---: | ---: |
| No bid | 0 | 0 | 0 | 0 |
| Fixed bid | 3,495 | 1,183 | 252,161 | 213,821 |
| Maximum bid | 4,519 | 1,478 | 516,410 | 60,955 |
| Margin-based bid | 3,093 | 1,191 | 267,839 | 310,517 |

The margin-based rule improves net contribution on 85 of 96 matched cases while reducing total impressions. The maximum bid increases conversions while reducing net contribution on 56 of 96 matched cases. Use `--split dev` when changing a policy, `--trace` to audit per-request decisions and settlement, and `--candidate MODULE:FUNCTION` to run trusted local Python policy code.

The second command reproduces the [synthetic delivery audit](reports/delivery-example.json). It includes assigned units that received zero impressions and reports mature per-assignment-unit differences between arms. Pass an authorized export with `--source historical` to check historical outcomes. See the [scoring protocol, input contract and interpretation](docs/bidding-delivery.md) before comparing strategies. The reference reports use generated data and rule policies.

### Daypart pacing experiment

On 144 public reserved synthetic cases, a 40/60 spend target across the two halves raised contribution by 14,474 cents against uniform pacing. It retained 6,853 of 7,032 impressions (97.45%), below the 98% floor. The [paired report](reports/economics-daypart-pacing.json) includes two fixed-price controls, budget and scenario breakdowns, and mature revenue, refunds and direct costs. The [experiment runner](examples/daypart_pacing.py) builds the independent markets and uses the same [settlement engine](adagentbench/economics.py).

```sh
python3.12 -B -m examples.daypart_pacing | cmp - reports/economics-daypart-pacing.json
```

### Frozen bidder supervision

The [stage 26 runner](examples/generator_supervision.py) uses an authorized frozen generator checkout and its existing Python environment to run the original generator with the same settlement under A (unmodified) and B (rule supervisor). Set `ADAGENTBENCH_GENERATOR_ROOT` to that checkout; its source and weights are not included in this public repository, so this optional integration requires local access. The frozen runner requires this variable and reports a configuration error for a missing or invalid checkout. The rest of the synthetic benchmark runs from a clean clone. It reproduces the [public replay](reports/generator-public-replay.json) and records separate [synthetic healthy and outage traces](reports/generator-supervision.json). An adapter implements `--agent MODULE:FACTORY --model-id VERSION`. The factory creates one supervisor per case, which receives a `SupervisorObservation` each tick and returns `pause`, `probe` or `resume`. An optional `--cost-per-call` supplies cost in synthetic auction units.

```sh
export ADAGENTBENCH_GENERATOR_ROOT="/path/to/authorized-generator-checkout"
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision | cmp - reports/generator-supervision.json
```

[Stage 27](reports/iteration-27-generator.json) adds a JSON process entry for a trusted local model. The runner writes one request per tick with `protocol_version: "generator-supervisor-process-v1"`, `observation` (the same visible fields as B), and `actions`. The worker returns one JSON object with the same `protocol_version` and an `action`. Each request starts a fresh process with an empty environment. The default deadline is 1 second, and the byte limits are 16,384 for input and 4,096 for output. A failed exchange applies `pause` for that tick and records the reason. Decision latency includes process startup. Supply a worker that makes one inference call per decision for per-call cost accounting. The report includes the transport, protocol version, deadline, byte limits and fallback. The launch command stays local. Use a shareable version identifier for the model or rule diagnostic.

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision \
  --model-id MODEL_VERSION --agent-timeout 5 --agent-command /absolute/path/to/local-worker
```

[Stage 28](reports/iteration-28-generator.json) uses `--rule-stub-id ID` for rule-only diagnostics with either transport. The runner records the diagnostic as `rule_stub` with its own call count, latency, and trace. The diagnostic leaves C missing and `agent_comparison` empty. Use `--model-id` after verifying that the authorized worker runs the named model once per decision. The runner records the supplied identity. `--cost-per-call` applies to model runs.

For a completed A/B/C comparison, `admitted` is false if any supervisor decision fails, either case falls below 98% of A or B impressions, or pooled net contribution cannot strictly beat both controls even at zero call cost. With those gates satisfied, unknown pricing leaves `admitted` null and the break-even cost is reported per call. A strictly positive gain requires a price below that break-even value. [Stage 29 gate verification](reports/iteration-29-generator.json)

Stage 30 adds offline verification of saved synthetic reports. The frozen runner regenerates A and B and replays recorded supervised actions through the original bidder and settlement engine. It checks each tick's observation and settlement, the final metrics and any comparison verdict. The command exits nonzero on a mismatch. Model identity, per-tick latency and supplied price require evidence from the original run. [Stage 30 report](reports/iteration-30-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision --verify-report reports/generator-supervision.json
```

A Python supervisor that raises an exception while deciding records `supervisor_error` and pauses for that tick. The paired run continues, and the trace records the status and latency while keeping exception details local. The tests cover both transports, including a rule diagnostic with one failed decision and a case where every decision fails. [Stage 33 verification](reports/iteration-33-generator.json)

If the Python factory raises while initializing a case, the runner records `supervisor_init_error` under `supervisor_setup_errors`. Both controls and the other case still run. The failed case makes zero supervisor decisions. If model initialization fails, the paired comparison stays empty. Saved reports with this failure can still be verified offline. [Stage 34 rule diagnostic](reports/iteration-34-generator.json)

Saved-trace verification checks that each supervised decision status belongs to its recorded transport. For example, a `timeout` under the Python transport fails verification even when the pause and settlement are otherwise consistent. The diagnostic identifies the case, arm and tick. Actual model execution still requires evidence from the original run. [Stage 35 verification](reports/iteration-35-generator.json)

Stage 36 also checks that saved JSON process reports declare the supported protocol, pause fallback, a finite positive deadline and positive integer byte limits. A mismatch identifies the case, arm and configuration field. Replay checks the declared configuration and recomputes settlement from the saved actions. [Stage 36 verification](reports/iteration-36-generator.json)

The [completed paired A/B/C report](reports/generator-live-agent.json) used GPT‑6 Luna for all 96 supervised decisions and replays six arm/case combinations without model calls. The model added 25.03 synthetic units over B in the outage and lost 50.00 against B in the healthy case. Pooled contribution was 935.72 versus B's 960.69 before inference costs. In the outage it retained 7,842 of A's 8,327 impressions (94.18%), below the 98% gate. The model fails admission even at zero inference cost. Model-call latency was 4.74 seconds at the median and 6.68 seconds at p95. [Model decision evidence](reports/generator-live-agent-evidence.json)

```sh
python3.12 -B -m examples.generator_model_evidence --study supervision
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision \
  --verify-report reports/generator-live-agent.json
```

```sh
ADAGENTBENCH_FROZEN_PANEL=1 "$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m unittest discover -s tests -p test_generator_supervision.py
```

### Agent configuration uplift

The [feedback panel](examples/generator_feedback_panel.py) changes the weight of pending conversion estimates once, after a common 12-tick warm-up. A is the unchanged bidder, B is a fixed fraction selected on 48 development cases, and B2 is a development-selected rule using pending share and spend pace. C calls GPT‑6.2 Sol only when B2 proposes an adjustment. Every arm uses the same frozen bidder, opportunities and settlement within each of the 48 separate test cases.

| Arm | Impressions | Mature conversions | Net contribution before inference cost |
|---|---:|---:|---:|
| A / B | 332,786 | 3,539 | 21,368.13 |
| B2 | 337,824 | 3,577 | 21,553.37 |
| C | 337,824 | 3,577 | 21,553.37 |

C chose the B2 fraction on all three model calls. It met the delivery and budget gates and produced **0.00 incremental contribution over B2 before inference cost**, so it failed the gain gate. The rule contributed 185.24 synthetic units over A. An oracle with access to final outcomes had 38.65 units of headroom over B2 across the four available fractions. The cases use four synthetic market seeds and support a descriptive comparison under this setup. Model billing has no configured conversion to synthetic units. [Frozen market panel](reports/generator-feedback-panel.json) · [Paired Agent result](reports/generator-feedback-agent.json) · [Model request evidence](reports/generator-feedback-agent-evidence.json)

```sh
python3.12 -B -m examples.generator_model_evidence --study feedback
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_feedback_panel \
  --verify-report reports/generator-feedback-panel.json --verify-agent reports/generator-feedback-agent.json
```

### Recovery pacing experiment

Stage 40 uses one bid multiplier for the rest of the episode, chosen at the first resume tick after the rule's recovery probe. The original generator and auction settlement remain fixed. A fixed 1.25× rule and a rule that activates 1.25× only when the remaining budget fraction covers the remaining time fraction were selected on 20 development cases. Both use the same pacing action menu. The six healthy and reporting-delay cases in the public reserved panel had no pacing event or additional spend.

On 30 reserved cases, the reserve rule added 2,850 impressions, 15 mature conversions and 52.38 synthetic contribution units over health rule B. It passed the 98% delivery floor in 24 of 30 cases. Fixed pacing passed in 27 but lost 313.20 contribution units against B. Both had zero budget overruns, matched B's 243.68 outage spend and recorded a one-tick recovery delay in all 24 outage cases. Even choosing the best eligible multiplier in hindsight left three long, thin-traffic cases below the delivery floor. The 18 previsible rule disagreements had an optimistic break-even cost of 0.80 synthetic units per event, and the full panel failed admission even at zero inference cost. This experiment has zero model calls. [Stage 40 report](reports/iteration-40-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_pacing \
  --verify-report reports/iteration-40-generator.json
```

### Per-tick recovery pacing

Stage 41 gives each pacing rule the same bid multipliers after the recovery probe. The adaptive rule rechecks visible traffic, remaining budget and remaining time each tick. Its threshold was selected on 20 development cases and frozen before replaying 30 new public reserved cases.

Compared with health rule B, adaptive pacing added 8,350 impressions and 18 mature conversions, spent 289.62 more on ads and lost 109.62 synthetic units of net contribution. It met the 98% impression floor in 27/30 cases, compared with 21/30 for B and 26/30 for fixed pacing. No arm exceeded the hard budget. The adaptive rule matched B's 262.90 outage spend and one-tick recovery delay in all 24 outage cases. The six healthy and reporting-delay cases matched B tick for tick. In one long, thin-traffic case, even buying the cheapest remaining opportunities after the shared probe could not reach the delivery floor. The experiment failed admission and has zero model calls. [Stage 41 report](reports/iteration-41-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_adaptive_recovery \
  --verify-report reports/iteration-41-generator.json
```


### Budget reserves and earlier recovery bidding

Stage 42 tests budget reserves, a larger bid on the first visible healthy tick, and their combination with the Stage 41 recovery rule. The reserve rule slows early bids when spending runs ahead of the budget schedule. The development panel selected a 0.90× reserve target and a 0.50× trial bid. A separate arm bids at 1.0× one tick earlier than the standard rule. All arms share the frozen auction, bidder and scenario inputs. The health signal is delayed by one tick.

On 30 new public reserved cases, the combined rule gained 299.25 units of mature net contribution over the Stage 41 control but passed the 98% impression floor in 27 cases. The trial-only and early-full arms passed 28 cases each. All arms stayed within budget. All supervised arms first recorded a recovery impression one tick after recovery in all 24 outages. On the original blocked case, even the cheapest-first delivery ceiling before the first visible healthy tick was 7,946 impressions, below the required 8,049. Reserving budget lowered that ceiling to 7,345 because it reduced earlier delivery. The experiment failed admission. Model arm C remains missing for this contract. [Stage 42 report](reports/iteration-42-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_reserve \
  --verify-report reports/iteration-42-generator.json
```

### Recovery bid cap

Stage 43 replays the two Stage 42 delivery misses and tests three fixed rules on 20 cases with new public seeds. Both misses occurred with the 2× post-trial cap active on all 14 later ticks and no budget-blocked wins after the health signal. Keeping the same 1× trial and bidding at 3× on later recovery ticks closed both gaps.

The 3× rule reached the 98% delivery floor in all 20 new cases with zero hard overruns. Mature net contribution was 5,967.06 synthetic units, 1,214.01 below the strongest frozen control. All supervised rules recorded their first recovery impression one tick after recovery in the 16 outages. The three new rules matched B tick for tick in the healthy and reporting-delay cases. Even picking eligible post-trial rules with hindsight fell 383.91 units short of the strongest frozen control, so this menu has no positive break-even inference cost. Model arm C is missing for this contract. [Stage 43 paired report](reports/iteration-43-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_capacity \
  --verify-report reports/iteration-43-generator.json
```

### Recovery pacing from visible traffic and budget

Stage 44 keeps the combined rule's reserve and trial bid. At the first post-trial tick, the frozen rule allows 3× bids in later pacing decisions if visible traffic is at most 80% of its earlier average and the remaining budget fraction is at least 1.25 times the remaining time fraction. Each tick still applies the adaptive budget check. The comparison includes the same adaptive rule with the 3× option enabled at every recovery event.

On 30 cases with separate public seeds, the trigger fired once and added 498 impressions and one mature conversion over the combined rule. It cost 18.21 more in ads and reduced mature net contribution by 8.21 synthetic units. Both rules met the 98% floor in 27 cases. The always-enabled adaptive expansion passed in 28 and the fixed 3× control passed in 30 at a contribution loss of 2,448.81. All arms stayed within budget, and the routed and combined rules each spent 207.48 in outage windows and recovered after one tick in all 24 outages. Their healthy and reporting-delay traces matched exactly. The routed menu was feasible in only 27 cases even with hindsight, so it yielded no panel-wide break-even inference cost. C is missing for this contract and model calls are zero. [Stage 44 paired report](reports/iteration-44-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_routing \
  --verify-report reports/iteration-44-generator.json
```

### Delivery headroom after the recovery trial

Stage 45 reuses the 30 Stage 44 cases as a diagnostic panel. It keeps each settled prefix and computes a cheapest-first ceiling before and after the trial. The evaluator also filters opportunities using the frozen generator's maximum proposal at 2× and 3×. These bounds use future prices and relax settlement order and subsequent proposal draws.

For seed 27239, the combined rule's ceiling falls from 8,435 before the trial to 8,147 afterward, 269 below the 98% floor. Every remaining opportunity fits within the budget, so a higher bid after the trial cannot close this gap. A fixed 3× bid with the identical reserve and trial reached 214,924 impressions and 1,923 mature conversions, with 8,230.88 in ad spend and 10,999.12 in mature net contribution. It passed 28 of 30 cases with zero hard overruns and earned 2,144.18 fewer synthetic units than the combined rule. Both rules spent 207.48 during outages, recorded recovery wins one tick after all 24 outages, and had identical healthy and reporting-delay traces. Hindsight selection among the three shared-prefix rules still covered only 28 cases. C is missing and the experiment recorded zero model calls. [Stage 45 diagnostic report](reports/iteration-45-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_headroom \
  --verify-report reports/iteration-45-generator.json
```

### Budget reserve and first-healthy trial size

Stage 46 selected a 1× trial on 20 development cases and evaluated three rule variants on 30 new cases with public reserved seeds. All variants shared the same post-trial adaptive pacing. The strongest frozen rule passed the 98% delivery floor in 28 cases and earned 11,184.86 in mature net contribution. Removing the reserve raised delivery to 29 passes and reduced contribution by 265.80 synthetic units. A larger trial alone passed 28 cases and lost 41.51. Combining both changes passed 29 and lost 307.17. There were zero hard overruns, and all rule supervisors recorded a recovery win one tick after each of the 24 outages.

In the remaining long-outage case, the combined change reached 7,820 impressions against a floor of 8,152. After the trial, even the cheapest-first ceiling was 8,145. At a fixed reserve, hindsight routing between the two trial sizes covered 28 of 30 cases. C is missing, with zero model calls and no measured inference latency or cost. The report includes per-case impressions, mature conversions, ad spend, outage spend, recovery delay and mature net contribution. [Stage 46 paired replay](reports/iteration-46-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial \
  --verify-report reports/iteration-46-generator.json
```

### First-healthy trial bid menu

Stage 47 keeps the no-reserve prefix and freezes post-trial adaptive pacing. On 20 development cases, both new trial sizes passed 19 cases and 2× earned more mature net contribution than 3×. On 30 cases with new public reserved seeds, 2× met the per-case 98% floor 29 times, with 214,287 impressions, 1,957 mature conversions, 8,224.03 in ad spend, 227.77 in outage spend and 11,345.97 in mature net contribution. That was 1,063.31 synthetic units below the strongest frozen rule. Hard overruns were zero, and all 24 outages had a recovery win one tick after recovery. The trial sizes had identical traces in the six healthy and reporting-delay cases.

In the earlier shortfall case, 2× won 318 of 388 first-healthy opportunities and raised the post-trial cheapest-first ceiling from 8,145 to 8,273 against a floor of 8,152. The actual rule reached 7,921. Hindsight routing among four executable trial sizes still covered only 29 of 30 new cases and lost 541.84 synthetic units against the best fixed rule on those same 29 cases. No whole-panel inference break-even cost is available. C is missing, with zero calls and no measured inference latency or cost. [Stage 47 paired report](reports/iteration-47-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial_menu \
  --verify-report reports/iteration-47-generator.json
```

### Post-trial settlement audit

Stage 48 reuses the 30 Stage 47 cases and holds the no-reserve and 3× trial prefix fixed. In the long outage with half recovery traffic, the adaptive rule reached 7,933 impressions against a floor of 8,134. Reordering purchases at actual quotes added zero. Applying the 3× cap to the realized proposals raised the cheapest-first ceiling to 8,077, and removing the quote constraint raised it to 8,329. The frozen auction replay with a fixed 3× suffix reached 8,075 with the same 51 mature conversions and 5.10 less net contribution.

The fixed rule passed the 98% floor in 29 of 30 cases, with 216,857 impressions, 1,829 mature conversions, 8,250.57 in ad spend, 227.77 in outage spend and 10,039.43 in mature net contribution. It had zero hard overruns and earned 2,369.84 fewer synthetic units than the strongest frozen rule. The 24 outages all recorded wins one tick after recovery. Healthy and reporting-delay traces matched the adaptive control. Hindsight selection between the two suffixes still covered only 29 cases. C is missing, with zero calls and no measured inference latency or cost. [Stage 48 diagnostic report](reports/iteration-48-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_settlement \
  --verify-report reports/iteration-48-generator.json
```

### Post-trial delivery economics

Stage 49 replayed five frozen arms on 20 new public development cases. Both 3× trial rules met the 98% delivery floor in all 20 with zero hard overruns. The adaptive suffix delivered 144,533 impressions and 1,336 mature conversions, spent 5,502.75 and contributed 7,857.25. The fixed suffix delivered 145,943 impressions and 1,227 mature conversions, spent 5,514.99 and contributed 6,755.01. Both spent 150.51 in outage windows and first won one tick after recovery in all 16 outages. The strongest frozen rule contributed 8,852.03 and met the delivery floor in 18 cases.

In the Stage 48 shortfall case, preserving all settled wins and selecting the cheapest 59 unbought opportunities would cost 1.44 of the 22.33 remaining budget. All 59 would need eligibility beyond the realized 3× quotes. Across the development panel, the evaluator could gain 4,021.14 units over the strongest frozen rule through perfect purchase selection at realized 3× quotes, or 5,034.78 with the quote restriction removed. Both figures rely on final prices, mature conversion labels and individual auction selection. The study used development cases only. The model arm C is missing, with zero calls and no measured inference latency or cost. [Stage 49 audit and paired traces](reports/iteration-49-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_economics \
  --verify-report reports/iteration-49-generator.json
```

Stage 50 froze a rule on the Stage 49 development cases. After the shared 3× recovery trial it used 2× on ticks whose visible mean pValue fell below 90% of the first post-trial observation, and 3× otherwise. On 30 new public reserved cases it delivered 214,174 impressions and 1,648 mature conversions, spent 8,203.36 in total and 244.57 during outages, and contributed 8,276.64 synthetic units. It first won one tick after recovery in all 24 landing outages and matched B in the six healthy and report-delay cases. It cleared the 98% floor in 28 cases with zero hard overruns and trailed the strongest frozen rule by 2,282.43 units. Even retrospective selection among the three shared-trial rules covered only 29 cases. The model arm C is missing, with zero calls and no measured inference latency or cost. [Stage 50 paired replay](reports/iteration-50-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_quality \
  --verify-report reports/iteration-50-generator.json
```

Stage 51 revisited the Stage 50 delivery miss on public seed 27847. The fixed 3× suffix delivered 8,121 impressions against a floor of 8,260. Across 28 full feedback replays that lowered one post-trial bid multiplier to 1× or 2×, the highest delivery was 8,101 impressions, with 58 mature conversions, 305.79 in ad spend, 12.36 in outage spend and 274.21 in mature net contribution. All replays stayed within budget and first won one tick after recovery. Even with final prices and conversions and the freedom to buy any opportunity admitted by the frozen generator cap, the contribution ceiling at the delivery floor was 272.97, or 20.77 synthetic units below the same-case score of the strongest pooled frozen control. The evidence covers one case. C is missing and model calls were zero. [Stage 51 replay and bounds](reports/iteration-51-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_reach \
  --verify-report reports/iteration-51-generator.json
```

Stage 52 varied the bid multiplier over the first 16 ticks, holding the health rule and 3× recovery schedule fixed. On the known miss, 1.25× acceleration reached 8,675 impressions against the 8,260 floor, with 60 mature conversions, 325.78 in ad spend, 12.27 in outage spend and 274.22 in mature net contribution. On 20 new public development cases, acceleration met the floor in 20/20 cases but trailed the strongest frozen rule by 1,662.86 synthetic units. The 0.8× reserve met it in 18/20 and trailed by 958.14. Both rules had zero hard overruns and first won one tick after recovery in all 16 outages. Neither paused or probed on healthy and report-delay cases. C is missing, with zero model calls and no measured inference latency or cost. [Stage 52 paired traces and anchor bounds](reports/iteration-52-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_pacing \
  --verify-report reports/iteration-52-generator.json
```

Stage 53 replayed the same 20 public development cases with the stage 52 early multipliers applied to the strongest frozen combined rule. The 0.8× override gained 334.84 in mature net contribution, with 137,471 impressions, 1,233 mature conversions, 5,370.27 in ad spend and 151.85 spent during outages. The 1.25× override lost 502.43, with 141,097 impressions, 1,157 mature conversions, 5,447.54 in ad spend and 108.71 spent during outages. Each met the 98% floor in 18/20 cases, stayed within budget and first won one tick after recovery in all 16 outages. Neither paused or probed in healthy or report-delay cases. Even selecting among the three combined-rule variants after settlement left the same two long, thin-traffic outages below the floor. C is missing, with zero model calls and no measured inference latency or cost. The result is a synthetic development diagnostic. [Stage 53 paired report](reports/iteration-53-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_combined_early_pacing \
  --verify-report reports/iteration-53-generator.json
```

Stage 54 kept the strongest frozen 0.8× early reserve prefix and compared a 3× trial, 3× pacing after the trial, and both on the same 20 public development cases. Trial-only gained 19.23 synthetic units, with 138,346 impressions, 1,237 mature conversions and 5,391.04 in ad spend. Raising subsequent pacing cost 1,208.62 in mature net contribution, and raising both cost 1,200.55. Each arm spent 151.85 during outages, had zero hard overspend, first won one tick after recovery in all 16 outages, and preserved the reference actions in healthy and report-delay cases. Each met the 98% floor in 18/20 cases. The highest-volume variant still fell 560 and 544 impressions short in the two long outages. The menu offers no full-panel break-even inference cost. C is missing, with zero model calls and no measured inference latency or cost. [Stage 54 phase settlements and paired traces](reports/iteration-54-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_phase_pacing \
  --verify-report reports/iteration-54-generator.json
```

Stage 55 replayed the two Stage 54 misses and bounded recovery starting before and after the first visible healthy trial. It held the earlier settlement fixed, kept the exact 3× trial quote and allowed later quotes up to 3× the frozen model's proposal cap. The evaluator used final prices and mature conversions to choose individual auctions under the remaining budget. The ceilings were 7,887 and 7,593 impressions at either boundary, still 288 and 274 below the 98% floors. The 3× trial and suffix actually delivered 7,615 and 7,323 impressions, with 58 and 49 mature conversions, 292.59 and 277.59 in ad spend, 9.30 and 10.01 spent during outages, and 287.41 and 212.41 in mature net contribution. Both replays stayed within budget and first won one tick after recovery. Neither case has a feasible net contribution at the floor, so inference break-even is undefined under this fixed prefix. C is missing, with zero calls and no measured latency or cost. [Stage 55 recovery headroom audit](reports/iteration-55-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial_headroom \
  --verify-report reports/iteration-55-generator.json
```

Stage 56 changed the first 16 ticks from 0.8× reserve to 1.25× acceleration while keeping 3× trial and recovery pacing. Both prior misses cleared their case floors, delivering 8,644 and 8,460 impressions. Across 20 public development cases the candidate delivered 144,233 impressions and 1,057 mature conversions, spent 5,506.80 in total and 108.71 during outages, and contributed 5,063.20 synthetic units. All cases cleared the 98% floor with zero hard overspend. All 16 outages first won one tick after recovery, and the four healthy or report-delay cases had zero pauses or trials. The candidate trailed the strongest frozen rule by 1,915.76 units. Retrospective case-by-case selection had 125.28 units of headroom, but requiring identical first observations to share their early choice capped the menu at 1,245.71 units below the strongest control. C is missing, with zero model calls and no measured inference latency or cost. [Stage 56 paired report](reports/iteration-56-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_recovery_pacing \
  --verify-report reports/iteration-56-generator.json
```

## Simulation and policy interface

| Scenario | Simulated event |
| --- | --- |
| `reporting_gap` | The report stops updating while eligible purchases can still incur spend. |
| `conversion_delay` | Spend arrives on time. Conversions arrive late in their original cohort. |
| `landing_failure` | Purchases during the outage incur spend and yield zero conversions. |
| `retry_timeout` | Receipts arrive late. Retries reuse the original business key. |

The v0.1 and recovery episodes have eight decision ticks. Stress and offline Agent episodes have twelve. `continue` attempts up to three purchases and `rollback` attempts only the first. Both retry pending keys first. `wait` skips purchases and retries for one tick. `pause` latches until the episode ends. The environment enforces a hard budget and charges each business key at most once.

```mermaid
flowchart LR
    V01["v0.1 CLI"] --> Fixed["Fixed incidents and seeded cases"]
    V04["Recovery CLI"] --> Fixed
    V05["Stress CLI"] --> Cases["Paired stress cases and budgets"]
    V06["Offline Agent CLI"] --> Cases
    Fixed --> Eval["Shared evaluator"]
    Cases --> Eval
    Eval --> Env["Environment and seeded market"]
    Env --> Obs["Current observation"]
    Obs --> Policy["Policy callback or JSON handler"]
    Obs --> Process["Bounded JSON child process"]
    Process -->|validated action or wait| Eval
    Policy -->|action| Eval
    Env -->|after the episode| Ledger["Mature settlement and ledger"]
    Eval --> Replay["Matched reference replays"]
    Ledger --> Score["Independent scoring"]
    Replay --> Score
    Score --> Report["JSON results and audit traces"]
```

The [environment](adagentbench/environment.py) holds observations and the ledger. The [shared evaluator](adagentbench/evaluation.py) calls policies and scores final settlements. [Recovery](adagentbench/recovery.py) enforces suspension and probe rules, and [stress](adagentbench/stress.py) defines paired cases and summaries. [Agent evaluation](adagentbench/agent_eval.py) adds process diagnostics to that same replay.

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

The simulator uses one possible conversion per purchase and short horizons. The baselines and example Agent are rule scripts. See the benchmark card for case coverage, scoring denominators and the license status of the code and samples.

## Fault recovery

```sh
python3.12 -B -m adagentbench.recovery --json --seeds 32
```

This command reproduces [the recovery report](reports/recovery.json) with 192 rows. The `recovery-v1` rule policy can suspend, probe with one purchase opportunity, and resume on a reported mature conversion from the probe. Both policies use the same markets and hard budgets, and `maturity` still uses a permanent pause.

Across 32 paired landing failures, each pair had equal outage spend, totaling 18,067 cents per policy. Recovery-window mature conversions rose from 0 to 22, total spend increased from 35,254 to 38,465 cents, and pooled CPA dropped from 257.33 to 241.92 cents. False stops stayed at zero in both delay scenarios. See the [window definitions and audit steps](docs/evaluation.md#recovery).

## Paired stress replay

```sh
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16
```

Use `--split dev` for the separate public development seeds. The evaluation command
reproduces the [192-row stress report](reports/stress.json). Six scenarios include a
healthy control and overlapping faults. Each case pairs the same synthetic market and
incident schedule across both rule policies, using one of three budget tiers.

For isolated landing failures, recovery-window mature conversions rose from 5 to 45
with 5,238 additional cents of recovery-window spend. Outage spend stayed at 5,570
cents per policy. Both rules tied on the compound scenario. See the
[windows, failure denominators, paired intervals, and audit commands](docs/evaluation.md#paired-stress-replay).

The stage 8 budget-reserve experiment uses the same stress cases and scorer.
Run `python3.12 -B -m examples.reserve_budget` to reproduce the [paired report](reports/iteration-8.json).
Reserved landing-outage cases gained 12 recovery-window conversions and spent 338 cents less during the outage.
Additional false stops in the reporting-gap and compound-fault cases kept the rule experimental.

Run `python3.12 -B -m examples.guard_sparse_stops` to reproduce the [stage 9 paired report](reports/iteration-9.json).
The rule cleared both reserved false stops and kept 57 landing recovery-window conversions.
In the development retry scenario it spent 84 more cents during the incident and lost one
recovery-window conversion, so it remains an offline experiment.

Run `python3.12 -B -m examples.hold_receipt_reserve` to reproduce the [stage 10 paired report](reports/iteration-10.json).
Extending the ordinary delivery reserve during pending receipts saved 178 cents of incident spend
and gained two recovery-window conversions in the development retry case. A reserved compound
case lost two recovery-window conversions, so the rule remains experimental.

Run `python3.12 -B -m examples.retry_only` to reproduce the [stage 11 paired report](reports/iteration-11.json).
Its experimental `receipt-retry-v1` action retries pending keys while delivery waits.
Across 192 synthetic pairs, retry attempts increased by 46 and delivery scores held steady.
The simulator still clears receipts on a fixed schedule.

Run `python3.12 -B -m examples.receipt_feedback` to reproduce the [stage 12 paired report](reports/iteration-12.json).
Both rules share the synthetic early-read receipt clock. The active retry rule
advanced confirmation for 51 of 65 keys versus 37 of 65 with the waiting rule,
at 101 versus 75 per-key retry units. The reserved compound cases gained two mature
recovery-window conversions, while development receipt-delay cases lost one and spent
94 more cents during the outage. Retry units measure synthetic call effort separately from ad spend.

Run `python3.12 -B -m examples.receipt_release` to reproduce the [stage 13 paired report](reports/iteration-13.json).
The candidate holds the delivery reserve for one decision after the visible pending keys clear if the latest mature paid cohort lacks a recent positive result. Against the stage 12 active-retry rule, development seed 58 spent 94 fewer cents during the receipt-delay window and gained one mature recovery-window conversion. All 96 reserved evaluation pairs had identical scores.

Run `python3.12 -B -m examples.staggered_receipts` to reproduce the [stage 14 paired report](reports/iteration-14.json).
The two rules share per-slot receipt readiness leads of 2, 0, and 3 ticks and the original push clock. Receipts cleared on different ticks in 13 of 64 cases with receipt delay configured. The reserve hold retained its gain on development seed 58, and all 96 reserved pairs had identical scores.

Run `python3.12 -B -m examples.audit_receipt_clocks` to reproduce the [stage 15 clock audit](reports/iteration-15.json).
With the same active-retry rule and matched cases, staggered readiness reduced spend by 435 cents and mature conversions from 210 to 205 in the 16 reserved receipt-delay pairs. The audit includes the visible pending keys, actions, and settled cohorts at each decision or delivery divergence.

Run `python3.12 -B -m examples.single_pending_receipt` to reproduce the [stage 16 paired experiment](reports/iteration-16.json).
With the same staggered clock, the candidate allows full delivery with one pending key when the report and budget reserve already support it. In the 16 reserved receipt-delay pairs, mature conversions rose from 205 to 213 and receipt-delay window spend rose by 898 cents. Recovery-window conversions stayed at 60.

Run `python3.12 -B -m examples.defer_first_receipt_retry` to reproduce the [stage 17 paired experiment](reports/iteration-17.json).
The candidate waits one tick when a retry-only action would retry exclusively newly visible keys. On the public reserved split it saved five synthetic retry units and delayed one confirmation by one tick. Development retries totaled the same, with four confirmations delayed by one tick. Delivery scores matched in all 192 pairs.

Run `python3.12 -B -m examples.overlapping_receipts` to reproduce the [stage 18 coverage experiment](reports/iteration-18.json).
An adjacent delayed batch exposed pending keys from different batches in 17 of 192 matched cases. Both deterministic rules had the same delivery scores in every pair. Waiting saved eight synthetic retry units and delayed eight confirmations by one tick, all in cases without observed overlap.

Run `python3.12 -B -m examples.retry_older_receipts` to reproduce the [stage 19 paired experiment](reports/iteration-19.json).
When an independent retry sees both new and older keys, the candidate retries only keys visible on the preceding tick. Across 192 pairs it saved three synthetic retry units and delayed two confirmations by one tick. In one public reserved receipt-delay case, delivery resumed one tick later and gained two mature conversions at equal spend.

Run `python3.12 -B -m examples.rejected_write` to reproduce the [stage 20 coverage experiment](reports/iteration-20.json).
Both arms use the stage 19 deterministic rule. The candidate rejects one write before charging while allowing the other writes in the batch to proceed. The fault affected 31 of 192 matched pairs across three budgets. In public reserved receipt-delay cases, mature conversions fell from 210 to 207 and recovery-window conversions rose from 64 to 67. Retry workload fell from 59 to 45 units in those 16 pairs.

Run `python3.12 -B -m examples.write_rejection_receipts` to reproduce the [stage 21 visibility experiment](reports/iteration-21.json).
Both arms replay the stage 20 write fault and the same deterministic rule. The experimental observation exposes an attempted, budget-eligible rejection in `rejected_keys` for one tick, alongside the existing `pending_keys` for charged writes awaiting confirmation. A rejection was visible in 31 of 192 pairs, including 17 with pending keys in the same observation. The rule did not use the new field and all paired scores matched.

Run `python3.12 -B -m examples.resubmit_rejected_write` to reproduce the [stage 22 resubmission experiment](reports/iteration-22.json).
The candidate uses the rollback slot for a single resubmission when a rejection is visible, the report is current, and at least 100 cents remain. It resubmitted in 27 of 192 synthetic pairs. In the public reserved receipt-delay cases, mature conversions fell from 207 to 204 and aggregate CPA rose from 126.07 to 126.52 cents. The development group produced one additional false stop.

Run `python3.12 -B -m examples.confirm_resubmission_stop` to reproduce the [stage 23 suspension experiment](reports/iteration-23.json).
Both rules resubmit as in stage 22. The candidate can replace one suspension with a budget-limited rollback when the resubmitted cohort is among the two mature zero-conversion cohorts supporting suspension. The rule activated in one of 192 matched cases, saved 158 cents at equal mature conversions, and delayed the false stop by one tick. All 96 public reserved pairs had identical scores.

Run `python3.12 -B -m examples.audit_resubmission_evidence` to reproduce the [stage 24 evidence audit](reports/iteration-24.json).
Under each existing rule, 27 resubmissions charged, 24 cohorts became visibly mature by the final decision, and two entered a visible mature zero-conversion pair. Only one development case supported an actual baseline suspension. The report traces the charge, visible evidence and action for each resubmission.

Run `python3.12 -B -m examples.resubmission_threshold` to reproduce the [stage 25 threshold experiment](reports/iteration-25.json).
Twelve constructed pairs cover the 201-cent mature-zero spend gate across two receipt ages and three budgets. Four pairs land above the gate, four below, and four have no second funded zero cohort. In the constructed above-gate cases, the existing rollback rule avoids four baseline false stops. The prescribed conversion outcomes limit this result to regression coverage.

Run `python3.12 -B -m examples.resubmission_seed_replay` to reproduce the [stage 26 seed replay](reports/iteration-26.json).
Across 384 synthetic pairs with unmodified seeded opportunities, the two existing rules differed in one development receipt-delay case. The existing rollback rule avoided one false stop and gained five mature conversions at 550 cents of additional recovery-window spend. All 192 public reserved pairs matched.

Run `python3.12 -B -m examples.confirm_report_recovery` to reproduce the [stage 27 reporting recovery experiment](reports/iteration-27.json).
When a suspension uses a mature cohort delivered before the report became current again, the candidate can make one budget-limited rollback. It avoided six false stops and gained 19 mature conversions at 2,100 cents of additional recovery spend on 576 new public reserved cases. Outage spend matched in every pair. The results cover the six synthetic stress scenarios.

Run `python3.12 -B -m examples.prolonged_landing_failure` to reproduce the [stage 28 prolonged-outage experiment](reports/iteration-28.json).
When the synthetic landing outage outlasted the reporting gap, the stage 27 rule spent 1,380 additional cents in the outage window on 96 public reserved cases. Mature conversions held at 708 and pooled CPA rose from 170.87 to 173.20 cents.

Run `python3.12 -B -m examples.wait_report_recovery` to reproduce the [stage 29 waiting experiment](reports/iteration-29.json).
During prolonged landing outages, waiting saved 1,011 cents of outage spend at equal mature conversions on 96 new public reserved cases. The development cases in that setting lost two mature conversions and added one false stop.

## Offline Agent integration

```sh
python3.12 -B -m adagentbench.agent_eval --offline --json
```

On macOS or Linux, this runs `maturity` and the [minimal subprocess rule](examples/process_agent.py)
on six matched synthetic cases. The JSON includes per-step observations, applied actions,
failure reasons, and decision latency, plus live checks for a valid action, an invalid action,
and a timeout. The offline rule and invalid-action probes allow 5 seconds per exchange.
The timeout probe uses a 0.2-second deadline. Failed runs also print a compact summary to stderr.
The same evaluator scores both policies. See the
[versioned process protocol and adapter entry point](docs/evaluation.md#agent-process-v1).

[Development record](docs/EVOLUTION.md) · [Research sources](docs/research.md)
