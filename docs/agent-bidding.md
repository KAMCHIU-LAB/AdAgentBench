# Industry Agent bidding and AdAgentBench

[简体中文](agent-bidding.zh-CN.md) · [Project overview](../README.md) · [Evaluation and audit protocol](evaluation.md)

This note separates approaches often grouped under “end-to-end Agent bidding,” summarizes published online and offline evidence, and places AdAgentBench's current evidence in that landscape.

## Three meanings of “end to end”

| Term | What it means |
| --- | --- |
| Online closed loop | Advertiser goals and budgets enter a system, the system adjusts and runs delivery, and settlements feed later decisions. The loop can span multiple modules. |
| End-to-end bidding policy | A trained policy maps per-step state to bid parameters or generates a bidding trajectory. Separate safety constraints and auction services can still execute it. |
| Joint reward training | Whole-episode or trajectory outcomes train planning and execution policies, so strategy selection and downstream execution both receive reward feedback. Training may use live traffic or offline replay. |

A production system that combines models, controllers, tool calls and feedback does not by itself establish an algorithmic gain from an Agent. The testable claim is whether its higher-level decisions improve delivery under the same bidder, visible information and business constraints.

## HOBA's online hierarchy

HOBA reports a phased A/B test on an online advertising platform. Its paper describes three decision timescales. An LLM reviews hourly campaign aggregates and similar historical experience, then proposes bid bounds, target CPA, pacing and risk settings. Every two minutes, SARSA selects among pre-validated PID, MPC, Decision Transformer, IQL and CQL experts using recent value, cost, pacing and switching costs. The selected low-level policy generates each auction bid under clipping constraints. Actual spend and conversion outcomes feed the tactical learner and the next strategic review.

```mermaid
flowchart LR
    Goal[Advertiser goal and budget] --> State[Aggregated campaign state and history]
    State --> Planner[Hourly LLM planner]
    Planner --> Bounds[Bid bounds and pacing constraints]
    Bounds --> Selector[Two-minute SARSA expert selector]
    Selector --> Experts[PID / MPC / DT / IQL / CQL]
    Experts --> Guard[Clipping and budget constraints]
    Guard --> Bid[Per-auction bid and auction]
    Bid --> Settle[Spend, wins and mature-conversion settlement]
    Settle --> Selector
    Settle --> State
```

The paper compares HOBA with the incumbent production system, a Decision Transformer with rule-based tuning. In the reported A/B across 4,982 campaigns, target CPA achievement moved from **90.0% to 93.2%**, budget completion from **94.2% to 97.8%**, conversion value from **$18.50M to $20.00M**, and conversion value divided by ad spend from **2.15 to 2.22**. These are online results for the full system. In AuctionNet offline ablations, removing SARSA selection reduced the score by 10.7%, and replacing the LLM with rules reduced it by 6.8%. The ablations provide component-level evidence, while the online gain belongs to the full system. [HOBA paper and online A/B](https://arxiv.org/html/2607.24779v1)

## Research that trains the planner and bidder together

AIGB-R1 trains a hierarchical policy with a high-level LLM planner and a low-level Decision Transformer executor. The planner proposes a structured strategy prompt. The executor adjusts bidding parameters at each step from that prompt, current state and recent trajectory. Training samples multiple trajectories for each strategy prompt. Average reward differences across prompts evaluate the planner, while reward differences among trajectories under the same prompt evaluate the executor. This separates credit for strategy choice from credit for execution.

The reported AIGB-R1 results use AuctionNet and its sparse variant. Its AuctionNet score is **385 ± 3.61**, compared with **376** for the strongest listed baseline, GAVE. The paper reports replay results and does not present a corresponding production online A/B. These numbers support offline policy performance, not an equal-sized gain in live advertising returns. [AIGB-R1 method and replay results](https://arxiv.org/html/2607.17281v1)

## Relationship to conventional models and inference systems

Conventional production systems already predict conversion value at auction time, enforce budget constraints and adjust bids with PID, MPC or learned policies. An Agent usually adds a slower decision layer that can change the bidding policy, risk level, bid range or pacing for a period. The underlying model may continue to generate each auction bid.

Model calls and state tracking can take over repetitive monitoring and manual tuning from campaign operators. Algorithmic contribution depends on whether the control policy produces stable gains over existing feedback controllers. When a system connects an existing bidder to tools and workflows, its gains may instead come from automation, auditability and operating efficiency.

## AdAgentBench implementation and evidence

Both model studies freeze the `generator_feedback` bidder and use identical opportunity tapes for each paired comparison. In the supervision study, the model observes the same causal telemetry as the rule and chooses `pause`, `probe` or `resume`. In the separate configuration study, a model can choose the fraction of expected pending conversions to include in the bidding feedback after a shared 12-tick warm-up. [Supervisor implementation](../examples/generator_supervision.py) · [Configuration experiment](../examples/generator_feedback_panel.py)

### Tunable settings in the local generator

The generator conditions eight proposals per tick on time remaining, budget remaining, target CPA, initial budget and current mean pCVR. The `generator_feedback` policy chooses a proposal against a feedback target. Its `feedback_fraction` accepts values from 0 to 1 and adds a fraction of pending expected conversions to observed conversions. The supervision study holds this at 0. The configuration experiment compares 0, 0.25, 0.5 and 1 after warm-up. The separate `generator_marginal` policy also uses a response curve, CPA guard and per-tick budget allowance. The authorized local checkout provides both policies and weights.

### Measured contribution

The competition-log replay covers 36 campaigns and 17,999,184 opportunities. The original expected-conversion and CPA-penalty scores are 12,225.48 for `generator_feedback` and 11,672.33 for `pacing`. Use this report to confirm the original bidder and scoring. [Competition replay](../reports/generator-public-replay.json)

In 48 held-out synthetic configuration cases, the telemetry rule improves net contribution by 185.24 units over the unchanged bidder. GPT‑6.2 Sol chooses the same setting as that rule on the three routed calls and adds 0.00 units before inference cost. An outcome-informed choice among the four available settings shows at most 38.65 units of headroom over the rule under the frozen delivery gate. [Configuration result](../reports/generator-feedback-agent.json) · [Configuration panel](../reports/generator-feedback-panel.json)

The healthy and landing-outage simulations independently test whether a model adds value through pause, probing and recovery. They settle mature conversions, refunds, direct costs and spend, and enforce 98% of each control's impressions per case. The model evidence supplies the actual actions and latency. Pricing depends on a separate conversion from inference cost to synthetic auction units. [Supervision result](../reports/generator-live-agent.json) · [Model evidence](../reports/generator-live-agent-evidence.json)

### Why the Agent starts with a narrow action set

The original benchmark asks how to react when declining reports could reflect either delayed feedback or a real landing-page failure. The per-tick supervisor therefore chooses whether to apply a fixed multiplier of 0 (pause), 0.25 (probe), or 1 (resume) to the base bid coefficient. Campaign budget and target CPA are visible inputs. The separate configuration trial allows a one-time choice of pending-conversion feedback weight. Changes to reserves, bid caps and intraday pacing in stages 40–57 are rule experiments.

Across the two per-tick scenarios, the LLM makes 96 decisions. It earns 25.03 more synthetic units than the health rule during the outage scenario and 50.00 less in the healthy scenario, for a net difference of −24.97 before inference cost. It retains 94.18% of the original bidder's impressions in the outage case against a 98% floor. In the 48-case configuration panel, the telemetry rule adds 185.24 units. The three routed model decisions all choose the rule's 0.5 weight and add 0.00 units over it. Across all 48 cases, applying a fixed 0.5 weight loses 253.78 units versus the default of 0, illustrating why the operating context matters. [Per-tick report](../reports/generator-live-agent.json) · [Configuration panel](../reports/generator-feedback-panel.json) · [Configuration model result](../reports/generator-feedback-agent.json)

### Why intervention changes the bidding trajectory

The frozen generator samples a per-tick distribution of bid coefficients conditioned on the visible state. A feedback-weight change can select a different coefficient from the candidates. Pause, probe or resume changes the effective coefficient after selection. Both interventions can change which impressions are won, how much is spent, which conversions come back and what state the bidder sees next. In the outage replay, the rule and model both receive a proposed coefficient of about 1.2872 at tick 17. The rule pauses and the model probes. At tick 18, their balances and proposed coefficients already differ. This demonstrates a changed state trajectory. It leaves the prediction accuracy under those interventions open. [Supervisor trace](../reports/generator-live-agent.json)

To test a low-frequency operating Agent, record each effective configuration alongside health telemetry, the proposed coefficient, the actual bid and the subsequent ledger. A predictor can then estimate spend, wins and mature value conditional on a candidate configuration. Same-prefix replays with different allowed settings can test this prediction under controlled interventions. On separate markets, compare the old state-only predictor with the configuration-aware predictor, and compare the Agent with a rule using the same inputs, permissions, bidder and budget constraints. Score delivery, mature net contribution and inference cost together. This is a proposed experiment.

### What recent papers support

- Pinterest's October 2026 RLBP updates campaign-specific PID parameters daily while the existing PID controller handles faster bidding. Its seven-day A/B reports a 0.25% effective CPC reduction with approximately unchanged revenue, evidence that a slow parameter selector can be evaluated independently on top of an established controller. [RLBP](https://arxiv.org/html/2610.33248v1)
- GRM learns how different bid multipliers affect future spend and value. The December 2026 ADAGE paper also evaluates environment models that take the next bid as input and predict cost, reward and win count. Those are useful prediction targets for evaluating how an upstream decision changes a trajectory. [GRM](https://arxiv.org/html/2605.27811v1) · [ADAGE](https://arxiv.org/html/2612.10949v1)
- Together with HOBA and AIGB-R1, these papers motivate a slower planning interface and separate prediction and policy checks. AdAgentBench currently provides a reproducible engineering evaluation loop for fault supervision and a single configuration choice. Its results support an admission decision for those tested cases. Joint planner–executor training, multi-parameter Agent uplift and live advertising performance remain open.


## References

- HOBA, hierarchical online Agent bidding and reported production A/B results. [Paper](https://arxiv.org/abs/2607.24779)
- AIGB-R1, joint planner and executor optimization with public AuctionNet replay results. [Paper](https://arxiv.org/abs/2607.17281)
- Google Smart Bidding, per-auction optimization for conversions and conversion value. [Official documentation](https://support.google.com/google-ads/answer/7065882)
