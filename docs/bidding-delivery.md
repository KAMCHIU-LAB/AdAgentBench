# Bid economics and delivery audit

[简体中文](投放收益.md) · [Quick start](../README.md)

## Synthetic numeric bidding

Each episode has 72 sequential auction requests. Every policy in a case receives the same seeded tape, initial budget, conversion propensity and hidden outcomes. The available budgets are 3,600, 5,400 and 7,200 cents. `dev` starts at seed 0 and `eval` at seed 10000; both ranges are public. Use a new evaluation version when changing the market or score definition.

`Observation` exposes the current request index, predicted conversion probability in basis points, expected contribution per conversion after expected refunds, remaining budget, requests left, and lagged cumulative impressions and conversions. The trusted local callback returns an integer bid between 0 and 1000 cents. A positive bid at or above the clearing price wins if the remaining budget covers the price. Winning charges the clearing price and serves one impression. A zero bid skips. The scorer settles impressions, costs and outcomes through maturity, including outcomes arriving after the last decision. `--trace` writes the observation, applied bid, price, report tick and settlement for each request after the replay. Treat this trace as evaluator output.

The scenarios include a healthy market, delayed feedback, no conversion during a landing outage, and margin pressure with lower margins and higher clearing prices. Fixed and margin-based baseline rules ignore lagged feedback, so their results match between healthy and delayed reporting. The outage and delayed visibility are available to evaluate a candidate that reacts to delivery. The simulator has one slot and at most one conversion per request. It holds competing bids and user reactions fixed and does not estimate real auction dynamics.

```text
seed + scenario + budget -> auction tape -> visible observation -> policy bid
                         -> clearing and hard budget -> mature ledger -> paired report
```

| Measure | Calculation |
| --- | --- |
| Win rate | Wins divided by nonzero bids, including attempted bids blocked by the remaining budget. |
| Delivery rate | Served impressions divided by all requests. A win serves exactly one impression. |
| Net revenue | Gross order revenue minus refunds. |
| Net contribution | Net revenue minus direct fulfillment costs and ad spend. Fixed overhead is outside this calculation. |
| ROAS, CPA and contribution ROI | Net revenue divided by spend, spend divided by mature conversions, and net contribution divided by spend respectively. A zero denominator yields `null`. |
| Paired change | Candidate minus `fixed_115` on the same case. The report also counts wins, ties and losses on net contribution and provides totals by scenario and budget. |

`no_bid` is the no-delivery reference. `fixed_115` is the funded fixed-price control. `maximum_bid` illustrates the cost of acquiring volume. `margin_value` bids 85% of estimated contribution per request, up to the remaining budget and maximum bid. Read profit and delivery together. A policy with higher profit and lower delivery only clears a volume requirement if the agreed minimum delivery is still met. Select a volume floor for the business before inspecting outcomes and include distribution across the affected scenarios. Synthetic outcomes establish benchmark behavior and can be reproduced using the [checked-in report](../reports/economics.json).

### Delivery-floor experiment

`python3.12 -B -m examples.volume_guard_bid` reproduces the [frozen comparison](../reports/economics-volume-guard.json). The development sweep used bid floors 90, 100, 105, 110 and 115, caps 160, 180 and 220, and reserves of 0, 30 and 45 cents per remaining request. The selected rule maximized development net contribution among choices retaining at least 98% of `fixed_115` impressions in each scenario and budget tier separately. A fixed bid of 133 cents came closest to its pooled development spend among fixed bids 115 through 165.

On the evaluation split the bid guard delivered 3,963 impressions, 1,397 conversions and 279,996 cents of net contribution. At comparable pooled spend of 333,151 versus 332,722 cents, `fixed_133` delivered 4,129 impressions, 1,364 conversions and 200,449 cents of net contribution. Spend differs by scenario. Under margin pressure, the guard delivered 720 of `fixed_115`'s 741 impressions, below the 98% floor. The experimental guard failed its admission rule.

## Historical delivery test imports

Use an authorized export of two observed arms. The checker reads a local file and does no ad account writes. An auction log from one deployed strategy generally contains only its realized outcomes. Use the `economics` replay to test new bids on synthetic opportunities and an actual randomized holdout to estimate business lift.

```sh
python3.12 -B -m adagentbench.delivery --input examples/delivery_fixture.csv --source synthetic --currency CNY --as-of 2026-12-20 --maturity-days 30 --json
```

Use `--source historical` for an authorized experiment export. Supply one currency whose major unit has 100 minor units, and use integer cents. Set `--as-of` to the export's outcome cutoff. `--maturity-days` must cover the agreed follow-up and refund/reconciliation lag. The checker rejects rows without a full elapsed window. The exporter must aggregate all units over the same relative follow-up window, including eligible conversions with zero ad impressions when measuring overall business lift.

| CSV column | Contract |
| --- | --- |
| `unit_id` | Unique pseudonymous ID for the assignment unit. Include every assigned unit, including zero-delivery units. |
| `arm`, `assigned_date` | `control` or `treatment` and the assignment day in `YYYY-MM-DD` format. |
| `impressions`, `conversions` | Nonnegative integer outcome counts. Keep the same definition in both arms. |
| `spend_cents`, `revenue_cents`, `refund_cents`, `direct_cost_cents` | Nonnegative integer amounts for the same cohort and window. Refunds must refer to that cohort's revenue. |

Validate assignment, allocation, completeness, comparable measurement and independence before making an incremental claim. The report compares observed means per assigned unit and includes an approximate normal 95% interval when each arm has at least two units. Assign and analyze at the same independent unit level. Traffic allocated by campaign cluster requires cluster-level inference and an appropriate estimand. The checker keeps `causal_effect_verified` false because the CSV cannot establish the randomization or completeness. The [fixture audit](../reports/delivery-example.json) includes no-delivery records and a larger delivery total with lower net contribution. Keep authorized export files and their reports outside the public repository.
