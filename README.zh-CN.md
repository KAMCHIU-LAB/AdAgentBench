# AdAgentBench

[English](README.md) · [Agent 出价架构](docs/agent-bidding.zh-CN.md) · [评测说明](docs/评测说明.md)

AdAgentBench 是在 CPU 上离线运行的广告出价、投放收益和故障恢复基准。它在合成配对案例中评估投放量、成熟转化和扣除广告费后的净贡献，也可以核对导出的历史投放对照结果。

## 当前范围与进展

AdAgentBench 用于检验在冻结出价器上增加一层决策后能带来多少增量。阶段 40–75 覆盖预算预留、故障恢复和投放节奏。最后通过验收的是第 75 阶段。该审计按每次决策前可见的观测和动作对案例分组，在 20 场合成开发案例中最多有 17 场满足逐场门槛。该规则菜单下没有可接受的推理成本空间。

持续迭代已结束。第 76 阶段以实验草稿归档，保留代码、测试和已有报告。报告沿用 20 场开发案例，模型调用为零。本阶段在任务停止前未完成验收。

[第 75 阶段审计](reports/iteration-75-generator.json) · [第 76 阶段草稿报告](reports/iteration-76-generator.json) · [开发进度](PROGRESS.md) · [工程演进](docs/演进记录.md) · [设计、论文与证据边界](docs/agent-bidding.zh-CN.md)

```mermaid
flowchart LR
    M["同场市场与预算"] --> O["当前可见观测"]
    O --> B["冻结出价器与反馈选价"]
    B --> S["监督器应用动作"]
    S --> A["模拟竞价和硬预算检查"]
    A --> L["消耗、展示与转化账本"]
    L -->|可见反馈| O
    L --> E["成熟结算与配对评分"]
```

[监督入口](examples/generator_supervision.py)运行上述闭环。[配置实验](examples/generator_feedback_panel.py)在共同热身之后选择反馈权重。两项实验量化各自条件下相对规则的增量。


## 快速开始

在 macOS 或 Linux 上从项目根目录使用 Python 3.12。评测和测试只使用标准库与合成输入，离线运行，无需账户凭证。

```sh
python3.12 -B -m unittest discover -s tests
python3.12 -B -m adagentbench --json --seeds 3
python3.12 -B -m adagentbench.recovery --json --seeds 32
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16
python3.12 -B -m adagentbench.agent_eval --offline --json
```

各评测命令向 stdout 输出一个 JSON 对象。v0.1 入口覆盖四个情景、两个策略和种子 0 至 2，共 24 行。默认命令 `python3.12 -B -m adagentbench` 同样复现[示例报告](reports/example.json)。[CI 工作流](.github/workflows/offline.yml)运行离线测试并逐字节核对报告。

```sh
python3.12 -B -m adagentbench --json --seeds 3 |
  python3.12 -B -c 'from pathlib import Path; import sys; assert sys.stdin.buffer.read() == Path("reports/example.json").read_bytes()'
```

## 出价、投放量和收益

阶段 25 验收逐字节复现两份冻结报告，并用合成夹具验证历史导入模式。

```sh
python3.12 -B -m adagentbench.economics --json --split eval --seeds 24
python3.12 -B -m adagentbench.delivery --input examples/delivery_fixture.csv --source synthetic --currency CNY --as-of 2026-12-20 --maturity-days 30 --json
```

[竞价回放](adagentbench/economics.py)给每个策略相同的合成市场和硬预算。策略返回整数分出价，返回零表示不参拍。出价满足隐藏成交价且预算充足时才赢得展示。结算从成交总额中扣除退款、直接成本和广告费，并报告参拍、赢标、展示、成熟转化、消耗、ROAS、CPA 和净贡献。[96 组案例报告](reports/economics.json)提供整体、分情景和分预算结果。

| 规则 | 展示 | 成熟转化 | 广告费（分） | 净贡献（分） |
| --- | ---: | ---: | ---: | ---: |
| 不出价 | 0 | 0 | 0 | 0 |
| 固定出价 | 3,495 | 1,183 | 252,161 | 213,821 |
| 最高价 | 4,519 | 1,478 | 516,410 | 60,955 |
| 按毛利出价 | 3,093 | 1,191 | 267,839 | 310,517 |

按毛利出价有 85/96 组净贡献高于固定出价，汇总展示量下降。最高价有 56/96 组转化增加而净贡献下降。用 `--split dev` 调整策略，用 `--trace` 查看逐请求动作及账本，用 `--candidate MODULE:FUNCTION` 接入可信的本地 Python 策略。

第二条命令复现[合成投放审计](reports/delivery-example.json)。审计纳入零展示的分组单位，按分组单位计算两臂成熟结果差。已获授权的历史导出可用 `--source historical` 核对。策略比较前请核对[评分协议、数据字段和解读限制](docs/投放收益.md)。参考报告使用合成数据与规则策略。

### 分时预算节奏实验

在 144 个公开保留合成案例中，前后半程 40/60 的预算目标比均匀节奏多获 14,474 分净贡献，保住 6,853/7,032 次展示（97.45%），低于 98% 门槛。[配对报告](reports/economics-daypart-pacing.json)包含两档固定价对照、分预算和情景结果，以及成熟收入、退款和直接成本。[实验入口](examples/daypart_pacing.py)独立生成市场并使用同一[结算器](adagentbench/economics.py)。

```sh
python3.12 -B -m examples.daypart_pacing | cmp - reports/economics-daypart-pacing.json
```

### 冻结出价器与监督对照

[阶段 26 入口](examples/generator_supervision.py)使用本地获授权的冻结生成器检出及其 Python 环境，让原生成策略 A 与规则监督 B 使用同一结算器，并产出[公开日志重放](reports/generator-public-replay.json)及独立的[合成健康与故障轨迹](reports/generator-supervision.json)。将 `ADAGENTBENCH_GENERATOR_ROOT` 设为该检出目录。生成器源码和权重未包含在本公开仓库中，因此这部分可选集成需要本地有权访问；该入口要求显式设置此变量，缺少配置或检出目录无效时会报告配置错误。其余合成基准可从干净克隆独立运行。接入参数为 `--agent MODULE:FACTORY --model-id VERSION`，工厂为每场创建一个监督器，每拍接收 `SupervisorObservation`，返回 `pause`、`probe` 或 `resume`。可用 `--cost-per-call` 指定以合成竞价单位计量的成本。

```sh
export ADAGENTBENCH_GENERATOR_ROOT="/path/to/authorized-generator-checkout"
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision | cmp - reports/generator-supervision.json
```

[阶段 27](reports/iteration-27-generator.json)为可信本地模型增加 JSON 进程入口。每拍发送一次请求，包含 `protocol_version: "generator-supervisor-process-v1"`、`observation`（与 B 相同的可见字段）及 `actions`。工作进程返回一个 JSON 对象，包含相同的 `protocol_version` 和一个 `action`。每次请求启动新进程，环境变量为空，默认超时 1 秒，输入和输出上限分别为 16,384 和 4,096 字节。交换失败时当拍执行 `pause` 并记录原因。延时包含进程启动。按次计费时，工作进程须每拍推理一次。报告记录传输方式、协议版本、时限、字节上限和失败回退。启动命令仅在本地使用。模型和规则诊断请使用可公开的版本标识。

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision \
  --model-id MODEL_VERSION --agent-timeout 5 --agent-command /absolute/path/to/local-worker
```

[阶段 28](reports/iteration-28-generator.json)为两种接入方式增加 `--rule-stub-id ID`。诊断结果写入 `rule_stub`，记录独立的调用量、延时和轨迹。运行规则桩后 C 仍为缺失，`agent_comparison` 仍为空。核实获授权的工作进程每拍确实运行一次指定模型后再使用 `--model-id`，执行器记录所填身份。`--cost-per-call` 用于模型运行。

完成 A/B/C 对照后，只要出现监督决策失败、任一场展示低于 A 或 B 的 98%，或调用免费时两场合计净贡献仍无法严格超过两条基线，`admitted` 就为 false。其余门槛均通过但价格未知时，`admitted` 为 null，报告每次调用的盈亏平衡成本。要取得正向净收益，实际单价须低于该值。[阶段 29 判定验收](reports/iteration-29-generator.json)

阶段 30 增加已保存合成报告的离线核验。冻结执行器重跑 A 和 B，并将记录的监督动作交给原报价器和结算器，核对逐拍观测、结算、终局指标及已有判定。遇到差异时命令以非零状态退出。模型身份、单拍延时和填报单价须由原运行提供证据。[阶段 30 报告](reports/iteration-30-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision --verify-report reports/generator-supervision.json
```

Python 监督器在决策时抛出异常，当拍记为 `supervisor_error` 并暂停。配对运行继续，轨迹记录状态与延时，异常详情留在本机。测试覆盖两种接入方式，包括仅一拍失败和整场失败的规则诊断。[阶段 33 验收](reports/iteration-33-generator.json)

Python 工厂初始化某场时抛出异常，运行器在 `supervisor_setup_errors` 中记下该场的 `supervisor_init_error`。该场监督决策调用为零，两场的对照和另一场监督继续执行。模型初始化失败时，配对判定为空，保存的报告仍可离线复算。[阶段 34 规则诊断](reports/iteration-34-generator.json)

保存轨迹的离线核验会检查逐拍决策状态是否属于报告所声明的接入方式。例如，Python 轨迹中出现 `timeout`，即使暂停动作和结算一致，核验也会失败，并指出场景、组别和拍号。实际模型执行仍需原运行提供证据。[阶段 35 验收](reports/iteration-35-generator.json)

阶段 36 进一步核对保存的 JSON 进程报告是否声明受支持的协议、暂停回退、有限正数时限和正整数字节上限。配置不符时报告场景、组别和字段。离线复算检查声明的配置，并从保存的动作重算结算。[阶段 36 验收](reports/iteration-36-generator.json)

[完整 A/B/C 同场报告](reports/generator-live-agent.json)使用 GPT‑6 Luna 作出全部 96 次监督决策，六个实验臂与场景的组合均能在不调用模型的情况下复算。故障场景中模型比规则 B 多贡献 25.03 合成单位，健康场景少贡献 50.00。两场合计，推理成本前模型为 935.72，规则 B 为 960.69。故障场景中模型获得 7,842 次展示，为 A 组 8,327 次的 94.18%，低于 98% 门槛。模型按零推理成本计算仍未通过准入。调用延时中位数为 4.74 秒，p95 为 6.68 秒。[模型决策证据](reports/generator-live-agent-evidence.json)

```sh
python3.12 -B -m examples.generator_model_evidence --study supervision
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_supervision \
  --verify-report reports/generator-live-agent.json
```

```sh
ADAGENTBENCH_FROZEN_PANEL=1 "$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m unittest discover -s tests -p test_generator_supervision.py
```

### Agent 调参的增量收益

[反馈权重实验](examples/generator_feedback_panel.py)统一热身 12 拍，此后只调整一次待回传转化估计的权重。A 是原出价器，B 是在 48 个开发案例中选出的固定权重，B2 是用同一开发集选择的规则，输入为待回传占比和消耗节奏。规则准备调参时，C 才调用 GPT‑6.2 Sol。48 个独立测试案例中，每一场的各臂共享冻结出价器、投放机会和结算。

| 实验臂 | 展示 | 成熟转化 | 推理成本前净贡献 |
|---|---:|---:|---:|
| A / B | 332,786 | 3,539 | 21,368.13 |
| B2 | 337,824 | 3,577 | 21,553.37 |
| C | 337,824 | 3,577 | 21,553.37 |

C 的 3 次模型调用都选择了 B2 的权重，达到投放量和预算门槛，**计入推理成本前相对 B2 的净贡献增量为 0.00**，未达到增收门槛。规则相对 A 增加 185.24 合成单位的净贡献。事后可见最终结算的最优选项，在四档权重内相对 B2 共剩 38.65 合成单位空间。案例涵盖四个合成市场种子，结果用于描述这组条件下的表现。模型账单尚无换算成合成竞价单位的口径。[冻结实验](reports/generator-feedback-panel.json) · [Agent 同场结果](reports/generator-feedback-agent.json) · [模型请求证据](reports/generator-feedback-agent-evidence.json)

```sh
python3.12 -B -m examples.generator_model_evidence --study feedback
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_feedback_panel \
  --verify-report reports/generator-feedback-panel.json --verify-agent reports/generator-feedback-agent.json
```

### 恢复后补量实验

阶段 40 在规则试投后的首个恢复拍选择一个出价倍率，用到该场结束。底层生成式出价器和竞价结算沿用冻结版本。固定 1.25 倍与预算规则使用同一倍率菜单，均在 20 场开发案例上选定。预算规则仅在剩余预算比例至少等于剩余时间比例时启用 1.25 倍。公开保留组的六场健康和报表延迟案例均无补量事件或额外支出。

30 场保留案例中，预算规则相对 B 增加 2,850 次展示、15 次成熟转化和 52.38 合成单位净贡献，24 场达到逐场 98% 展示底线。固定补量有 27 场达标，但净贡献较 B 少 313.20。两条规则均无预算超支，故障窗消耗同为 B 的 243.68，24 场故障的恢复时延均为 1 拍。事后逐场选倍率仍有 3 场长故障、低恢复流量案例达不到展示底线。18 次可见规则分歧的乐观盈亏平衡价为每次 0.80 合成单位，整组在零推理成本下仍无法通过准入。本实验模型调用为零。[阶段 40 报告](reports/iteration-40-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_pacing \
  --verify-report reports/iteration-40-generator.json
```

### 恢复后逐拍补量

阶段 41 给各补量规则相同的试投后出价倍率权限。自适应规则每拍依据可见流量、剩余预算和时间调整倍率。在 20 场开发案例选定阈值后冻结，再回放 30 场全新的公开保留案例。

相比健康监督 B，逐拍补量多获 8,350 次展示和 18 次成熟转化，广告费增加 289.62，净贡献减少 109.62 合成单位。逐场 98% 展示底线通过 27/30 场，B 为 21/30，固定补量为 26/30。各策略均无硬预算超支。逐拍规则与 B 的故障消耗同为 262.90，24 场故障均在恢复后一拍成交。六场健康和报表延迟案例逐拍与 B 一致。一场长故障低流量案例在共同试投后即使优先买入最便宜的剩余机会，也达不到展示底线。本轮未通过准入，模型调用为零。[阶段 41 报告](reports/iteration-41-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_adaptive_recovery \
  --verify-report reports/iteration-41-generator.json
```


### 预算预留与提前恢复出价

阶段 42 在阶段 41 规则上分开测试预算预留、首次看到健康信号时加大试投，以及两者合用。预留规则在前半程消耗快于预算节奏时降低出价。开发组选定 0.90 倍预留目标及 0.50 倍试投，另有一臂将 1.0 倍全量出价提前一拍。各臂共用冻结的竞价、报价器和场景输入，健康信号滞后一拍。

30 场全新公开保留案例中，组合规则较阶段 41 对照多贡献 299.25 合成单位，逐场 98% 展示底线通过 27 场。仅加大试投和提前全量出价各通过 28 场。各臂均无硬预算超支，24 场故障的监督臂均在恢复后一拍出现成交。原受阻案例在首次看到健康信号前的放宽展示上界为 7,946 次，低于 8,049 次门槛。预算预留减少早期展示，将上界进一步降至 7,345 次。实验未通过准入，阶段 42 缺真实模型 C。[阶段 42 报告](reports/iteration-42-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_reserve \
  --verify-report reports/iteration-42-generator.json
```

### 恢复报价上限

阶段 43 复跑阶段 42 的两场欠量案例，并在使用新公开种子的 20 场里检验三条固定规则。两场在试投后的 14 拍均已用到 2 倍报价上限，观察到健康信号后，硬预算未阻拦任何可成交机会。固定同一个 1 倍试投，将后续恢复报价提高到 3 倍，两场均补到展示底线。

新保留组中，3 倍规则 20 场全部达到 98% 展示底线，硬预算超支为零，成熟净贡献为 5,967.06 合成单位，比最强冻结对照少 1,214.01。16 场故障中，各监督规则均在落地页恢复后一拍出现成交。健康场和仅报表延迟场的三条新规则逐拍与 B 一致。即使用终局结果为每场挑选符合门槛的试投后规则，合计仍比最强冻结对照少 383.91，这组动作没有正的推理盈亏平衡成本。本合同缺真实模型 C。[阶段 43 配对报告](reports/iteration-43-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_capacity \
  --verify-report reports/iteration-43-generator.json
```

### 按可见流量和预算调整恢复节奏

阶段 44 沿用组合规则的预留和试投。试投后首拍的可见流量至多为此前正常投放拍均值的 80%，且剩余预算比例至少为剩余时长比例的 1.25 倍时，冻结规则开放 3 倍报价，恢复期每拍仍须通过原节奏预算检查。对照包含每次恢复都开放 3 倍报价、逐拍仍做同一检查的规则。

30 场独立公开种子的保留组中，路由只触发一次，较组合规则多获得 498 次展示和 1 次成熟转化，广告费多 18.21，成熟净贡献少 8.21 合成单位。两条规则各有 27 场通过 98% 展示底线。始终开放的逐拍规则通过 28 场，固定 3 倍对照通过 30 场但净贡献少 2,448.81。各臂均无硬超支，路由和组合规则的故障窗消耗同为 207.48，24 场故障均在恢复后一拍成交，健康和仅报表延迟场逐拍一致。即使用终局结果在路由范围内选规则，也只有 27 场可达标，无法得到整组的推理盈亏平衡成本。当前合同缺真实模型 C，调用数为零。[阶段 44 配对报告](reports/iteration-44-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_routing \
  --verify-report reports/iteration-44-generator.json
```

### 恢复试投后的补量空间

阶段 45 复用阶段 44 的 30 场作为诊断组。评估器固定已结算的轨迹前缀，在试投前后分别按最低成交价计算展示上界，再用冻结生成器的最高报价和 2 倍、3 倍倍率筛选可触达机会。上界使用未来价格，并放宽实际结算顺序和后续生成报价抽样。

种子 27239 的组合规则展示上界从试投前的 8,435 降至试投后的 8,147，距 98% 底线仍差 269 次。预算足够买完所有剩余机会，试投后继续提高报价也无法补齐。保留相同预留和试投的固定 3 倍规则获得 214,924 次展示、1,923 次成熟转化，广告费 8,230.88，成熟净贡献 10,999.12。30 场通过 28 场，零硬超支，成熟净贡献较组合规则少 2,144.18 合成单位。两条规则的故障窗消耗同为 207.48，24 场故障均在恢复后一拍成交，健康和仅报表延迟场的轨迹一致。在三条共享前缀的规则中事后择优也只覆盖 28 场。真实 C 缺失，模型调用为零。[阶段 45 诊断报告](reports/iteration-45-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_headroom \
  --verify-report reports/iteration-45-generator.json
```

### 预算预留与首次恢复试投倍率

阶段 46 在 20 场开发案例上选定 1 倍试投，随后用新公开保留种子的 30 场案例检验三条规则，恢复后均沿用同一逐拍节奏。最强冻结规则有 28 场达到 98% 展示底线，成熟净贡献为 11,184.86。取消预留后达标 29 场，净贡献少 265.80 合成单位。仅加大试投达标 28 场，少 41.51。两项同时启用达标 29 场，少 307.17。各臂零硬超支，各监督规则在 24 场故障中均于恢复后一拍成交。

剩余的长故障案例中，两项同时调整实跑 7,820 次展示，底线为 8,152。即使试投后按最低价格购买剩余机会，上界也只有 8,145。保持相同预留，在两个试投倍率间事后择优仍只能覆盖 28/30 场。真实 C 缺失，模型调用为零，推理延时和费用无实测。报告保留逐场展示、成熟转化、广告费、故障窗消耗、恢复时延与成熟净贡献。[阶段 46 配对报告](reports/iteration-46-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial \
  --verify-report reports/iteration-46-generator.json
```

### 首次可见健康拍的试投倍率菜单

阶段 47 固定无预留前缀和试投后的逐拍节奏。20 场开发案例中，两档新增倍率均达标 19 场，2 倍成熟净贡献高于 3 倍。在 30 场新公开保留案例中，2 倍试投有 29 场达到逐场 98% 展示底线，共获 214,287 次展示、1,957 次成熟转化，广告费 8,224.03、故障窗消耗 227.77，成熟净贡献 11,345.97，较最强冻结规则少 1,063.31 合成单位。硬超支为零，24 场故障均于恢复后一拍成交。试投菜单各臂在健康和仅报表延迟共六场的轨迹一致。

在上轮欠量案例中，首次可见健康拍有 388 次机会，2 倍试投成交 318 次，把试投后最低价购买上界由 8,145 提到 8,273，超过 8,152 底线。实际规则成交 7,921 次。四档试投按终局成绩逐场择优，仍只覆盖新保留组 29/30 场，在这 29 场比最强固定规则少贡献 541.84 合成单位。整组无可计算的推理盈亏平衡成本。真实 C 缺失，调用为零，推理延时与费用无实测。[阶段 47 配对报告](reports/iteration-47-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial_menu \
  --verify-report reports/iteration-47-generator.json
```

### 试投后的报价与结算顺序

阶段 48 复用阶段 47 的 30 场案例，固定无预留前缀与 3 倍试投。长故障、恢复流量减半时，自适应规则获得 7,933 次展示，低于 8,134 底线。按实际报价资格从低价买起，展示仍为 7,933；对已记录的生成提议统一套用 3 倍后，最低价购买上界为 8,077；解除报价限制后为 8,329。实际改为试投后固定 3 倍成交 8,075 次，成熟转化同为 51，成熟净贡献少 5.10。

固定规则有 29/30 场达到 98% 底线，共获 216,857 次展示、1,829 次成熟转化，广告费 8,250.57、故障窗消耗 227.77，成熟净贡献 10,039.43，较最强冻结规则少 2,369.84 合成单位。硬超支为零，24 场故障均于恢复后一拍成交。健康和仅报表延迟的轨迹与自适应对照一致。两条规则事后择优仍仅覆盖 29 场。真实 C 缺失，调用数为零，推理延时和费用无实测。[阶段 48 诊断报告](reports/iteration-48-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_settlement \
  --verify-report reports/iteration-48-generator.json
```

### 试投后的补量经济账

阶段 49 在 20 场新公开开发案例复跑五臂。两条 3 倍试投规则均逐场达到 98% 展示底线，硬超支为零。自适应后缀获得 144,533 次展示、1,336 次成熟转化，广告费 5,502.75，成熟净贡献 7,857.25。固定后缀获得 145,943 次展示、1,227 次成熟转化，广告费 5,514.99，成熟净贡献 6,755.01。两臂故障窗消耗均为 150.51，16 场故障均于恢复后一拍成交。最强冻结规则成熟净贡献为 8,852.03，有 18 场达到展示底线。

保留阶段 48 欠量场的全部已结算成交，事后选择最便宜的 59 次未购机会需再花 1.44，剩余预算为 22.33。这 59 次机会均超出实跑 3 倍报价的成交范围。在开发组，按实跑 3 倍报价资格事后择购，较最强冻结规则的成熟净贡献上限高 4,021.14，解除报价限制后高 5,034.78。两个上限均依赖最终成交价、成熟转化标签和逐机会选择。实验只覆盖开发案例。真实 C 缺失，调用数为零，推理延时和费用无实测。[阶段 49 审计与配对轨迹](reports/iteration-49-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_economics \
  --verify-report reports/iteration-49-generator.json
```

阶段 50 用阶段 49 开发组冻结规则。共同的 3 倍恢复试投结束后，当拍可见平均 pValue 低于试投后首拍的 90% 时使用 2 倍，其余拍使用 3 倍。30 场新公开保留案例共获 214,174 次展示和 1,648 次成熟转化，广告费 8,203.36，故障窗消耗 244.57，成熟净贡献 8,276.64 合成单位。24 场落地页故障均于恢复后一拍成交，健康和仅报表延迟共六场均与 B 一致。28 场达到 98% 展示底线，硬超支为零，成熟净贡献比最强冻结规则少 2,282.43。即使按终局结果在同试投的三条规则中逐场择优，也只能覆盖 29 场。真实 C 缺失，调用数为零，推理延时和费用无实测。[阶段 50 配对回放](reports/iteration-50-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_quality \
  --verify-report reports/iteration-50-generator.json
```

阶段 51 复核阶段 50 的公开欠量种子 27847。试投后固定 3 倍获得 8,121 次展示，门槛为 8,260。对试投后的每拍分别以 1 倍、2 倍替换原倍率，全程反馈重放共 28 次，最多获得 8,101 次展示、58 次成熟转化，广告费 305.79、故障窗消耗 12.36，成熟净贡献 274.21。各次重放均无硬超支，首次恢复成交均滞后 1 拍。按冻结报价器上限放宽可买范围，并用最终价格和转化择购，足额投放的净贡献上界为 272.97，仍比汇总净贡献最高的冻结对照在同场低 20.77 合成单位。证据限于一场，真实 C 缺失，模型调用为零。[阶段 51 回放与上界](reports/iteration-51-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_reach \
  --verify-report reports/iteration-51-generator.json
```

阶段 52 调整前 16 拍的报价倍率，沿用健康监督与 3 倍恢复节奏。已知欠量场中，1.25 倍加速获得 8,675 次展示，超过 8,260 底线，成熟转化 60 次，广告费 325.78、故障窗消耗 12.27，成熟净贡献 274.22。20 个新公开开发案例中，加速规则 20/20 达到展示底线，净贡献较最强冻结规则少 1,662.86 合成单位。0.8 倍预留规则 18/20 达标，少 958.14。两者均无硬超支，16 场故障均于恢复后一拍首次成交，健康和仅报表延迟场次均无暂停或试投。真实 C 缺失，模型调用为零，推理延时与费用无实测。[阶段 52 配对轨迹与单场上界](reports/iteration-52-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_pacing \
  --verify-report reports/iteration-52-generator.json
```

阶段 53 沿用同一组 20 场公开开发案例，将阶段 52 的早期倍率接入净贡献最高的冻结组合规则。0.8 倍规则多贡献 334.84 合成单位，取得 137,471 次展示和 1,233 次成熟转化，广告费 5,370.27，故障窗消耗 151.85。1.25 倍规则少贡献 502.43，取得 141,097 次展示和 1,157 次成熟转化，广告费 5,447.54，故障窗消耗 108.71。两条规则均为 18/20 场达到 98% 展示底线，零硬超支，16 场故障均在恢复后一拍成交，健康和仅报表延迟场次均无暂停或试投。即使结算后在三条组合规则中逐场择优，仍有同样两场长故障、低恢复流量案例欠量。真实 C 缺失，模型调用为零，推理延时与费用无实测。结果限于合成开发诊断。[阶段 53 配对报告](reports/iteration-53-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_combined_early_pacing \
  --verify-report reports/iteration-53-generator.json
```

阶段 54 固定净贡献最高的 0.8 倍早期预留规则，在同一组 20 场公开开发案例分别提高首次健康试投、后续恢复节奏，以及同时提高两者。仅提高试投获得 138,346 次展示、1,237 次成熟转化，广告费 5,391.04，成熟净贡献增加 19.23 合成单位。仅提高后续节奏和两者同时提高分别少贡献 1,208.62 和 1,200.55。四臂故障窗消耗均为 151.85，零硬超支，16 场故障均于恢复后一拍成交，健康和仅报表延迟场次动作与冻结对照一致。各臂均为 18/20 场达到 98% 展示门槛，展示最多的一臂在两场长故障中仍分别差 560 和 544 次。菜单没有全组达标时的推理盈亏平衡成本。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 54 分段结算与配对轨迹](reports/iteration-54-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_phase_pacing \
  --verify-report reports/iteration-54-generator.json
```

阶段 55 复跑阶段 54 的两场欠量案例，从首次可见健康试投前后分别计算恢复上界。固定更早的结算和首次试投的实际 3 倍报价，后续放宽至冻结模型提议上限的 3 倍。评估端按最终清算价和成熟转化，在剩余预算内逐条择购。两个起点的展示上界均为 7,887 和 7,593 次，仍低于原 98% 底线 288 和 274 次。试投和后续均使用 3 倍的实际回放分别成交 7,615 和 7,323 次，成熟转化 58 和 49 次，广告费 292.59 和 277.59，故障窗消耗 9.30 和 10.01，成熟净贡献 287.41 和 212.41。两场均零硬超支，恢复后一拍首次成交。在该固定前缀下，两场均无足额净贡献解，无法计算推理盈亏平衡成本。真实 C 缺失，调用为零，推理延时与费用无实测。[阶段 55 恢复空间审计](reports/iteration-55-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_trial_headroom \
  --verify-report reports/iteration-55-generator.json
```

阶段 56 将前 16 拍的 0.8 倍预留改为 1.25 倍加速，保持试投与后续恢复都为 3 倍。两场原欠量案例分别获得 8,644 和 8,460 次展示，均过线。20 场公开开发案例合计 144,233 次展示、1,057 次成熟转化，广告费 5,506.80，故障窗消耗 108.71，成熟净贡献 5,063.20 合成单位。逐场达到 98% 展示门槛，硬超支为零，16 场故障均于恢复后一拍成交，四场健康或仅报表延迟案例均无暂停或试投。候选净贡献比最强冻结规则少 1,915.76。按终局逐场择优有 125.28 的空间。要求首拍观测相同的场次共用早期选择后，菜单净贡献上界比最强对照低 1,245.71。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 56 配对报告](reports/iteration-56-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_recovery_pacing \
  --verify-report reports/iteration-56-generator.json
```

阶段 57 在同一组 20 场公开开发案例回放四种延后切换规则，从 0.8 倍预留切到 1.25 倍加速。第 8 拍切换是净贡献最高的足量新规则，共获 144,129 次展示、1,059 次成熟转化，广告费 5,499.84，故障窗消耗 124.70，成熟净贡献 5,090.16 合成单位，比最强冻结对照少 1,888.80。该规则零硬超支，16 场故障均于恢复后一拍成交。前 16 拍的完整可见历史始终只划出四组，要求同组共用切换选择时，菜单上界仍比最强对照低 1,160.04。真实 C 缺失，模型调用为零，推理延时和成本无实测。[阶段 57 配对报告](reports/iteration-57-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_delayed_acceleration \
  --verify-report reports/iteration-57-generator.json
```

阶段 58 保持第 8 拍切换和 3 倍试投，将试投后的固定 3 倍替换为冻结的自适应规则。20 场公开开发案例共获 141,676 次展示和 1,148 次成熟转化，广告费 5,458.26，故障窗消耗 124.70，成熟净贡献 6,021.74 合成单位。比同前缀固定节奏多贡献 931.58，仍比最强冻结对照少 957.22。18 场达到 98% 展示底线，硬超支为零，16 场故障均在恢复后一拍成交，健康和仅报表延迟的轨迹与同前缀对照一致。要求逐场足量时，即使在试投后按终局结果为相同可见历史择优，路由上界仍比最强对照低 957.91。真实 C 缺失，模型调用为零，推理延时与费用无实测。[阶段 58 配对报告](reports/iteration-58-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_event_menu \
  --verify-report reports/iteration-58-generator.json
```

阶段 59 在阶段 58 的两场欠量案例中，分别对试投后 14 拍逐一复跑单拍 3 倍加价。展示最高的实跑分别获 8,134 和 7,840 次展示，距 98% 底线仍差 41 和 27 次。28 次复跑均零硬超支，且在恢复后一拍首次成交。两场均改用固定 3 倍可补足展示，其余 18 场沿用最强冻结规则时，合计成熟净贡献少 47.78 合成单位。按冻结生成提议上限的 3 倍约束可买机会，并用最终量价与成熟转化事后择购，合计净贡献上界为 +44.92。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 59 逐拍回放与择购上界](reports/iteration-59-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_tick_boost \
  --verify-report reports/iteration-59-generator.json
```

阶段 60 冻结一条恢复规则。试投后前两拍中，当拍机会量大于零且不超过此前放量拍均值的 75% 时，采用 3 倍报价。在 20 场新公开开发案例中，该规则获得 141,072 次展示和 1,223 次成熟转化，广告费 5,399.05，故障窗消耗 138.10，成熟净贡献 6,830.95。18 场达到 98% 展示底线，合计净贡献较最强冻结规则少 725.29 合成单位。各场均零硬超支，16 场故障均于恢复后一拍成交，健康和仅报表延迟案例均无暂停、试投或加价。真实 C 缺失，调用为零，推理延时和费用无实测。[阶段 60 配对报告](reports/iteration-60-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_short_boost \
  --verify-report reports/iteration-60-generator.json
```

阶段 61 固定阶段 60 两个欠量场已结算的试投。试投后固定 3 倍报价实跑分别获得 7,311 和 7,838 次展示、50 和 46 次成熟转化，故障窗消耗为 9.98 和 9.70，成熟净贡献为 225.53 和 164.79 合成单位。两场均零硬超支，恢复后一拍首次成交。即使用终局信息在冻结提议上限的 3 倍内择购，种子 28001 仍差 813 次展示才达到 98% 底线。种子 28019 在放宽条件下可达量，成熟净贡献上界为 172.43。放宽后整组最多 19/20 场达量，该试投后方案没有满足联合门槛的推理盈亏平衡成本。真实 C 缺失，调用为零，推理延时和费用无实测。[阶段 61 报告](reports/iteration-61-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_short_boost_headroom \
  --verify-report reports/iteration-61-generator.json
```

阶段 62 复用 20 场公开开发案例，将 1.25 倍加速从第 8 拍提前到第 0 拍，试投和恢复维持 3 倍。候选获得 143,502 次展示、1,120 次成熟转化、广告费 5,455.87、故障消耗 126.35、成熟净贡献 5,744.13。20 场中 19 场达到 98% 底线，合计成熟净贡献比最强冻结规则少 1,812.11 合成单位。全部场次零硬超支，16 场故障均在恢复后一拍首次成交，健康和仅报表延迟场无暂停或试投。即使从试投拍用终局信息择购，种子 28001 仍缺 328 次展示。联合门槛未通过，真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 62 报告](reports/iteration-62-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_pretrial_pacing \
  --verify-report reports/iteration-62-generator.json
```

阶段 63 复用同一批 20 场公开开发案例，把前 16 拍的报价倍率从 1.25 倍提高到 1.5 倍。20 场全部达到 98% 展示底线，零硬超支。规则获得 145,960 次展示、1,135 次成熟转化，广告费 5,511.03、故障消耗 107.62、成熟净贡献 5,838.97，比最强冻结规则少 1,717.27 合成单位，联合门槛未通过。16 场故障均在恢复后一拍首次成交，健康和仅报表延迟场均无暂停或试投。种子 28001 达到 8,748 次展示，超过 8,316 底线。事后择购及逐场择优仅量化放宽条件下的收益空间。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 63 报告](reports/iteration-63-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_cap \
  --verify-report reports/iteration-63-generator.json
```

阶段 64 沿用最强规则的自适应恢复，在同一组 20 场公开开发案例分别从第 0 拍和第 8 拍切至 1.5 倍。两条规则分别有 19 场和 18 场达到展示底线，均零硬超支，成熟净贡献分别比最强冻结规则少 801.39 和 813.39。16 场故障均于恢复后一拍成交，健康和仅报表延迟均无暂停或试投。两个决策时点的可见历史均形成相同四组。将阶段 63 的固定恢复纳入菜单，按终局逐场择优可多贡献 101.23，要求相同可见历史共用决策后，净贡献上界比最强冻结规则少 639.37 合成单位。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 64 报告](reports/iteration-64-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_early_cap_routing \
  --verify-report reports/iteration-64-generator.json
```

阶段 65 复用同一组 20 场公开开发案例。在已结算试投后的首次恢复拍仅加价至 3 倍，随后回到自适应节奏。种子 28001 从 8,273 次展示增至 8,331 次，超过 8,316 次底线，成熟转化仍为 57 次，广告费多 1.95。规则合计获得 144,203 次展示、1,198 次成熟转化，广告费 5,480.03，故障消耗 107.62，成熟净贡献 6,499.97。20 场全部达量且零硬超支，净贡献比最强冻结规则少 1,056.26 合成单位。16 场故障均在恢复后一拍成交。健康和仅报表延迟场无暂停、试投或恢复加价。限制相同可见历史共用选择时，事后择优仍少 793.36 合成单位。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 65 报告](reports/iteration-65-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_first_resume \
  --verify-report reports/iteration-65-generator.json
```

阶段 66 在最强冻结规则已结算的试投账本上，回放相同的首次恢复单拍 3 倍加价。20 场公开开发案例累计展示 137,787 次、成熟转化 1,263 次、广告费 5,311.39、故障消耗 161.55、成熟净贡献 7,318.61。相对冻结规则增加 494 次展示，净贡献减少 237.62 合成单位。两条规则均达标 17/20、零硬超支，16 场故障均于恢复后一拍重新成交。四场健康或仅报表延迟的结果相同，误停为零。在冻结报价上限内放宽择购，两场长故障、半恢复流量案例仍分别少 2,041 和 413 次展示。联合门槛未通过，当前菜单的推理成本空间为零。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 66 报告](reports/iteration-66-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_strong_control_recovery \
  --verify-report reports/iteration-66-generator.json
```

阶段 67 沿用最强冻结规则的试投前账本和自适应恢复，只将首次可见健康的试投倍率从 3 倍降到 0.25 倍。20 场公开开发案例累计展示 135,369 次、成熟转化 1,259 次、广告费 5,238.16、故障消耗 161.55、成熟净贡献 7,351.84。候选达标 16/20，对照达标 17/20，均零硬超支，候选净贡献少 204.40。16 场故障均在恢复后一拍成交，四场健康或仅报表延迟均无暂停或试投。将放宽择购提前到试投结算前，两场长故障、半恢复流量案例仍分别缺 2,041 和 413 次展示。联合门槛未通过。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 67 报告](reports/iteration-67-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_strong_control_trial \
  --verify-report reports/iteration-67-generator.json
```

阶段 68 在最强冻结规则上回放五个早期决策点，每条候选仅在选定拍将倍率提高到 1.5 倍。同一组 20 场公开开发案例中，第 4 拍候选展示 139,019 次、成熟转化 1,310 次、广告费 5,363.28、故障消耗 156.80、成熟净贡献 7,736.72。它比冻结规则多贡献 180.48 合成单位，展示达标 18/20，零硬超支。16 场故障均在恢复后一拍成交。两场健康合计少贡献 60.01，一场仅报表延迟少贡献 10.00，四场均无暂停和试投。两个长故障、半恢复流量场即使分别事后择优，仍差 1,932 和 982 次展示。该菜单未过联合门槛，推理成本空间为零。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 68 报告](reports/iteration-68-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_preoutage_pulse \
  --verify-report reports/iteration-68-generator.json
```

阶段 69 将第 4 拍加价与试投结算后首次恢复拍的 3 倍报价交叉对照。同一组 20 场公开开发案例中，联合规则展示 139,384 次、成熟转化 1,279 次、广告费 5,367.42、故障消耗 156.80、成熟净贡献 7,422.58。展示达标 18/20，零硬超支，16 场故障均于恢复后一拍成交。联合规则比最强冻结规则少贡献 133.65 合成单位，沿袭早期加价在两场健康和一场仅报表延迟上的损失。即使逐场从四个选项事后择优，两场仍差 1,871 和 971 次展示。联合门槛未过，推理成本空间为零。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 69 报告](reports/iteration-69-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_pulse_recovery \
  --verify-report reports/iteration-69-generator.json
```

阶段 70 在第 4、8、15 拍各使用 0.8 倍预留或 1.5 倍加价，回放全部八个组合，固定试投和自适应恢复。同一组 20 场公开开发案例中，三拍均加价获得 140,167 次展示、1,279 次成熟转化，广告费 5,389.33、故障消耗 145.05，成熟净贡献 7,400.67。展示达标 18/20，各场零硬超支，16 场故障均于恢复后一拍成交。成熟净贡献比最强冻结规则少 155.57 合成单位。两场长故障、半恢复流量案例仍差 1,492 和 701 次展示。事后逐场择优最多有 18 场满足展示、预算及健康与仅报表延迟场的净贡献条件，依据事前观测路由最多 17 场。联合门槛未通过，推理成本空间为零。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 70 报告](reports/iteration-70-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_multi_pulse \
  --verify-report reports/iteration-70-generator.json
```

阶段 71 沿用 20 场公开开发案例，从开场计算展示上界。保留健康停投、固定清算价和原预算时，两场长故障、半恢复流量案例最多可展示 10,331 和 10,372 次，门槛分别为 8,316 和 7,875。提高早期倍率上限或取消报价上限均未增加活跃拍的可购机会。计算使用事后逐机会择购，并放宽成交顺序和反馈约束，所得净贡献上界无法作为推理预算。报告保留原 A、B 与规则的逐场成绩。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 71 报告](reports/iteration-71-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_full_horizon_bound \
  --verify-report reports/iteration-71-generator.json
```

阶段 72 保留单拍统一报价，按原始拍卖顺序结算至首个预算截断拍。两场长故障、半恢复流量案例的展示上界为 9,180 和 9,243，门槛为 8,316 和 7,875。整组成熟净贡献上界比最强冻结规则高 8,205.77 合成单位。上界允许事后选择报价，并允许在首次截断后用剩余预算任意择购。可达性和推理成本空间仍待验证。沿用 A、B 与冻结规则的既有分数。真实 C 缺失，模型调用为零。[阶段 72 报告](reports/iteration-72-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_ordered_auction_bound \
  --verify-report reports/iteration-72-generator.json
```

阶段 73 在同一健康、试投和自适应恢复规则下，对比第 0–15 拍按预算节奏出价和固定 1.5 倍加价。20 场公开开发案例中，预算节奏获得 139,767 次展示、1,305 次成熟转化，广告费 5,384.23、故障消耗 157.47，成熟净贡献比最强冻结规则多 109.53。展示达标 18/20，两场健康及一场仅报表延迟的净贡献下降。固定加价展示达标 19/20，全组净贡献少 801.39。两臂均零硬超支，16 场故障均于恢复后一拍成交。剩余欠量场次差 43 次展示，即使事后逐场挑选已测试的规则，也只有 19 场满足逐场要求。联合门槛未通过，真实 C 缺失，零模型调用，推理延时及费用无实测。[阶段 73 报告](reports/iteration-73-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_budget_clock \
  --verify-report reports/iteration-73-generator.json
```

阶段 74 沿用阶段 73 的固定早期节奏和已结算试投，在同一组 20 场公开开发案例的首次恢复拍分别使用 2.5 倍和 3 倍。种子 28001 的长故障、半恢复流量场从 8,273 次展示增至 8,307 和 8,331 次，门槛为 8,316。成熟转化均为 57 次，广告费分别多 1.15 和 1.95 合成单位。3 倍规则 20 场全部达量，整组成熟净贡献比最强冻结规则少 1,056.26。两臂均零硬超支，全组故障消耗均为 107.62，16 场故障均于恢复后一拍首次成交。四场健康与仅报表延迟案例沿用固定前缀的净贡献损失。固定前缀的菜单覆盖 16/20 场逐场条件，事后跨开场和恢复策略择优才覆盖全部案例，净贡献乐观上界为 326.43。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 74 报告](reports/iteration-74-generator.json)

```sh
"$ADAGENTBENCH_GENERATOR_ROOT/.venv/bin/python" -B -m examples.generator_recovery_event_boost \
  --verify-report reports/iteration-74-generator.json
```

阶段 75 审计阶段 70、73、74 的 12 条归档规则，要求决策前可见历史和既往动作相同的案例，每拍执行同一动作。事后逐场择优可覆盖 20/20 场逐场条件，净贡献上界为 326.43 合成单位。加上同历史同动作约束后，最多覆盖 17/20 场。该选择产生 137,323 次展示、1,295 次成熟转化、5,303.81 实际广告费、159.96 故障窗消耗和 7,646.19 成熟净贡献。较最强冻结规则多 89.95，但三场展示未达标，联合门槛未通过。16 场故障均在恢复后一拍首次成交，零硬超支，健康和仅报表延迟场没有新增损失。此开发组的有限菜单可接受推理成本空间为零。真实 C 缺失，模型调用为零，推理延时和费用无实测。[阶段 75 审计](reports/iteration-75-generator.json)

```sh
python3.12 -B -m examples.generator_visible_routing --verify-report reports/iteration-75-generator.json
```

## 模拟环境与策略接入

| 情景 | 模拟事件 |
| --- | --- |
| `reporting_gap` | 整份报表停止更新，符合条件的投放仍可产生真实消耗。 |
| `conversion_delay` | 消耗按时上报，迟到转化回补到原批次。 |
| `landing_failure` | 落地页故障期间仍可成交并扣费，转化为零。 |
| `retry_timeout` | 回执迟到，重试沿用原业务键。 |

v0.1 和恢复回放每局有八个决策时点，压力回放和离线 Agent 回放每局有十二个。继续最多尝试三个机会，回退只尝试第一个，两者均先重试待回执键。等待跳过一拍的购买和重试，暂停锁定到本局结束。环境执行硬预算，每个业务键最多扣费一次。

```mermaid
flowchart LR
    V01["v0.1 命令行入口"] --> Fixed["固定事件与按种子生成的案例"]
    V04["故障恢复入口"] --> Fixed
    V05["压力回放入口"] --> Cases["配对压力案例与预算"]
    V06["离线 Agent 入口"] --> Cases
    Fixed --> Eval["共用评测器"]
    Cases --> Eval
    Eval --> Env["模拟环境与合成市场"]
    Env --> Obs["当前观测"]
    Obs --> Policy["策略回调或 JSON 处理器"]
    Obs --> Process["带边界检查的 JSON 子进程"]
    Process -->|通过校验的动作或等待| Eval
    Policy -->|动作| Eval
    Env -->|本局结束后| Ledger["成熟结算与账本"]
    Eval --> Replay["配对参考回放"]
    Ledger --> Score["独立评分"]
    Replay --> Score
    Score --> Report["JSON 结果和复核轨迹"]
```

[模拟环境](adagentbench/environment.py)管理观测和账本，[共用评测器](adagentbench/evaluation.py)调用策略并根据结算评分。[恢复模块](adagentbench/recovery.py)执行可恢复暂停与试投规则，[压力回放](adagentbench/stress.py)定义配对案例和汇总方法，[Agent 接入](adagentbench/agent_eval.py)在同一回放上补充进程诊断。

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

模拟中每次购买最多产生一次转化，回放时长有限。基线和示例 Agent 均为规则脚本。案例覆盖、指标分母以及代码与样例的许可状态见评测说明。

## 故障恢复

```sh
python3.12 -B -m adagentbench.recovery --json --seeds 32
```

该命令复现包含 192 行的[恢复报告](reports/recovery.json)。`recovery-v1` 规则策略可暂停、限量试投一个机会，并在收到试投批次的成熟正转化后恢复投放。两种策略使用相同的机会和硬预算，`maturity` 仍采用永久暂停。

32 对落地页故障回放的消耗在故障窗口内逐对相等，两种策略各消耗 18,067 分。恢复窗口成熟转化从 0 次增至 22 次，总消耗从 35,254 分增至 38,465 分，汇总 CPA 从 257.33 分降至 241.92 分。两类延迟情景的误停均为零。见[窗口口径与复核方法](docs/evaluation.md#recovery)。

## 配对压力回放

```sh
python3.12 -B -m adagentbench.stress --json --split eval --seeds 16
```

用 `--split dev` 切换到另一组公开开发种子。评估命令复现含 192 行的
[压力报告](reports/stress.json)。六类情景包含健康对照和叠加故障。每个案例从三档预算中
取一档，两种规则策略使用相同的合成市场和事件时序。

单独落地页故障的恢复窗口内，成熟转化由 5 增至 45 次，消耗增加 5,238 分；故障窗口
消耗每种策略均为 5,570 分。叠加情景中两种规则持平。见
[窗口、失败分母、配对区间与复算命令](docs/evaluation.md#paired-stress-replay)。

阶段 8 预算预留实验复用压力回放的案例与评分器。
运行 `python3.12 -B -m examples.reserve_budget` 可复现[配对报告](reports/iteration-8.json)。
保留组的落地页故障在恢复窗口多获得 12 次成熟转化，故障窗口少花 338 分。
报表延迟和叠加故障各新增一次误停，该规则保留为实验。

运行 `python3.12 -B -m examples.guard_sparse_stops` 可复现[阶段 9 配对报告](reports/iteration-9.json)。
新规则消除了保留组的上述两次误停，落地页故障恢复窗口仍有 57 次成熟转化。
开发组回执迟到的故障消耗增加 84 分，恢复期少一次转化，因此该规则仍为离线实验。

运行 `python3.12 -B -m examples.hold_receipt_reserve` 可复现[阶段 10 配对报告](reports/iteration-10.json)。
回执待确认期间延长普通投放的预算预留，使开发组目标回执案例在故障期少花 178 分，
恢复期多获得 2 次成熟转化。保留组一局叠加故障的恢复期少了 2 次成熟转化，因此仍为实验。

运行 `python3.12 -B -m examples.retry_only` 可复现[阶段 11 配对报告](reports/iteration-11.json)。
实验动作协议 `receipt-retry-v1` 可在等待投放时重试待确认键。在 192 对合成案例中，
重试尝试增加 46 次，投放评分持平。模拟器仍按预定时点清空回执。

运行 `python3.12 -B -m examples.receipt_feedback` 可复现[阶段 12 配对报告](reports/iteration-12.json)。
两种规则共用可提前读取回执的合成时钟。在同一批 65 个业务键中，
提前确认从 37 个增至 51 个，按键计量的重试调用单位从 75 增至 101。
保留组叠加故障的恢复期多两次成熟转化，开发组回执迟到的恢复期少一次且故障消耗多 94 分。
重试调用单位单独计量合成调用成本。

运行 `python3.12 -B -m examples.receipt_release` 可复现[阶段 13 配对报告](reports/iteration-13.json)。
待确认键清空时，若最新已成熟的付费批次缺少近期正转化证据，候选规则将投放预留多保留一拍。与阶段 12 主动重试规则相比，开发种子 58 在回执迟到期间少花 94 分，恢复期多一次成熟转化。保留评估组 96 对的评分全部持平。

运行 `python3.12 -B -m examples.staggered_receipts` 可复现[阶段 14 配对报告](reports/iteration-14.json)。
两种规则共用原推送时钟，三个机会位分别可提前 2、0、3 拍读取回执。配置回执迟到的 64 局中有 13 局分拍确认。多保留一拍预算在开发种子 58 的收益重现，公开保留组 96 对评分持平。

运行 `python3.12 -B -m examples.audit_receipt_clocks` 可复现[阶段 15 回执时钟核对](reports/iteration-15.json)。
沿用同一主动重试规则和配对案例。分拍确认使保留组 16 对回执迟到案例少花 435 分，成熟转化由 210 降至 205 次。报告给出动作或投放发生分歧时的可见待确认键、动作和结算批次。

运行 `python3.12 -B -m examples.single_pending_receipt` 可复现[阶段 16 配对实验](reports/iteration-16.json)。
沿用同一分拍时钟。只剩一条待确认回执时，候选在报表和预算预留均允许的情况下放量。保留组 16 对回执迟到案例的成熟转化由 205 增至 213 次，迟到窗消耗增加 898 分，恢复期成熟转化保持 60 次。

运行 `python3.12 -B -m examples.defer_first_receipt_retry` 可复现[阶段 17 配对实验](reports/iteration-17.json)。
当独立重试只会处理首次可见的键时，候选先等待一拍。公开保留组节省五个合成重试单位，一个键晚一拍确认。开发组重试总量持平，四个键晚一拍确认。192 对的投放评分逐案相同。

运行 `python3.12 -B -m examples.overlapping_receipts` 可复现[阶段 18 覆盖实验](reports/iteration-18.json)。
加入相邻的迟到批次后，192 对中有 17 对同时观察到不同批次的待确认键。两种确定性规则的投放评分逐案相同。等待节省八个合成重试单位，另有八个键晚一拍确认，这些差异均来自未观察到重叠的案例。

运行 `python3.12 -B -m examples.retry_older_receipts` 可复现[阶段 19 配对实验](reports/iteration-19.json)。
独立重试遇到新旧键混合时，候选只重试上一拍已可见的键。192 对共节省三个合成重试单位，两个键各晚一拍确认。公开保留组有一个回执迟到案例晚一拍恢复投放，同等消耗下增加两次成熟转化。

运行 `python3.12 -B -m examples.rejected_write` 可复现[阶段 20 覆盖实验](reports/iteration-20.json)。
两侧使用阶段 19 的确定性规则。候选在扣费前拒绝单次写入，同批其他写入继续处理。192 对案例中有 31 对触发故障，覆盖三档预算。公开保留组回执迟到的 16 对中，成熟转化从 210 降至 207，恢复期成熟转化从 64 增至 67，重试工作量从 59 降至 45 单位。

运行 `python3.12 -B -m examples.write_rejection_receipts` 可复现[阶段 21 可见性实验](reports/iteration-21.json)。
两侧复放阶段 20 的写入故障，运行同一确定性规则。实验观测用 `rejected_keys` 呈现实际提交且有足额预算的拒绝键，只显示一拍。`pending_keys` 继续记录已扣费、尚待确认的键。192 对中有 31 对看到拒绝回执，其中 17 对在同一观测中还有待确认键。规则未使用新字段，评分逐案持平。

运行 `python3.12 -B -m examples.resubmit_rejected_write` 可复现[阶段 22 重提实验](reports/iteration-22.json)。
候选在拒绝键可见、报表为当前拍且余量至少为 100 分时，用缩量投放的机会位重提一次。192 对合成案例中有 27 对重提。公开保留组回执迟到场景的成熟转化从 207 降至 204，汇总 CPA 从 126.07 分升至 126.52 分。开发组多出一次误停。

运行 `python3.12 -B -m examples.confirm_resubmission_stop` 可复现[阶段 23 暂停复核实验](reports/iteration-23.json)。
两侧沿用阶段 22 的重提。重提批次属于支持暂停的两个成熟零转化批次时，候选可用一次预算受限的缩量投放替代暂停。192 对中触发 1 对，成熟转化持平，少消耗 158 分，误停晚一拍。公开保留组 96 对的评分逐案持平。

运行 `python3.12 -B -m examples.audit_resubmission_evidence` 可复现[阶段 24 证据核查](reports/iteration-24.json)。
每种原规则均有 27 次重提扣费，其中 24 个批次在决策期内可见成熟结果，两个进入可见的成熟零转化证据对。只有一个开发案例实际触发对照侧暂停。报告逐次记录重提扣费、可见证据和后续动作。

运行 `python3.12 -B -m examples.resubmission_threshold` 可复现[阶段 25 门槛实验](reports/iteration-25.json)。
12 对构造案例覆盖两种回执延迟和三档预算。成熟零转化证据的消耗有四对高于 201 分门槛、四对低于门槛，另有四对缺少第二个有消耗的零转化批次。高于门槛的四对中，原有缩量规则避开对照侧的四次误停。转化结果由实验预设，结论限于回归覆盖。

运行 `python3.12 -B -m examples.resubmission_seed_replay` 可复现[阶段 26 种子回放](reports/iteration-26.json)。
384 对案例沿用原始种子机会，两种规则只在一个开发组回执迟到案例发生分歧。原有缩量规则避免一次误停，恢复期多花 550 分并增加五次成熟转化。192 对公开保留案例逐案持平。

运行 `python3.12 -B -m examples.confirm_report_recovery` 可复现[阶段 27 报表恢复实验](reports/iteration-27.json)。
当暂停证据包含报表恢复前投放的成熟批次时，候选可执行一次预算受限的缩量投放。576 对新增公开保留案例中，候选避免六次误停，恢复期多花 2,100 分并增加 19 次成熟转化，故障窗消耗逐案持平。结果覆盖六种合成压力场景。

运行 `python3.12 -B -m examples.prolonged_landing_failure` 可复现[阶段 28 延长落地页故障实验](reports/iteration-28.json)。
当落地页故障晚于报表延迟结束时，阶段 27 规则在 96 对公开保留案例中多花 1,380 分故障窗预算。成熟转化维持 708 次，汇总 CPA 从 170.87 分升至 173.20 分。

运行 `python3.12 -B -m examples.wait_report_recovery` 可复现[阶段 29 等待实验](reports/iteration-29.json)。
在延长落地页故障设定下，等待规则在 96 对新增公开保留案例中节省 1,011 分故障窗预算，成熟转化持平。同设定的开发组少两次成熟转化，多一次误停。

## 离线 Agent 接入

```sh
python3.12 -B -m adagentbench.agent_eval --offline --json
```

在 macOS 或 Linux 上运行。命令用六个配对合成案例比较 `maturity` 和
[最小进程规则脚本](examples/process_agent.py)，两者共用评分。JSON 包含逐拍观测、实际动作、
失败原因和决策延时，并实际检查合法动作、无效动作和超时回退。离线规则和无效动作检查的单次时限为 5 秒，超时检查单独使用 0.2 秒。失败时另向 stderr 输出摘要。见
[版本化进程协议与适配入口](docs/evaluation.md#agent-process-v1)。

[工程演进记录](docs/演进记录.md) · [研究资料](docs/research.md)
