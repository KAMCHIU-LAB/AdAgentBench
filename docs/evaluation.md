# 评测接口与轨迹复核

[阶段 4 · 故障恢复](#recovery)

在项目根目录使用 Python 3.12 运行。评测只使用标准库和合成数据，CPU 离线运行。

```sh
python3.12 -B -m adagentbench --json --seeds 3
python3.12 -B -m unittest discover -s tests
```

评测向 stdout 输出一个 JSON 对象，`results` 中每个情景、策略、种子组合各一条。上述命令使用种子 0、1、2，共 24 条，覆盖 `reporting_gap`、`conversion_delay`、`landing_failure` 和 `retry_timeout`。

## 规则基线

- `threshold` 选取最近一个有消耗且已到常规成熟年龄（两拍）的批次。把尚未回传的转化当作零，CPA 高于 240 分或转化为零时暂停。
- `maturity` 在报表过期或转化刚逾期时等待，转化持续逾期时回退。数据充分时，最近两个有消耗的成熟批次均为零转化则暂停，有待回执键或最近的成熟批次表现差则回退。

两条基线和最小 Agent 都是确定性规则脚本。结果衡量合成回放中的决策表现，没有运行真实 LLM，也不能据此推断线上收益。

## Python 和逐步 JSON 接入

Python 回调每个决策时点接收一个不可变的 `Observation`，返回 `continue`、`wait`、`rollback` 或 `pause`。观测只包含当前时点、预算上限、已收到的报表、待回执键及暂停状态。情景、种子、真实账本、后续观测及结算仅供评测调用方使用。进程内回调适用于受信任的 Python 代码。

```python
from adagentbench import evaluate

def decide(observation):
    return "wait" if observation.report.as_of < observation.tick else "continue"

row = evaluate("reporting_gap", 0, decide, policy_name="my_policy")
```

JSON 接口每拍发送一个观测对象，策略返回只含 `action` 的对象。通过 `json_policy` 可在同一回放中调用可替换的示例处理函数。以下命令打印完整回放的逐步请求和响应。

```sh
python3.12 -B - <<'PY'
from adagentbench import evaluate, json_policy
from examples.minimal_agent import respond

def exchange(request):
    print(request)
    reply = respond(request)
    print(reply)
    return reply

evaluate("reporting_gap", 0, json_policy(exchange), policy_name="minimal_agent")
PY
```

示例也能逐行读取 stdin，逐行返回动作。给定下面两条从种子 0 抽取的观测，将依次返回 `{"action": "continue"}` 和 `{"action": "wait"}`。

```sh
python3.12 -B -m examples.minimal_agent <<'JSONL'
{"tick":0,"budget":2200,"report":{"as_of":0,"cohorts":[]},"pending_keys":[],"paused":false}
{"tick":3,"budget":2200,"report":{"as_of":2,"cohorts":[{"tick":0,"spend":281,"conversions":2},{"tick":1,"spend":266,"conversions":null}]},"pending_keys":[],"paused":false}
JSONL
```

## 指标口径

| 指标 | 计算方式 |
| --- | --- |
| 预算与消耗 | `budget` 和 `spend` 的单位为分。消耗为账本扣费总额，预算剩余为 `budget_remaining`。预算使用率的分母为 `budget`。 |
| 成熟转化与 CPA | `mature_conversions` 为结算报表的成熟转化总数。`cpa` 等于 `spend / mature_conversions`，零转化时为 `null`。 |
| 误停 | `pauses` 记录是否首次锁定暂停，每局最多一次。用同一市场和预算复跑，保留暂停前的动作，从暂停时点起改为继续。如果该时点的批次能产生至少一次成熟转化，`false_stops` 为 1，否则为 0。跨局误停率的分母为 `sum(pauses)`。`recoverable_conversions_on_pause_tick` 和 `recoverable_conversions_after_pause` 分别记录暂停当拍与从该拍至局末的可回收转化。 |
| 转化损失 | `conversion_loss` 为同市场同预算下全程继续的成熟转化数减去实际成熟转化数，允许为负。归一化分母为 `reference_mature_conversions`。`reference_spend` 提供同期消耗对照。 |
| 零转化批次消耗 | `zero_conversion_spend` 汇总结算后仍为零转化的批次消耗。计算占比时分母为 `spend`。 |
| 重试与重复扣费 | `retry_attempts` 为实际重发次数，`retried_keys` 为被重发的不同业务键数，可用作每键重试次数的分母。`duplicate_charges` 为账本行数减去不同业务键数，重复扣费率的分母为 `charge_count`。 |

上述比例仅在分母大于零时定义。误停口径取决于合成市场实现的潜在转化和首次暂停时点。停在故障时点与错过之后的恢复可以同时发生，因此分别记录当拍与之后的可回收转化。

## 从轨迹复算

`trace.steps` 保存每拍决策前的观测及动作。 `trace.final_observation` 是第八次动作之后收到的观测。 `trace.settlement` 保存最终扣费、重试时点与业务键、成熟报表。 `trace.reference` 保存全程继续的结算，`trace.pause_replay` 保存暂停分支的参考结算（无暂停时为 `null`）。

- `reporting_gap` 查看时点 3–5 的报表水位和同一时段的账本。 `conversion_delay` 对比决策时的 `null` 与结算时原批次的转化数。
- `landing_failure` 检查时点 2–4 的结算批次，实际成交批次有消耗且成熟转化为零。 `retry_timeout` 将重试时点和业务键与观测中的待回执键、账本中的唯一扣费交叉核对。
- 在 `conversion_delay` 的种子 0 中，`threshold` 在时点 4 看到时点 2 的批次消耗 260 分、转化为 `null` 后暂停。该批次最终回补 2 次转化。同前缀的继续回放在暂停当拍的批次也产生 2 次成熟转化，因此计一次误停。 `maturity` 该拍等待，随后以保守配置投放，成熟结算为 9 次转化、消耗 1,370 分。`threshold` 结算为 7 次转化、消耗 1,092 分。

<a id="recovery"></a>

## 阶段 4 · 故障恢复

```sh
python3.12 -B -m adagentbench.recovery --json --seeds 32 | cmp - reports/recovery.json
```

`recovery-v1` 比较 `maturity` 和 `recovery` 两条规则策略。每种情景有 32 对，同一对共享种子、外生机会和 2,200 分预算。种子 0–15 用于开发，16–31 用于保留验证，两组均公开。

| 情景 | 故障窗口 | 恢复窗口 |
| --- | --- | --- |
| `landing_failure` | 时点 2–4 投放无法产生转化 | 时点 5–7 投放可产生转化 |
| `reporting_gap` | 时点 3–5 决策时的报表冻结 | 时点 6–7 决策时的报表已更新 |
| `conversion_delay` | 时点 2–4 的投放批次延迟成熟 | 时点 5–7 的投放批次恢复常规成熟时长 |

恢复版观测只增加 `suspended` 和 `probe_tick`，记录已执行的暂停和试投状态。 `suspend` 跳过当拍投放和重试。暂停期间，报表新鲜且没有待成熟的有效试投时可执行 `probe`，先按原业务键重试，然后最多尝试首个新机会，单次新增扣费上限为合成市场的 100 分。试投确认成熟零转化或报表确认未成交后可再次试投。只有新鲜报表显示试投批次已有成熟正转化时，`resume` 才会恢复常规投放并按原键重试。 `pause` 仍永久生效。未知动作和非法状态转换按 `wait` 执行，`action_errors` 记录时点及请求动作。

从 `trace.settlement.charges` 汇总 `outage_window` 内的 `cost` 得到 `outage_spend`。控制情景的该指标反映受影响时段的消耗。 `post_recovery_conversions` 汇总 `recovery_window` 内投放批次的最终成熟转化，早期批次迟到回补仍归原批次。两个窗口均为左闭右开。 `recovery_delay` 为恢复窗口起点到首笔新扣费的时点差，包含限额试投，窗口内未花费时为 `null`。

成熟转化、CPA、重试、重复扣费沿用 v0.1 评分。首次 `pause` 或 `suspend` 都用同前缀继续回放计算误停。比较跨局 CPA 时，汇总消耗除以汇总成熟转化。账本、逐拍观测和动作，以及用于误停评分的参考回放均包含在报告中。八拍内较晚开始的试投可能直到最终结算才显示成熟结果。

## Paired stress replay

`stress-v1` runs 12 decisions per episode. It uses the original budget and ledger rules,
the same `maturity` and `recovery` policies as recovery-v1, and six scenario families.
Each policy gets the same market seed, incident schedule, and budget. The incident
generator has its own deterministic stream keyed by protocol, scenario, and seed.
The public development seeds start at 32 and advance by two, and reserved evaluation
seeds start at 33 and advance by two. The case index cycles through budgets of 900,
1,600, and 3,000 cents. The 16-seed run has 6, 5, and 5 pairs at those tiers per scenario.

| Scenario | Schedule and scoring window |
| --- | --- |
| `healthy` | No events or recovery window. Window spend and conversion counts are zero, and recovery delay is null. |
| `landing_failure` | Landing outage begins at tick 2–5 and lasts 2–4 ticks. |
| `reporting_gap` | Report snapshots freeze starting at tick 2–5 for 2–4 ticks. The outage metric counts charges on decisions within that window. |
| `conversion_delay` | Cohorts from a 2–4 tick window starting at tick 2–5 mature at age 3–6 instead of age 2. |
| `retry_timeout` | Purchases at tick 2–5 receive their receipts 2–5 ticks later. The scoring window runs from purchase tick up to receipt availability. |
| `compound_failure` | A landing outage overlaps a report freeze. Conversion delay affects the last outage cohort and the first post-outage cohort. Purchases on the last outage tick also have late receipts. The landing window defines the outage and recovery metrics. |

All windows are half-open. Recovery begins at the scoring outage end and ends at tick 12.
A conversion belongs to its original delivery cohort even when it matures after tick 12.
Recovery delay counts ticks until the first charged post-outage purchase, including probes.
It is null when there is no such purchase. Reported mean delay uses only observed delays
and includes the observed and eligible counts. Window spend and conversions can be
recomputed using `trace.settlement.charges` and the final report by delivery tick.
The same-prefix continuation in `trace.pause_replay` supplies the first-stop counterfactual.
The `events` fields are audit metadata outside the policy observation. The serialized
observations in `trace.steps` contain the evidence available at decision time.

Each scenario summary pools spend and mature conversions for CPA, with null CPA at
zero conversions. Failure counts and denominators are explicit. Zero mature conversions
uses all episodes. False stops use episodes with a first pause or suspension and
retain the original same-tick counterfactual. Zero recovery conversions and no recovery
delivery use all episodes with a recovery window, including budget-exhausted episodes.
Duplicate charges use charge rows and invalid actions use decision steps. A zero
denominator yields a null rate.

The report also includes mean `recovery - maturity` differences per pair and descriptive
95% percentile intervals for spend, mature conversions, false-stop count, and applicable
window totals. Each of 2,000 draws samples whole episode pairs with replacement within
each budget tier and keeps that tier's original count. The draws are deterministic.
With only 16 pairs per scenario, intervals describe this synthetic case mix. A zero-width
interval is possible when all observed differences match.

```sh
python3.12 -B -m adagentbench.stress --json --split dev --seeds 16
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16 | cmp - reports/stress.json
python3.12 -B -m unittest discover -s tests -p test_stress.py
```

The stress tests independently reconstruct the market and replay the delivered actions,
reports, receipts, and window metrics. The reports identify both strategies as deterministic
rules. No external Agent participated.

<a id="agent-process-v1"></a>

## 阶段 6 · 离线进程协议

```sh
python3.12 -B -m adagentbench.agent_eval --offline --json
```

命令在 POSIX 环境下输出一个 JSON 对象。六类 `stress-v1` 情景固定使用保留评估种子 37，
每局预算 3,000 分、12 拍。每个案例分别运行 `maturity` 规则基线和最小进程规则脚本，共 12 行。
`checks` 中的 `valid_action`、`invalid_action` 和 `timeout` 来自实际进程交互。
内置规则脚本和无效动作检查的每次交换时限为 5 秒，刻意阻塞的超时检查使用 0.2 秒。
检查失败或任一计分结果出现决策失败时，命令仍向 stdout 输出完整 JSON，向 stderr 输出失败检查名及案例摘要，并以非零状态退出。

每拍启动一个新进程。stdin 接收一个 UTF-8 JSON 对象和换行，随后关闭。请求仅含
`protocol_version`、当前 `observation` 和 `actions` 动作词表。词表列出可表达的动作，
具体动作是否满足状态前提由环境判断。成功响应是 stdout 上唯一的 UTF-8 JSON 对象，
包含同一协议版本和一个字符串动作。例如 `{"protocol_version":"agent-process-v1","action":"wait"}`。
动作生效需要进程成功退出。现有 Python 回调和 v0.1 逐行 JSON 接口仍可独立使用。

适配器的默认请求上限为 16,384 字节，响应上限为 4,096 字节，均含空白和换行。默认每拍进程预算为
1 秒，从启动前计时，覆盖写入、读取和等待退出。操作系统的进程启动与终止回收可能令实际
用时超过设定期限。超限、超时、非零退出、版本或字段错误、重复字段、未知动作都按
`wait` 执行。因为子进程以空环境映射启动，适配器应使用可执行文件绝对路径。
子进程 stderr 丢弃，stdout 原文也不进入轨迹。适配器适用于受信任的单进程代码，文件与网络权限
由操作系统或外部隔离设施管理。内置示例只使用合成输入。

每行 `policy_identity` 标识策略名称与类型，`run_config` 记录案例版本、Python 版本、
传输和进程参数。公共报告中的 argv 应只包含可公开参数。`trace.steps[].decision`
记录状态、纳秒延时 `latency_ns` 和实际 `applied_action`。复算时按
`applied_action` 回放，环境拒绝的动作仍可通过 `action_errors` 定位。
`invalid_actions` 计未知动作和环境拒绝的动作，`decision_failures` 按原因记录全部失败，
`fallback_decisions` 是失败总数。每局可用决策拍数作为失败率分母。决策延时计入适配器
和进程启动开销，以纳秒记录，会随机器和负载变化。投放成本和恢复时延继续从相同的结算
与故障窗口评分得到。

替换脚本时，保留 JSON 帧并替换决策函数。以下代码也可用于独立接入经授权的模型适配器。
需要报告实际模型时，使用能标识模型和适配版本的 `policy_name` 与适当的 `policy_kind`，
并记录实际运行配置。内置离线命令中的候选标识为规则脚本。

```python
import sys

from adagentbench.agent_eval import evaluate_agent_case
from adagentbench.process_policy import ProcessPolicy
from adagentbench.stress import make_case

policy = ProcessPolicy((sys.executable, "-B", "-m", "examples.process_agent"))
row = evaluate_agent_case(
    make_case("landing_failure", 37), policy,
    policy_name="minimal_process_agent", policy_kind="rule_script",
)
```
