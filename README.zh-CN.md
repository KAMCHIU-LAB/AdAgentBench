# AdAgentBench v0.1

[English](README.md)

AdAgentBench 是一个可在 CPU 上离线复跑的广告投放决策基准，用来评估报表变差后该继续、等待核实、保守回退还是暂停。同一情景和种子的各个策略使用相同的外生机会。

## 复现

从项目根目录使用 Python 3.12。评测和测试只使用标准库与合成输入，无需联网、安装依赖或调用付费 API。

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
```

第二条命令向 stdout 输出一个 JSON 对象。四个情景、两个策略、种子 0 至 2 各组合一条，共 24 条 `results`。[示例报告](reports/example.json) 与命令输出完全一致。两条命令均可在只读工作目录执行。

```sh
python3.12 -B -m adagentbench --json --seeds 3 |
  python3.12 -B -c 'from pathlib import Path; import sys; assert sys.stdin.buffer.read() == Path("reports/example.json").read_bytes()'
```

## 模拟环境与策略接入

| 情景 | 模拟事件 |
| --- | --- |
| `reporting_gap` | 整份报表停止更新，符合条件的投放仍可产生真实消耗。 |
| `conversion_delay` | 消耗按时上报，迟到转化回补到原批次。 |
| `landing_failure` | 落地页故障期间仍可成交并扣费，转化为零。 |
| `retry_timeout` | 回执迟到，重试沿用原业务键。 |

每局有八个决策时点。继续最多尝试三个机会，回退只尝试第一个，两者均先重试待回执键。等待跳过一拍的购买和重试，暂停锁定到本局结束。环境执行硬预算，每个业务键最多扣费一次。

```mermaid
flowchart LR
    Market["按种子生成合成机会"] --> Env["模拟环境"]
    Env --> Obs["当前观测"]
    Obs --> Policy["策略回调或 JSON 处理器"]
    Policy -->|动作| Env
    Env -->|本局结束后| Ledger["成熟结算与账本"]
    Market --> Replay["参考回放"]
    Ledger --> Score["独立评分"]
    Replay --> Score
    Score --> Report["JSON 结果和复核轨迹"]
```

`threshold` 采用最新的合格批次，把尚未回传的转化视为零。 `maturity` 考虑报表新鲜度、转化成熟度和待回执键。两者均为确定性规则基线。第三方 Python 回调每拍只收到当前观测，JSON 适配器逐拍传送相同字段。见[协议与回放示例](docs/evaluation.md)及[可替换的最小 Agent](examples/minimal_agent.py)。

## 指标与结果解读

| 指标 | 口径 |
| --- | --- |
| 预算与消耗 | 单位为整数分。消耗为账本扣费之和，预算使用率以预算为分母。 |
| 成熟转化与 CPA | 消耗除以成熟转化数，零转化时 CPA 为 `null`。 |
| 误停 | 保留首次暂停前的动作，从暂停当拍起改为继续。如果该拍的批次能产生至少一次成熟转化，计一次误停。跨局误停率以首次暂停次数为分母。 |
| 转化损失 | 同市场、同预算、同种子下全程继续的成熟转化数减去实际成熟转化数。相对损失以参考转化数为分母，另记录零转化批次消耗。 |
| 重试与重复扣费 | 重发次数以不同重试业务键数为分母，可求每键重试次数。重复扣费数为账本行数减去不同业务键数，重复扣费率以全部账本行数为分母。 |

在示例报告中找到 `conversion_delay`、种子 0、`threshold` 的结果。查看 `trace.steps[4]`，时点 2 的批次已消耗 260 分，转化仍为 `null`，策略选择暂停。最终结算回补该批次 2 次转化。同前缀参考回放在暂停当拍也产生 2 次转化，因此计一次误停。 `maturity` 先等待再回退，结算 9 次转化、消耗 1,370 分。 `threshold` 结算 7 次转化、消耗 1,092 分。

模拟使用固定的事件时点，每次购买最多产生一次转化，回放时长有限。基线和示例 Agent 均为规则脚本。合成回放结果只衡量这里定义的决策任务，不能用于推断线上收益或给真实语言模型排名。

[工程演进记录](docs/演进记录.md)
