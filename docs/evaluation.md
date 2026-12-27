# 评测接口与轨迹复核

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
