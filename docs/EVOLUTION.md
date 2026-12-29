# AdAgentBench development record

[简体中文](演进记录.md) · [Project overview](../README.md)

## End of continuous iteration · 2026-12-29

Continuous iteration ended after Stage 75 passed acceptance and before Stage 76 completed it. This archive combines the verified checkpoints with the published engineering notes and retains the Stage 76 code, test and report as draft evidence.

Prior acceptance for Stage 75 recorded 166 tests. [Stage 75 audit](../reports/iteration-75-generator.json) · [Stage 76 draft report](../reports/iteration-76-generator.json)

## Stage 75 · Visible-history routing audit · 2026-12-29

Stage 74’s 326.43-unit hindsight gain used final outcomes to select the opening path. Enforcing one action per shared pre-decision history across the archived menu reduced maximum gate coverage to 17 of 20, leaving zero admissible inference headroom. [Routing audit](../reports/iteration-75-generator.json)

## Stage 74 · First-resume bid boost · 2026-12-29

Stage 73’s fixed early pacing left one long outage 43 impressions short. A single 3× resume bid cleared that floor, while both event boosts lost pooled contribution against the strongest frozen rule and the fixed-prefix menu still missed four per-case gates. [Paired replay](../reports/iteration-74-generator.json)

## Stage 73 · Early budget pacing · 2026-12-29

Stage 72 left both long, half-traffic outages above their delivery floors in its relaxed ceiling calculation. Replaying fixed acceleration and a settled-budget clock closed one delivery gap and reduced the other to 43 impressions, while the budget clock gained 109.53 in pooled contribution and missed the joint gate. [Paired replay](../reports/iteration-73-generator.json)

## Stage 72 · Ordered auction settlement bound · 2026-12-29

Stage 71 allowed individual hindsight purchases within each tick. Requiring one quote and preserving auction order through the first budget clip tightened all 20 delivery ceilings, while the two long, half-traffic outages remained above their floors in the relaxed calculation. [Ordered bound and paired scores](../reports/iteration-72-generator.json)

## Stage 71 · Whole-episode traffic and budget bounds · 2026-12-29

The three-tick menu left two long outages below the 98% delivery floor. Whole-episode fixed-price bounds kept the health pauses and put both cases above their floors, with ceilings of 10,331 and 10,372 impressions under hindsight purchasing. [Bound and paired controls](../reports/iteration-71-generator.json)

## Stage 70 · Multi-tick early pacing · 2026-12-29

Stage 69 left two long, half-traffic outages below the delivery floor. Replaying three early bid decisions reduced the gaps to 1,492 and 701 impressions, while shared pre-action observations limited routing to 17 of 20 cases under the per-case gates. [Paired replay and routing bound](../reports/iteration-70-generator.json)

## Stage 69 · Early bid increase and first resume · 2026-12-29

Two long, half-traffic outages still missed the delivery floor after a single early bid increase. Crossing the tick-4 increase with a first-resume boost isolated the combined effect and found 18 of 20 cases met the delivery floor, with 133.65 less net contribution than the strongest frozen rule. [Paired replay and routing bound](../reports/iteration-69-generator.json)

## Stage 68 · One early bid increase · 2026-12-29

Two long outages remained below the delivery floor even with relaxed purchases from before the recovery trial. A five-checkpoint replay isolated single-tick early increases and found that the best pooled gain, 180.48 synthetic units at tick 4, still left two delivery misses and reduced net contribution in both healthy cases. [Paired replay and routing bound](../reports/iteration-68-generator.json)

## Stage 67 · Trial size before recovery · 2026-12-29

Stage 66 found two delivery gaps that the post-trial quote envelope could not close. Moving the bound before trial settlement left both gaps unchanged, and a paired replay of the lighter trial reduced delivery and pooled contribution. [Trial replay and bounds](../reports/iteration-67-generator.json)

## Stage 66 · Recovery after the strongest rule's trial · 2026-12-29

Stage 65 cleared delivery on the early-acceleration path while losing pooled contribution. Holding the stronger rule's trial ledger fixed, the first-resume boost still passed only 17 of 20 floors and lost 237.62 synthetic units, with two long outages beyond even the relaxed post-trial quote envelope. [Paired replay and bounds](../reports/iteration-66-generator.json)

## Stage 65 · First-resume boost · 2026-12-29

Immediate early acceleration left one case 43 impressions short with adaptive recovery. A single 3× first-resume boost closed the gap and cleared 20 of 20 delivery floors on the reused development panel, but the joint gate still failed with net contribution 1,056.26 synthetic units below the strongest frozen rule. [Paired replay and bounds](../reports/iteration-65-generator.json)

## Stage 64 · Visible history and early acceleration · 2026-12-29

Stage 63 met delivery with an immediate 1.5× multiplier and fixed recovery, but its pooled net lagged the strongest rule. Stage 64 replayed two switch times with adaptive recovery and found that even a menu including Stage 63 fell 639.37 synthetic units short when cases with identical visible histories had to share a decision. [Paired replay and routing bounds](../reports/iteration-64-generator.json)

## Stage 63 · Higher early bid multiplier · 2026-12-29

The Stage 62 miss still needed 328 impressions under the from-trial bound, so Stage 63 increased only the first 16 ticks' multiplier and kept the health and recovery rules fixed. The replay cleared 20 of 20 delivery floors, yet mature net trailed the strongest frozen rule by 1,717.27 synthetic units, so further work depends on whether visible signals can route the higher multiplier selectively. [Paired replay and bounds](../reports/iteration-63-generator.json)

## Stage 62 · Acceleration before the recovery trial · 2026-12-29

The Stage 61 bounds left seed 28001 short by 813 impressions after trial settlement, so Stage 62 moved acceleration from tick 8 to tick 0 and held the recovery schedule fixed. The rule met delivery in 19 of 20 cases, trailed the strongest frozen rule by 1,812.11 units, and still left seed 28001 short by 328 impressions under the from-trial purchase bound. [Paired replay and bounds](../reports/iteration-62-generator.json)

## Stage 61 · Delivery headroom after the low-flow trial · 2026-12-29

Two Stage 60 cases missed the delivery floor despite a settled recovery trial. Holding that trial fixed and relaxing purchases within the 3× proposal envelope still left seed 28001 short by 813 impressions, so the next useful boundary to test is before trial settlement. [Replayed bounds](../reports/iteration-61-generator.json)

## Stage 60 · Short recovery boost in low traffic · 2026-12-29

Stage 59 showed that a single boost could not close either delivery gap, so Stage 60 froze a two-tick rule driven by visible traffic and ran it on new development seeds. It added 172 impressions over the shared-prefix adaptive rule, cleared delivery in 18 of 20 cases and trailed the strongest frozen rule by 725.29 synthetic contribution units. [Paired replay](../reports/iteration-60-generator.json)

## Stage 59 · Single-tick recovery boost · 2026-12-29

The Stage 58 adaptive suffix missed delivery in two long, thin-traffic outages, so Stage 59 held the settled trial fixed and replayed a 3× boost at each remaining tick. All 28 boosts fell short of delivery, while the fixed 3× suffix cleared both floors at a pooled contribution loss of 47.78 synthetic units and the hindsight purchase ceiling was +44.92. [Replays and bounds](../reports/iteration-59-generator.json)


## Stage 58 · Recovery pacing at a visible event · 2026-12-29

The best Stage 57 switch cleared delivery at a contribution loss, so Stage 58 held that prefix and trial fixed and tested the frozen adaptive recovery rule. It recovered 931.58 synthetic units relative to fixed pacing but missed two delivery floors, and the post-trial routing ceiling remained 957.91 units below the strongest frozen control. [Paired replay](../reports/iteration-58-generator.json)

## Stage 57 · Delayed acceleration · 2026-12-29

Stage 56 met delivery at a contribution loss, so Stage 57 tested whether reserving longer revealed a better time to accelerate. Two delayed switches met every delivery floor, and even the menu ceiling under shared choices for identical visible histories fell 1,160.04 synthetic units below the strongest frozen control. [Paired replay](../reports/iteration-57-generator.json)

## Stage 57 · Delayed acceleration and engineering scope · 2026-12-29

Earlier acceleration closed delivery gaps on the development panel, but it was unclear whether waiting for additional visible history could preserve mature net contribution. Four delayed switches and a shared-history decision bound made that trade-off reproducible, and the project notes record the configuration-aware prediction and paired policy tests needed for a broader operating Agent.

[Reproducible report](../reports/iteration-57-generator.json) · [Design and evidence](agent-bidding.md)

## Stage 56 · Early acceleration and recovery · 2026-12-29

The Stage 55 recovery ceiling left two cases below the delivery floor, so Stage 56 held 3× recovery pacing fixed and accelerated the first 16 ticks. The candidate covered 20/20 cases and lost 1,915.76 units against the strongest frozen rule, while the menu ceiling under a common choice for identical first observations lost 1,245.71. [Paired replay](../reports/iteration-56-generator.json)

## Stage 55 · Recovery headroom at the visible trial · 2026-12-29

The two Stage 54 misses persisted even after relaxing selection and order at the first visible healthy trial and capping later quotes at 3× the frozen proposal cap. The 98% floors still exceeded both ceilings by 288 and 274 impressions, leaving no feasible net or inference break-even under the fixed prefix. [Reproducible audit](../reports/iteration-55-generator.json)

## Stage 54 · Trial and subsequent recovery pacing · 2026-12-29

Stage 53 left two long outages below the delivery floor, so the trial and later pacing changes were isolated under the strongest frozen early reserve rule. Trial-only added 19.23 units of mature net contribution, while all four arms met the delivery floor in 18 of 20 cases and the two accelerated suffixes reduced contribution. [Paired replay](../reports/iteration-54-generator.json)

## Stage 53 · Early pacing on the frozen combined rule · 2026-12-29

Stage 52 restored delivery with acceleration and a 3× recovery schedule at a contribution cost, so the same early multipliers were replayed under the strongest frozen combined rule. The 0.8× override gained 334.84 synthetic units, with both variants missing the same two long-outage delivery floors and failing the joint gate. [Paired replay](../reports/iteration-53-generator.json)

## Stage 52 · Early pacing before recovery · 2026-12-29

The frozen trial and suffix left a long-outage case below the delivery floor, so the replay held the recovery schedule fixed and varied the first 16 bid multipliers. Early acceleration closed the known miss and passed delivery on 20 of 20 new development cases, with mature net contribution 1,662.86 synthetic units below the strongest frozen rule. [Paired replay](../reports/iteration-52-generator.json)

## Stage 51 · Delivery reach at the frozen bid cap · 2026-12-29

The Stage 50 fixed suffix fell 139 impressions short in a long outage with thin recovery traffic. Single-tick reductions failed to close the gap, and the frozen-cap relaxation gave an at-floor contribution ceiling 20.77 synthetic units below the same-case score of the strongest pooled control. [Replay and bounds](../reports/iteration-51-generator.json)

## Stage 50 · Visible value after the recovery trial · 2026-12-29

Stage 49's best-case recovery economics used final prices and conversion labels, so this round froze a rule using only bidding-time mean pValue. The rule met the delivery floor in 28 of 30 new public reserved cases and contributed 2,282.43 fewer synthetic units than the strongest frozen rule with zero hard overruns. [Paired replay](../reports/iteration-50-generator.json)

## Stage 49 · Cost of closing the recovery delivery gap · 2026-12-29

The Stage 48 miss needed at least 59 purchases outside the realized 3× quotes, with a hindsight minimum of 1.44 units to add them while preserving settled wins. Both frozen 3× rules met delivery on 20 new development cases and trailed the strongest control on net contribution, so the audit confines the remaining opportunity to bounds with final price and conversion knowledge. [Paired replay and economic bounds](../reports/iteration-49-generator.json)

## Stage 48 · Recovery quotes and settlement order · 2026-12-29

Stage 47 left a 201-impression miss after the 3× recovery trial, despite budget remaining. The quote audit found zero recovery losses from budget order in that case, and a same-cap fixed rule regained 142 impressions while losing 2,369.84 units against the strongest control across the reused panel. [Diagnostic replay](../reports/iteration-48-generator.json)

## Stage 47 · First-healthy trial bid menu · 2026-12-29

Stage 46 left a shortfall even at the post-trial delivery ceiling, so Stage 47 tested larger trials with the same no-reserve prefix and adaptive suffix. A 2× trial removed the earlier ceiling deficit, but the frozen rule passed 29 of 30 new cases and earned 1,063.31 fewer synthetic units than the strongest control. [Paired replay](../reports/iteration-47-generator.json)

## Stage 46 · Budget reserve and first-healthy trial size · 2026-12-29

Stage 45 exposed a delivery limit after a fixed recovery trial, so Stage 46 separated reserve and trial size while freezing the later pacing rule. On 30 new reserved cases, removing the reserve raised delivery passes from 28 to 29 and cost 265.80 in mature net contribution, while combining it with a larger trial still left one case below the floor even under a cheapest-first bound. [Paired replay](../reports/iteration-46-generator.json)

## Stage 45 · Delivery headroom after the recovery trial · 2026-12-29

Stage 44 left three delivery misses, so Stage 45 measured the effect of the settled reserve and trial and replayed a fixed 3× bid from the same recovery observation. One case was already 269 impressions below the floor even with all remaining traffic, and the fixed rule passed 28 of 30 cases while losing 2,144.18 in mature net contribution against the combined rule. [Diagnostic replay](../reports/iteration-45-generator.json)

## Stage 44 · Recovery pacing trigger · 2026-12-29

A fixed 3× recovery bid met the delivery floor at a substantial contribution loss. A trigger frozen on development cases preserved the combined rule's pre-trial behavior, but on 30 reserved cases it matched the rule's 27 delivery passes and lost 8.21 in mature net contribution. [Paired experiment](../reports/iteration-44-generator.json)

## Stage 43 · Recovery bid cap · 2026-12-29

Two long, thin-traffic cases fell below the delivery floor with every post-trial tick already at the 2× cap and budget still available. Keeping the trial fixed and replaying a 3× recovery bid cleared the delivery gate in 20 of 20 new cases with zero hard overruns, but lost 1,214.01 units of mature net contribution against the strongest frozen rule. [Paired experiment](../reports/iteration-43-generator.json)

## Stage 42 · Budget reserves and earlier recovery bidding · 2026-12-29

The previous probe left a long, thin-traffic outage below the delivery floor even under relaxed purchasing. The reserve and trial-bid ablations showed that earlier bidding raised the post-probe ceiling on the blocked case, while the combined rule lifted reserved-panel contribution by 299.25 units over adaptive pacing and met the delivery floor in 27 of 30 cases. [Paired experiment](../reports/iteration-42-generator.json)

## Stage 41 · Per-tick recovery pacing · 2026-12-29

One-time pacing left long, thin-traffic recovery cases below the delivery floor, so a traffic-adjusted budget rule was frozen on development seeds and replayed with the same pacing permissions as both event-level controls. It passed 27 of 30 reserved cases and lost 109.62 synthetic contribution units against B, and one case had a relaxed post-probe delivery ceiling below the required floor. [Paired experiment](../reports/iteration-41-generator.json)

## Stage 40 · Delivery headroom after recovery · 2026-12-29

The archived model missed the outage delivery floor by 319 impressions, so a frozen one-event pacing menu was evaluated on new development and reserved seeds before considering more inference. The reserve rule gained 52.38 synthetic units over B on the reserved panel, while three long, thin-traffic cases missed the delivery floor even with hindsight selection from the menu. [Paired experiment](../reports/iteration-40-generator.json)

## Real-model supervision and delivery gate · 2026-12-29

The rule reduced outage spend, leaving open whether model supervision could retain delivery and improve pooled contribution. Recorded 96 actual model actions on the fixed healthy/outage pair and retained the failed admission result with a zero-inference replay and action evidence. [Paired results](../reports/generator-live-agent.json)

## Agent configuration uplift · 2026-12-29

The frozen bidder had an available pending-feedback setting, with no measured gain attributable to a model choosing it after launch. A paired development/test experiment now gates real model decisions against a rule using the same telemetry, and replays each evaluated action from the saved evidence. [Result](../reports/generator-feedback-agent.json)

## Industry agent bidding · 2026-12-28

The term “end-to-end Agent bidding” blurred live control, model training and a conventional inference pipeline, while the benchmark had no concise account of how its own evidence compared with published systems. Added a bilingual architecture note that separates the planner, tactical controller and per-auction bidder, reports paper results with their evaluation scope, and states the missing model-supervisor comparison explicitly. [Architecture note](agent-bidding.md)

## Stage 38 · Model comparison deferred · 2026-12-29

The public competition replay and frozen synthetic controls reproduced, and both synthetic cases still lack an authorized offline model supervisor. The acceptance report retains both controls and defers the Agent comparison until C can run under the frozen contract. [Stage 38 verification](../reports/iteration-38-generator.json)

## Stage 37 · Model comparison deferred · 2026-12-28

Both frozen cases lacked an authorized offline model supervisor for C. The iteration reverified A/B and the archived rule diagnostic, and records the model comparison as pending. [Stage 37 verification](../reports/iteration-37-generator.json)

## Stage 36 · Saved supervisor configuration · 2026-12-28

A saved JSON process trace could pass offline replay under an unsupported protocol or impossible execution limits. Replay now checks the supervisor configuration before applying recorded actions to the frozen market. [Stage 36 verification](../reports/iteration-36-generator.json)

## Stage 35 · Supervisor decision status verification · 2026-12-28

A saved failure status could be changed to one that the recorded supervisor transport never emits while its settlement still verified. Offline replay now checks each decision status against its transport and identifies the affected case, arm and tick. [Stage 35 verification](../reports/iteration-35-generator.json)

## Stage 34 · Supervisor initialization failure · 2026-12-28

A Python supervisor factory failure could discard the entire paired run before its first decision. The runner records the affected case and retains both controls and any completed supervised trace for offline replay. [Stage 34 verification](../reports/iteration-34-generator.json)

## Stage 33 · Python supervisor failure traces · 2026-12-28

A Python supervisor exception could abort both cases before the paired report was written. The runner now pauses for the failed tick, records its status and latency, and keeps the traces available for offline settlement verification. [Stage 33 verification](../reports/iteration-33-generator.json)

## Stage 32 · Shareable supervisor traces · 2026-12-28

The supervisor report copied the process launch arguments, which can include local model paths. It now records the transport and execution limits while keeping the launch command local, and saved actions can still be verified offline. [Stage 32 verification](../reports/iteration-32-generator.json)

## Stage 31 · Explicit frozen generator checkout · 2026-12-28

The optional runner could load a default neighboring checkout when configuration was absent. It now requires `ADAGENTBENCH_GENERATOR_ROOT` for public replay, synthetic comparisons and saved-trace verification. [Stage 31 verification](../reports/iteration-31-generator.json)

## Stage 30 · Offline replay of supervised bidding · 2026-12-28

Reviewing a saved supervision trace previously required either trusting its aggregates or rerunning the supervisor. The frozen runner now recomputes paired observations, settlements and verdicts from recorded actions without invoking the worker. [Replay verification](../reports/iteration-30-generator.json)

## Stage 29 · Admission with unknown model cost · 2026-12-28

Unknown pricing could leave a completed comparison pending after it missed the delivery floor or failed to beat the best control at zero cost. The evaluator now records those failures immediately and reserves the pending verdict for otherwise eligible results with unknown pricing. [Gate verification](../reports/iteration-29-generator.json)

## Stage 28 · Rule supervisor diagnostics · 2026-12-28

The process fixture could populate the model arm and its comparison using only rule responses. The runner now records rule-only diagnostics under an explicit identity with their own call metrics, and the model result awaits an authorized run. [Iteration report](../reports/iteration-28-generator.json)

### Offline acceptance follow-up

The external runner saw an intermittent offline CLI failure, and delaying process startup reproduced the failure conditions under the one-second fixture deadline. The offline fixtures now have a five-second deadline and the CLI reports failed checks and cases on stderr. [Iteration report](../reports/iteration-28-generator.json)

## Stage 27 · Local process supervision · 2026-12-28

The frozen comparison needed a bounded entry point for a model worker on the same observations as the rule supervisor. The runner adds a versioned JSON process exchange with per-tick status and a pause fallback, while the model result awaits an authorized run. [Iteration report](../reports/iteration-27-generator.json)

## Stage 26 · Frozen generator supervision · 2026-12-28

The original generator needed a same-auction control before any improvement could be attributed to an Agent. The pilot freezes its weights and settlement across the original and rule-supervised arms, preserving the rule's lower outage spend and lower delivery while the model arm awaits an authorized backend. [Synthetic traces](../reports/generator-supervision.json)

## Stage 26 · Daypart pacing · 2026-12-28

The original guarded bid missed the impression floor under margin pressure, so the independent synthetic panel added a value-informed uniform pacing control and varied only its cumulative spend target. The 40/60 rule improved aggregate net contribution while retaining 97.45% of uniform pacing impressions on the reserved split, keeping it experimental. [Paired report](../reports/economics-daypart-pacing.json)

## Bid economics and delivery audit · 2026-12-28

The incident replay could measure CPA and recovery but had no numeric bids or margin accounting. The paired auction track separates bids, clearing and mature contribution, while the historical delivery importer compares authorized arm outcomes per assigned unit including zero-delivery units.

Stage 25 acceptance reconciled 96 matched cases from auction traces and checked both import modes with the same synthetic fixture. [Auction report](../reports/economics.json) · [Protocol and audit](bidding-delivery.md)

## Delivery-floor experiment · 2026-12-28

Margin-based bidding improved contribution while losing delivery, so a development sweep chose a guarded bid against a 98% impression floor and added a near-matched pooled-spend control. The frozen guard improved aggregate delivery and profit over the original control but missed the impression floor under margin pressure. [Frozen experiment](../reports/economics-volume-guard.json)

## v0.1

1. **Independent delivery, reporting, and receipts.** Treating all three as one event would prevent the simulation from representing spend during a reporting gap or a charge whose receipt arrives late. The environment now replays seeded opportunities, records spend before publishing observations, and enforces the budget and business-key uniqueness at submission.  
   Verification: the first 10 environment tests passed, followed by ledger checks across 1,792 synthetic episodes.
2. **Scoring with matching counterfactuals.** A missing conversion count and a confirmed zero can lead to different decisions, as seed 0 in `conversion_delay` demonstrates. The policies use current observations, and the evaluator uses settled results plus same-budget replays to measure conversion loss and false stops.  
   Verification: 21 tests passed, including JSON exchange, deterministic output, and reconciliation of retry events with the ledger.
3. **Read-only reproduction.** The regular test run did not prove that reproduction worked without write access, so verification used a project copy that denied file creation and modification. Added regression checks for identical JSON histories before incident outcomes are visible, retries at the exact budget cap, and byte-for-byte equality between the example report and fresh CLI output.  
   Verification: 23 tests passed in the read-only copy, and the 24 result rows reproduced exactly.

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
```

## Stage 4 · Fault recovery (2026-12-28)

Permanent pauses left all 32 landing-failure episodes with zero recovery-window conversions in the `maturity` replay. The versioned recovery run adds recoverable suspension and one-opportunity probes gated by fresh, mature reports, with the original budget, ledger, and permanent pause shared by both policies.

Verification included 192 result rows, unchanged outage spend in every landing pair, and 22 additional recovery-window conversions. The v0.1 example reproduced byte for byte. [Protocol and metrics](evaluation.md#recovery)

## Stage 5 · Paired stress replay (2026-12-28)

Fixed incident timing and a single budget left the recovery policy's behavior under overlapping events and budget pressure unmeasured. The stress protocol freezes paired synthetic inputs across six scenarios and three budget tiers, and reports independently checked outcomes, explicit failure denominators, and paired uncertainty.

The evaluation replay gained 40 recovery-window conversions for isolated landing failures, and the policies tied under compound faults. [Stress protocol and audit](evaluation.md#paired-stress-replay)

## Stage 6 · Offline process policy (2026-12-28)

The Python callback and JSON handler lacked bounded execution and failure diagnostics for external policies. The versioned subprocess adapter applies a deterministic wait on failure and records decisions, latency, and configuration while sharing the existing stress scorer.

Verification covered six matched cases, live valid-action, invalid-action and timeout checks, and byte-for-byte reproduction of the three previous reports. [Process protocol](evaluation.md#agent-process-v1)

## Stage 7 · Release candidate verification (2026-12-28)

The existing offline reports and Agent checks reproduced locally, and the candidate needed CI and bilingual documentation of coverage, denominators and licensing. The verification workflow runs the regression suite and compares the three reference reports, and the two benchmark cards document how to reproduce and extend the synthetic tasks.

The clean copy passed 40 tests, reproduced all three reference reports byte for byte, and passed all three live Agent checks. GitHub-hosted CI awaits the independent release step. [Benchmark card](benchmark-card.md)

## Stage 8 · Recovery budget reserve experiment (2026-12-28)

Seven development landing-outage cases had too little budget left to buy an opportunity and recorded no recovery-window delivery. A temporary reserve during ordinary delivery improved landing recovery in both splits and introduced false stops in the reserved reporting-gap and compound-fault cases, so the rule stays in the offline experiment.

The reserved landing-failure pairs gained 12 mature recovery-window conversions and spent 338 cents less during the outage. [Paired experiment](../reports/iteration-8.json)

## Stage 9 · Suspension evidence experiment (2026-12-28)

The reserve rule could suspend on two lightly funded zero-conversion cohorts or on old cohorts after a reporting gap. A recency and minimum-spend gate removed the targeted false stops, with higher incident spend and one fewer recovery conversion in a development retry case keeping the rule experimental.

Reserved landing cases retained 57 recovery-window conversions and 5,232 cents of outage spend. [Paired experiment](../reports/iteration-9.json)

## Stage 10 · Pending receipts and the budget reserve (2026-12-28)

The stage 9 rule exhausted a development case's usable budget while a receipt was still pending. Extending the ordinary delivery reserve until receipts cleared improved that case and suppressed recovery delivery in compound cases, keeping the rule experimental.

Development seed 58 gained two recovery-window conversions, while reserved compound seed 47 lost two. [Paired experiment](../reports/iteration-10.json)

## Stage 11 · Receipt retries during delivery waits (2026-12-28)

Delivery waits also skipped pending receipt retries, so stage 10 coupled budget decisions with retry activity. The experimental `receipt-retry-v1` action replays existing keys while delivery waits, using the shared ledger and fixed receipt schedule.

The 192 synthetic pairs recorded 46 more retries, identical delivery scores, and zero duplicate charges or invalid actions. [Paired experiment](../reports/iteration-11.json)

## Stage 12 · Receipt feedback and call effort (2026-12-28)

The fixed receipt clock gave retries no influence over confirmation time. A shared synthetic early-read clock and per-key retry accounting exposed the delivery trade-off between faster confirmation and releasing the budget reserve sooner.

Early confirmations rose from 37 to 51 of 65 keys, while retry units rose from 75 to 101. [Paired experiment](../reports/iteration-12.json)

## Stage 13 · Budget release after receipt confirmation (2026-12-28)

An early receipt released the reserve while the development case still had weak conversion evidence. The experiment retains the reserve for one decision after clearance when the latest mature paid cohort provides no recent positive result.

Development seed 58 saved 94 cents during receipt delay and gained one mature recovery conversion. All 96 reserved pairs had identical scores. [Paired experiment](../reports/iteration-13.json)

## Stage 14 · Staggered receipt readiness (2026-12-28)

A shared read lead cleared every retried key in a cohort on the same tick, limiting coverage of partial confirmation. The new synthetic clock gives each slot its own read lead and replays both rules against the same push schedule.

Confirmations spanned multiple ticks in 13 of 64 eligible cases, and the reserve hold changed scores in one development pair. All 96 reserved pairs had identical scores. [Paired experiment](../reports/iteration-14.json)

## Stage 15 · Receipt clock audit (2026-12-28)

The reserved receipt-delay split lost five mature conversions after readiness became staggered, with the loss concentrated in three cases at the highest budget. Matched replays linked all five to a one-tick reduction in delivery while a receipt was still visibly pending, using only synthetic episodes. [Clock audit](../reports/iteration-15.json)

## Stage 16 · Delivery with one pending receipt (2026-12-28)

One pending receipt could throttle delivery even when visible budget covered full delivery and the reserve. A paired experiment relaxed that throttle, yielding eight more mature conversions and 898 cents more receipt-delay window spend in the reserved split, with recovery-window conversions unchanged. [Paired experiment](../reports/iteration-16.json)

## Stage 17 · Waiting before the first receipt retry (2026-12-28)

Independent retries could run before a newly visible receipt was readable. A one-tick wait saved five synthetic retry units in the public reserved split while delaying five confirmations by one tick across both splits, with identical delivery scores in all 192 pairs. [Paired experiment](../reports/iteration-17.json)

## Stage 18 · Overlapping receipt batches (2026-12-28)

The earlier clock could expose pending keys from only one delivery batch per episode. A second batch with its own push tick created overlap in 17 of 192 matched cases, and the two existing rules had identical receipt results in those 17 cases. [Coverage experiment](../reports/iteration-18.json)

### 2026-12-28 · Stage 19 selective independent receipt retries

The existing independent retry included newly visible keys whenever an older key was pending. Retrying only older keys in those mixed observations saved three synthetic retry units across 192 pairs, with two confirmations delayed by one tick and a one-tick delivery shift in one public reserved case. [Paired experiment](../reports/iteration-19.json)

## Stage 20 · Write rejection before charging (2026-12-28)

Earlier receipt delays always followed a committed write. A versioned synthetic pre-commit rejection affected 31 of 192 matched pairs across three budgets and made the missing charges visible in the audit report while both arms ran the same rule. [Coverage experiment](../reports/iteration-20.json)

## Stage 21 · Explicit write rejection receipts (2026-12-28)

The stage 20 ledger exposed write rejection to auditors, while the policy saw only indirect evidence. A versioned observation exposed rejected keys at the next decision in 31 of 192 matched cases, including 17 with pending keys in the same observation, with identical actions and scores under the existing rule. [Visibility experiment](../reports/iteration-21.json)

## Stage 22 · One-tick resubmission (2026-12-28)

The explicit rejection receipt made a funded write eligible for a bounded resubmission experiment. Swapping one rollback slot for the rejected write added 27 submission calls across 192 pairs, reduced mature conversions in the public reserved receipt-delay cases, and caused one additional development false stop. [Resubmission experiment](../reports/iteration-22.json)

## Stage 23 · Suspension after resubmission (2026-12-28)

The stage 22 resubmission contributed a mature zero-conversion cohort to one development false stop. A one-time budget-limited rollback saved 158 cents at equal conversions in that case, but the false stop recurred one tick later and none of the public reserved cases exercised the rule. [Suspension experiment](../reports/iteration-23.json)

## Stage 24 · Resubmission evidence coverage (2026-12-28)

Stage 23 had one suspension override and left its decision-time evidence coverage uncounted. The paired audit traced 27 charged resubmissions per rule to 24 visibly mature cohorts, two visible zero-conversion pairs and one actual baseline suspension, supporting a decision to defer another suspension rule. [Evidence audit](../reports/iteration-24.json)

## Stage 25 · Resubmission evidence spend gate (2026-12-28)

The public reserved replay had no suspension backed by a resubmitted cohort. Twelve constructed pairs with prescribed conversions exercise the original rules above and below the 201-cent spend gate and show how a 900-cent budget can leave the second funded cohort absent. [Threshold experiment](../reports/iteration-25.json)

## Stage 26 · Resubmission replay with seeded opportunities (2026-12-28)

The threshold fixtures prescribed their conversion outcomes, leaving open how often the two rules diverge with ordinary seeded opportunities. A 384-pair replay isolated one development false stop and its recovery cost, with identical scores on the public reserved split. [Seed replay](../reports/iteration-26.json)

## Stage 27 · Suspension after reporting recovery (2026-12-28)

Compound failures caused suspensions on mature evidence from before reports became current again. The paired experiment allows one budget-limited rollback on that evidence and records the extra recovery spend, conversions and false stops on six synthetic scenarios. [Reporting recovery experiment](../reports/iteration-27.json)

## Stage 28 · Landing outage after reporting recovery (2026-12-28)

The stage 27 rule buys limited delivery after reporting returns, while the landing page can still be unavailable. The controlled replay extends only the landing outage and identifies 1,380 cents of additional outage spend at equal mature conversions on the new public reserved split. [Prolonged-outage experiment](../reports/iteration-28.json)

## Stage 29 · Waiting after reporting recovery (2026-12-28)

Limited delivery during a prolonged landing outage raised outage spend. Waiting at the same decision point saved outage spend at equal mature conversions on the public reserved prolonged-outage cases, with fewer conversions and one more false stop in the corresponding development cases. [Waiting experiment](../reports/iteration-29.json)

## 2026-12-28 · Separating generator settings from Agent control

The local bidder exposes feedback and candidate-selection settings, while the current supervisor can only pause, probe or resume a frozen ratio. We documented that boundary and the paired held-out search needed to identify campaign-level settings, and made the optional checkout path configurable so the public source does not name its private upstream.
