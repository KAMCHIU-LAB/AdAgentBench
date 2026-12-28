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

The current generative-bidding comparison freezes the existing `generator_feedback` bidder. At each step, a supervisor receives the same visible state and chooses `pause`, `probe` or `resume`, changing how the generative policy executes. Rule-supervised arm B runs in the replay. The Python and bounded JSON-process adapters for local-model arm C exist, but the report contains no actual model inference. Its gain over the rule arm is therefore unknown. [Supervisor implementation](../examples/generator_supervision.py) · [Evaluation report](../reports/generator-supervision.json)

### Tunable settings in the local generator

The underlying bidder does have parameters worth testing, but the current supervisor does not expose them to an Agent. Its generator conditions proposals on time remaining, budget remaining, target CPA, initial budget and current mean pCVR. The policy bank draws eight candidates per step and selects against a feedback target. Frozen policy names include `generator_feedback` and `generator_marginal`. `feedback_fraction` accepts 0–1 and adds that fraction of pending expected conversions to observed value; the current `generator_feedback` comparison fixes it at **0.0**. The marginal policy additionally uses response curves, a CPA guard and a per-step budget allowance. These settings are implemented in `candidate_policies.py`, `policy.py` and `controller.py` in an authorized local generator checkout; that upstream checkout and its weights are not included in this public repository.

The current Agent contract only multiplies the ratio from that fixed generator by `pause=0`, `probe=0.25` or `resume=1`. It can control pause, probing and recovery from state, but cannot switch policies, change `feedback_fraction`, change the candidate count or tune the feedback target. The existing A/B therefore tests outer delivery control; it does not test whether an Agent can find better operating settings for each campaign.

### Finding good settings for each campaign

There is no universal optimum independent of the objective and market. Define the objective first—for example, maximize mature net contribution while keeping impressions at least 98% of control, respecting budget and controlling target CPA. Then compare candidate settings on paired opportunities, budgets and seeds, stratify by campaign type and state, and separate development from held-out evaluation. Let delayed conversions mature before settlement, and include revenue, refunds, direct costs, ad spend and Agent-call costs. A selected setting is best only within its stated scope.

Historical delivery trajectories provide the generator's starting policy and priors, so prior experience is partly encoded in the model and feedback rules. It is not the only way to choose settings. AdAgentBench has not yet run this configuration search, so its current A/B report cannot identify optimal settings for each campaign. The next experiment needs the Agent to propose from a bounded configuration set and an independent paired replay to score it; use development cases for tuning and untouched held-out cases for the final claim.

| Evidence available | Result and limit |
| --- | --- |
| Public competition-log replay of the frozen generator | 36 campaigns and 17,999,184 opportunities. `generator_feedback` scores 12,225.48 and `pacing` scores 11,672.33 under the original metric. This expected-conversion and CPA-penalty score checks the frozen baseline. It has no Agent comparison or realized net profit. |
| One matched synthetic healthy and landing-outage panel | In the healthy panel, original bidder A and rule supervisor B match exactly. In the outage panel, A gets 8,327 impressions and 47 mature conversions at 328.43 synthetic units of spend. B gets 7,723 impressions and 65 mature conversions at 300.89 units. B reduces outage spend and delivers about 7.3% fewer impressions than A. This illustrates the rule's behavior in one fixed synthetic market and does not predict live model-Agent gains. |
| Model Agent arm C | No actual model inference is recorded. Model supervision has not been compared with rule supervision for returns, latency or inference cost. |

Once a real model arm is available, compare original bidder A, rule supervisor B and model supervisor C on the same frozen bidder and paired markets. Use mature settlement to compare net contribution, CPA, impressions and recovery, including model-call cost and latency. To test configuration search, separately widen the action contract so all arms use the same bounded configuration set and log each setting change with its evidence. Do not present results from outer pause and recovery control as configuration-optimization gains.

## References

- HOBA, hierarchical online Agent bidding and reported production A/B results. [Paper](https://arxiv.org/abs/2607.24779)
- AIGB-R1, joint planner and executor optimization with public AuctionNet replay results. [Paper](https://arxiv.org/abs/2607.17281)
- Google Smart Bidding, per-auction optimization for conversions and conversion value. [Official documentation](https://support.google.com/google-ads/answer/7065882)
