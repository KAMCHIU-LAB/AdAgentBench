# 研究核查记录

## 2026-12-29 · 阶段 57 可见历史与论文对照

GRM 按报价倍率预测未来成本与价值。第 57 阶段采用相同结算前缀，比较延后加速的实际配对结果，以及相同可见历史共用一个决策后的事后上界。报告使用合成账本，未训练响应预测器。实现边界与 Pinterest 的低频控制器调参、AIGB-R1 的策略条件输入和 ADAGE 的动作条件环境预测一并记录在架构说明中。[GRM](https://arxiv.org/html/2605.27811v1) · [架构与近期工作](agent-bidding.zh-CN.md) · [第 57 阶段报告](../reports/iteration-57-generator.json)


## 2026-12-29 · 阶段 56 早期加速与可见信息约束

- 2026-12-29 用内置搜索核对 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。借鉴在固定倍率下分别度量流量、费用和价值的方法，将早期倍率与恢复倍率分开验证。本项目使用单席固定清算价的配对回放，保留冻结出价器及反馈。事后菜单还要求首拍观测完全相同的案例共用早期选择，以估计仅用该观测的确定性路由上界。最终价格和成熟转化仅用于评估。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 55 首次可见健康试投的恢复上界

- 2026-12-29 用内置资料入口复核 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文按报价倍率拆分未来流量、成本与价值。本轮沿用指标拆分，在固定价格的单席合成市场保留同一已结算前缀，用首次可见健康拍的实际最高报价和后续冻结提议上限定义事后可购买集合。评估使用最终清算价和成熟转化，无需预测器或滚动优化器。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 54 首次健康试投与后续节奏

- 2026-12-29 经内置搜索核对 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。采用论文按倍率分开度量流量、费用和价值的方法，将首次可见健康拍与后续自适应节奏拆作配对消融。本轮在固定清算价的单席合成市场重跑各臂反馈和结算，没有引入论文的预测器与滚动优化器。成熟转化和按其计算的最优菜单只用于事后评分。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 53 冻结组合规则的早期节奏

- 2026-12-29 通过内置检索核对 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。借鉴按报价倍率分开衡量流量、成本和价值的做法，将已定的两个倍率分别接入冻结组合规则，实际重跑反馈和结算。沿用单席固定价格合成市场及相同开发案例，采用逐场展示、硬预算和成熟净贡献联合判定，清算价格和成熟转化只进入事后评估。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 52 恢复前的早期节奏

- 2026-12-29 通过内置搜索核对 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。原文按出价倍率估计流量、成本和价值的响应。本轮借鉴指标拆分，直接在冻结的单席固定价合成市场用 0.8、1 和 1.25 倍度量早期节奏对反馈与试投后预算的影响，保留原报价器、健康权限和结算。清算价和成熟转化只供事后评分及上界计算，沿用本项目的逐场展示门槛和合成净贡献。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 51 冻结报价上限下的补量空间

- 2026-12-29 通过内置资料入口复核 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。借鉴分别衡量倍率对流量、费用和价值的响应，在单席固定清算价市场中每次下调一拍的倍率，实际重跑后续反馈和结算。另以冻结权重中的提议上限约束事后购买上界。该合成诊断保留冻结报价器，价格与成熟转化只用于终局上界计算。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 50 试投后的可见价值节奏

- 2026-12-29 用内置搜索复核 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文从历史条件预测不同倍率的未来流量、成本和价值响应。本轮只采用区分流量、成本与价值的验收方法，在单席固定清算价中检验用当前机会平均 pValue 调节恢复倍率的简单规则，沿用冻结生成器与原账本。后续价格和成熟转化只进入终局复核，规则未引入响应预测器或优化器。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 49 恢复补量经济上界

- 2026-12-29 用内置搜索复核 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。原文按单一报价倍率联合预测流量、成本和价值，并讨论逐拍控制的差距。本轮借鉴分开核算流量、费用和成熟价值，在固定试投前缀和单席固定清算价上计算补量最低费用与净贡献上界。最优子集直接使用事后量价和转化，供评估器量化余量，未引入论文的预测器、控制器或竞赛计分。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 48 恢复报价与结算顺序

- 2026-12-29 使用内置搜索核查 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文按同一报价倍率描述流量、成本与价值响应，并比较单倍率和滚动优化。本轮借鉴响应拆分，针对固定价格的单席合成市场，按同一试投前缀比较报价可达性、最便宜排序和实跑结算，并实际执行 3 倍的逐拍对照。结算后的价格只供审计，生成提议固定的松弛仅解释已经发生的路径；继续沿用原冻结报价器和合成账本。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 47 首次可见健康拍的试投响应

- 2026-12-29 通过内置搜索复核 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文随倍率分别估计流量、成本及价值，用于处理多个约束。本轮在相同可见健康观测和结算前缀上，直接用冻结生成器和实际竞价结算测量单拍倍率的成交、费用和成熟转化，再检查共享逐拍后缀的整局展示与净贡献。单席固定清算价、未来成熟账本仅供评估器使用，未引入论文的响应预测、控制器或竞赛计分。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 46 恢复试投与预算预留

- 2026-12-29 通过内置搜索核查 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，DOI 10.1145/3770855.3817847。原文用历史条件下的响应曲线分别描述报价倍率对流量、累计成本和价值的影响。本轮借鉴这一变量拆分，用配对消融隔离故障前预留和首次可见健康拍的试投倍率，由同一个逐拍规则处理后续恢复。实验继续使用单席合成市场和冻结结算；未来价格仅用于事后展示上界，未引入论文的预测器、优化器或竞赛计分。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 45 恢复试投后的补量空间

- 2026-12-29 通过内置搜索核对 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文以倍率为变量分别估计后续流量、成本与价值，并从单倍率和逐拍控制的适用范围解释约束。阶段 45 固定单席合成市场的已结算前缀，分别核算剩余流量、预算下最低价购买数和生成出价的最大可触达量，再实跑一次共享试投的固定倍率。未来量价只供评估器计算上界，实行出价仍使用冻结生成器的可见输入，未引入论文的预测或优化器。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 44 恢复节奏触发

- 2026-12-29 按恢复期倍率和预算节奏重新用内置搜索核查 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》，采用 2026-05-27 提交的 v1（KDD 2026，DOI 10.1145/3770855.3817847）。论文按报价倍率分别估计未来流量、成本和价值，再做滚动优化。本轮沿用区分流量和预算余量的思路，把试投后首拍的可见量与既往平均量比较，再与剩余预算和时间联合触发；实际竞价为单席合成回放，按已见信号选两条冻结规则，没有引入论文的响应预测或优化器。开发组与新公开保留组分离，终局只用于评分和事后菜单上界。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 43 恢复报价上限

- 2026-12-29 通过内置搜索核查 Yang、Zuo 与 Kim 的《Constrained Auto-Bidding via Generative Response Modeling》v1，2026-05-27 提交，KDD 2026，DOI 10.1145/3770855.3817847。论文把流量、成本和价值随倍率变化的响应分开，并比较统一倍率与逐拍控制。本轮据此固定试投前缀，分别测恢复试投和试投后倍率对预算、展示及成熟净贡献的影响，也从账本区分被硬预算拒绝的机会。实验使用固定价格的单席合成市场和已有冻结生成器，未借用论文的流量预测、解析控制器或竞赛评分来估计合成净贡献。[论文原文](https://arxiv.org/abs/2605.27811v1)

## 2026-12-29 · 阶段 42 预算预留与恢复试投

- 2026-12-29 用内置搜索复核 Dündar、Abou Nabout 与 Skiera 的《Getting the pace right》，IJRM 43(3)，2026 年 9 月，DOI 10.1016/j.ijresmar.2025.09.006。原文在三个广告活动数据集上比较按时间和按流量分配预算的节奏规则，分别评估触达和净收益。本轮借鉴预算跨时段分配与双指标验收，将前半程预算预留和恢复时的出价分开做消融。冻结单席合成竞价、滞后一拍的健康信号与成熟账本用于本轮复算，研究中的广告数据和盈利优化器均未引入。[期刊原文](https://www.sciencedirect.com/science/article/pii/S0167811625000850)

## 2026-12-29 · 阶段 41 逐拍恢复节奏

- 核查 Dündar、Abou Nabout 与 Skiera 的《Getting the pace right》期刊原文，IJRM 43(3)，2026 年 9 月刊，DOI 10.1016/j.ijresmar.2025.09.006。原文比较按时间和流量分配预算的规则，在三个广告活动数据集上做反事实分析，并分别衡量触达与盈利。本轮采用流量调整预算节奏的思路，仅使用可见当拍量和历史参考量，冻结阈值后在独立合成种子评估展示和净贡献。实验使用冻结单席竞价与试投后的离散倍率，未引入论文的流量预测、优化器或广告活动数据。[期刊原文](https://www.sciencedirect.com/science/article/pii/S0167811625000850)

## 2026-12-29 · 阶段 40 恢复后补量

- 核查 Dündar、Abou Nabout 与 Skiera 的《Getting the pace right》，IJRM 43(3)，2026 年 9 月刊，DOI 10.1016/j.ijresmar.2025.09.006。论文对照按时间及流量分配的节奏，并分别考察触达与盈利。本项目借鉴分开衡量投放量和净贡献、固定简单策略对照的方法。其反事实研究使用三个广告活动数据集，本实验使用固定成交价的合成市场，只改变探测恢复确认后的出价倍率，没有采用论文的预算优化器或数据。[作者机构记录](https://research.wu.ac.at/en/publications/getting-the-pace-right-performance-of-budget-allocation-heuristic/) · [期刊书目与摘要](https://ideas.repec.org/a/eee/ijrema/v43y2026i3p693-712.html)

## 2026-12-29 · 阶段 38 模型运行证据

- 2026-12-29 核查 Harness-Bench v1（2026-05-27）。原文在相同任务、预算和协议下执行模型与框架组合，保存轨迹、用量与校验结果。本项目只比较两场共享报价器的逐拍投放监督，继续以原运行轨迹与用量支持 C 的归因。当前两场均缺获授权的离线模型入口，采用冻结 A/B 的复算结果并将 C 记为缺失。[原论文](https://arxiv.org/abs/2605.27922v1)
- 同日核对 Hyper-τ 上游 README 的运行合同 v7 和发布页，页面无发布条目。上游每次执行保存完整事件流和最终评分，本项目保存逐拍观测、生效动作与结算。阶段 38 沿用现有合成合同和已有规则诊断归档，等待相同条件下真实模型的轨迹。[上游说明](https://github.com/sierra-research/hyper-tau-bench) · [发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 37 同场模型对照延期

- 2026-12-28 复核 Harness-Bench v1（2026-05-27）。原文在共享环境、预算和协议下比较已实际运行的模型与框架组合，并保留执行轨迹、用量和核验器输出。本项目比较相同冻结出价器上的逐拍监督，采用原运行证据支持归因的做法，本轮仅复算既有轨迹，C 保持缺失。[原论文](https://arxiv.org/abs/2605.27922v1)
- 同日核对 Hyper-τ 仓库说明及发布页。仓库说明标注评分口径 1.0.2、构建运行合同 v7，并区分运行事件流和最终评分。发布页当时无条目。本项目只做两场合成竞价监督，沿用已冻结合同和独立归档，不引入上游的客户服务任务或执行框架。[上游说明](https://github.com/sierra-research/hyper-tau-bench) · [发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 36 监督接入配置核验

- 2026-12-28 核查 Harness-Bench v1（2026-05-27）。原文在共有任务环境、预算和协议下比较模型与运行框架的组合，记录执行轨迹、用量和核验器输出。本项目只重放两场冻结竞价中已保存的生效动作，采用逐场检查监督接入配置的做法。实测模型身份、延时和费用仍由原运行提供证据。[原论文](https://arxiv.org/abs/2605.27922v1)
- 同日复查 Hyper-τ 发布页，当日无发布条目。本项目沿用阶段 32 核查的上游运行合同 v7 所采用的版本标识思路。复算只接受现有监督进程协议声明，继续读取带早期本地启动参数的旧报告，复算过程不使用启动参数。[发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 35 监督决策状态核验

- 2026-12-28 核查 AD-Bench v2（2026-06-22）。原文重放专家工具轨迹以重算答案，并单独评估轨迹覆盖。本项目重放的是两场合成竞价，按报告声明的监督接入方式检查逐拍状态，再复算动作及结算。模型调用证据仍来自原运行。[原论文](https://arxiv.org/abs/2602.14257v2)
- 同日复查 Hyper-τ 发布页，当日无发布条目。沿用阶段 32 核查的构建运行合同 v7 对事件流与模型路由的区分，本轮沿用已有 Python 和 JSON 监督接口，无需增加协议版本。[发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 34 监督器初始化失败

- 2026-12-28 核查 Trial by Trace v1（2026-10-23）。原文分开评估任务表现和运行框架可靠性。本项目只在两场冻结竞价中记录监督工厂初始化失败，保留同场对照和其他已执行的监督轨迹供复算。初始化失败的场次没有监督决策调用。[原论文](https://arxiv.org/abs/2610.32285v1)
- 同日核查 Python 3.12.16 内置异常参考文档。本轮复用阶段 33 的 `Exception` 边界，仅在创建每场监督器时记录常规异常，系统退出与中断继续传播。报告保存场次与失败状态，异常详情留在本机。[Python 参考文档](https://docs.python.org/3.12/library/exceptions.html#Exception)

## 2026-12-28 · 阶段 33 Python 监督决策失败

- 2026-12-28 核查 Trial by Trace v1（2026-10-23）。原文用执行轨迹区分运行层失败和任务结果。本轮借鉴失败状态的单独记录，在冻结合成竞价中保留 Python 监督失败拍及其结算，使用本项目的投放和净贡献判定。[原论文](https://arxiv.org/abs/2610.32285v1)
- 同日核查 Python 3.12.16 内置异常参考文档和发布记录（2026-10-25）。监督决策调用用 `Exception` 捕获常规异常，系统退出与中断照常传播。沿用阶段 32 的报告字段边界，报告记录状态和延时，异常详情留在本机。验收使用本机已有的 Python 3.12.13。[Python 参考文档](https://docs.python.org/3.12/library/exceptions.html#Exception) · [发布记录](https://docs.python.org/3.12/whatsnew/changelog.html#python-3-12-16-final)

## 2026-12-28 · 阶段 32 监督进程报告字段

- 2026-12-28 核查 Python 3.12.16 的 `subprocess.Popen` 参考文档。标准库将 `args` 作为进程启动参数序列，本项目沿用该接口将完整参数传给本地进程，分享报告只保存传输协议和运行限制。报告的结算复算从已生效动作开始，无需启动命令。[Python 参考文档](https://docs.python.org/3.12/library/subprocess.html#subprocess.Popen)
- 同日查阅 Hyper-τ 上游 README 的构建运行合同 v7、事件流与模型路由说明，发布页当日无条目。上游以模型标识记录运行，以独立配置解析服务路径。本项目的两场离线竞价保留监督身份及逐拍动作，启动配置留在本机。[上游 README](https://github.com/sierra-research/hyper-tau-bench/blob/main/README.md) · [发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 31 冻结生成器配置

- AD-Bench v2 于 2026-06-22 修订，2026-12-28 通过内置搜索复核。原文重放广告分析工具轨迹以重算答案，本项目复算的是合成竞价结算。沿用阶段 30 的轨迹核验和冻结产物摘要，显式配置本地生成器后复跑同一输入。[原论文](https://arxiv.org/abs/2602.14257v2)
- Python 3.12 的 `argparse` 参考文档于 2026-12-28 核查。采用其标准用法错误出口，在配置缺失或无效时用退出码 2 和简短提示反馈；该模块只负责命令行诊断，冻结版本验证和评分仍由本项目入口执行。[参考文档](https://docs.python.org/3.12/library/argparse.html#argparse.ArgumentParser.error)
- 同日核对 Hyper-τ 上游发布页，未见发布条目。本项目复用阶段 28 查证的运行实例与规则诊断身份分离做法，本轮继续标记未执行的 C，未引入上游代码或数据。[上游发布页](https://github.com/sierra-research/hyper-tau-bench/releases)

## 2026-12-28 · 阶段 30 监督轨迹离线复算

- AD-Bench v2 于 2026-06-22 修订，2026-12-28 核查。原文重放广告分析工具轨迹更新答案，本项目重放已生效的监督动作，由冻结报价器和合成结算器重新生成逐拍观测、账本及终局指标。核验过程无需模型调用。[原论文](https://arxiv.org/abs/2602.14257v2)
- How Many Tasks Are Enough for Agent Benchmark Decisions? v1 于 2026-07-14 发布，2026-12-28 核查。原文用公开任务记录检验部分评测是否支持完整评测的配对判定。本项目只有健康与落地页故障两个固定案例，核验覆盖两场及各自的 A、B，C 缺失时保留缺失状态及空判定。[原论文](https://arxiv.org/abs/2607.12338v1)

## 2026-12-28 · 阶段 29 成本未知时的通过判定

- Harness-Bench v1（2026-05-27）于 2026-12-28 核查。原文在共享任务、预算和评测协议下记录运行轨迹、用量与校验器结果。该研究覆盖 106 个通用离线任务，本项目固定两场合成竞价，采用可独立复算的门槛判定，将运行完整性、投放量和调用成本分别核对。98% 展示底线和净贡献规则沿用阶段 26。[原论文](https://arxiv.org/abs/2605.27922v1)
- 同日复核 AD-Bench v2（2026-06-22）的过程轨迹与重放评分。该基准评估广告分析任务，本项目评估会改变实际成交的逐拍监督。沿用冻结竞价轨迹核对两条基线，并用规则账本验证判定器结果。规则账本仍归为诊断。[原论文](https://arxiv.org/abs/2602.14257v2)

## 2026-12-28 · 阶段 28 离线验收补修

- Python 3.12.16 `subprocess` 参考文档及 3.12 发布记录于 2026-12-28 核查。文档说明初始进程创建在多种平台上无法中断，发布记录中的 Linux 创建路径回退与本轮 macOS 诊断没有直接证据关联。本项目用 `Popen` 和独立截止时钟，采用离线夹具专用时限与失败摘要。保留真实超时探针及通用适配器的时限语义。[参考文档](https://docs.python.org/3.12/library/subprocess.html#timeout-behavior) · [发布记录](https://docs.python.org/3.12/whatsnew/changelog.html)

## 2026-12-28 · 阶段 28 规则监督诊断

- Hyper-τ v1（2026-09-04）分别报告实际部署到模拟用户环境的模型系统与专家参考结果。本项目固定两场合成竞价，采用独立的规则诊断身份及调用轨迹，模型比较只在配置模型臂后计算。2026-12-28 核对时，上游 GitHub Releases 没有发布条目。[原论文](https://arxiv.org/abs/2609.04611v1) · [上游发布页](https://github.com/sierra-research/hyper-tau-bench/releases)
- AD-Bench v2（2026-06-22）用工具轨迹评价任务过程，并通过重放重算结果。本项目用逐拍观测、生效动作、响应状态和竞价账本核对规则夹具，验证健康与故障两场的传输及失败回退。[原论文](https://arxiv.org/abs/2602.14257v2)

## 2026-12-28 · 阶段 27 生成策略监督进程

- [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22。原文用工具轨迹复核广告分析任务的步骤与结果。这里的合成竞价每拍只返回一个动作，采用逐拍可见输入、响应状态和生效动作复核，事后成交另行记录。
- [Hyper-τ 上游 README](https://github.com/sierra-research/hyper-tau-bench/blob/main/README.md)及[发布页](https://github.com/sierra-research/hyper-tau-bench/releases)，2026-12-28 核对，README 标注运行合同 v7。借鉴外置适配器、冻结配置和保留运行轨迹。本项目采用单机限时 JSON 进程交互及自有合成结算，运行范围为同条件的两场投放。

## 2026-12-28 · 数值出价与投放收益

- [AuctionNet 论文](https://arxiv.org/abs/2412.10798)和[上游代码](https://github.com/alimama-tech/AuctionNet)提供硬预算下用共同广告机会做竞价比较的方法。本项目在同一合成轨迹上评估整数出价与成熟损益，市场采用单广告位固定成交价。
- [Google Ads 实验说明](https://support.google.com/google-ads/answer/10682377)介绍流量或预算切分及策略对照。历史导入按分配单位汇总两臂，包括零展示单位，并检查结算窗口。CSV 仅用于核对观测，随机分流需要外部实验记录支持。

阶段 25 验收于 2026-12-28 复核下列原始资料，沿用冻结的生成市场、评分、预算及合成导入夹具。

| 原始资料与版本 | 可借鉴的方法、差异与采用决定 |
| --- | --- |
| [Constrained Auto-Bidding via Generative Response Modeling v1](https://arxiv.org/abs/2605.27811v1)，2026-05-27 | 原文把流量、成本和价值随出价调整的响应分开，并独立检查约束。本轮复核展示与净贡献的配对差值和预设展示门槛，不引入预测模型或调整评估参数。 |
| [AuctionNet v2](https://arxiv.org/abs/2412.10798v2)，2024-12-28；[2026 年竞赛总结](https://proceedings.mlr.press/v276/zhang26a.html)与[上游 README](https://github.com/alimama-tech/AuctionNet/blob/main/README.md) | 原项目评估动态竞争中的连续出价。本轮复核共同机会和预算下的逐请求成交与结算。市场使用固定成交价的单广告位，输入全部由本项目生成。 |
| [Google Ads API v26.3 发布记录](https://developers.google.com/google-ads/api/docs/release-notes)，2026-12-09；[Google Ads 实验说明](https://support.google.com/google-ads/answer/10682377)，滚动文档 | 上游将实验分流与提升测量分开，发布记录列出提升结果枚举。本轮核对两臂分母、成熟窗口和贡献账本，保留 `causal_effect_verified: false`，不接入平台 API。 |

## 2026-12-28 · 阶段 26 生成策略监督合同

- 原始资料内置核查于 2026-12-28。AD-Bench v2（2026-06-22）从专家工具轨迹重算答案并评估过程。本轮使用逐拍可见观测和结算轨迹来核对有效动作，输入限于合成市场及已获准复跑的竞赛公开缓存。[AD-Bench v2](https://arxiv.org/abs/2602.14257v2)
- 生成式响应模型 v1（2026-05-27）把报价响应和约束分开。本轮冻结现有生成器及反馈控制，监督器只在同一拍修改生效比例，预先约定投放下限及扣费后净贡献判定。[原论文](https://arxiv.org/abs/2605.27811v1)
- NeurIPS 2024 AIGB 发布的周期 7–12 数据用于原 CPA 评分复跑，保留旧项目的固定成交阈值和期望转化口径。冻结合成经济账与该回放分别报告。[竞赛数据与字段](https://github.com/alimama-tech/NeurIPS_Auto_Bidding_AIGB_Track_Baseline#dataset-link)

## 2026-12-28 · 阶段 26 分时预算节奏

本次内置检索核查预算节奏、量与收益分开约束，以及本地授权生成器检出中 README 所列历史报价数据的来源与授权。

| 原始资料与版本 | 可借鉴的方法、差异与采用决定 |
| --- | --- |
| [Constrained Auto-Bidding via Generative Response Modeling v1](https://arxiv.org/abs/2605.27811v1)，2026-05-27 | 原文把时段流量、出价响应及成本预算分开。采用同预算的时序对照，均匀与分时规则只变累计消耗目标，使用同一价值信号和比例控制，省去反事实预测模型。 |
| [Constraint-Aware Generative Auto-bidding via Pareto-Prioritized Regret Optimization v1](https://arxiv.org/abs/2602.08261v1)，2026-02-09 | 原文分别建模成本和价值，并基于效率前沿比较。采用展示量门槛与净贡献双判据，保留逐场转化增加而净贡献下降的案例。本轮没有训练模型，也不使用论文的目标 CPA 评分。 |
| [AuctionNet NeurIPS 2024 论文附录 B.5](https://papers.nips.cc/paper_files/paper/2024/file/ab9b7c23edfea0011507f7e1eae82cd2-Paper-Datasets_and_Benchmarks_Track.pdf#page=15)与 [AuctionNet 1.0 上游仓库](https://github.com/alimama-tech/AuctionNet)，代码发布于 2024-12-14 | 论文声明其预生成数据集采用 MIT，仓库代码标记 Apache-2.0。本轮采用同机会与硬预算比较的设计，在小规模单广告位市场离线复算。 |
| [AIGB 官方数据链接](https://github.com/alimama-tech/NeurIPS_Auto_Bidding_AIGB_Track_Baseline#dataset-link)、[General 官方字段与版本](https://github.com/alimama-tech/NeurIPS_Auto_Bidding_General_Track_Baseline/blob/ba82ba963fc0176825b3b2922dfcebb12244e6f4/README.md#L124-L159)及 [Sony 第 26–27 期归档来源](https://github.com/sony/oil/blob/e05d5b4b0e97da2ea9ac36ac9ea5d5262de561f0/download.sh) | 本机 README 与历史报价方法说明区分归档中的观测结算和同结算器下的报价重放。本轮未核实具体竞赛归档的独立授权声明，且公开字段缺少收入、退款和直接成本。采用独立生成的合成市场，不读取归档；未来公开日志重放只在核实对应归档授权后评估可识别的指标。 |

## 2026-12-28 · 阶段 4 可恢复暂停

先查近一年内的评测论文和上游版本记录，再回读 AuctionNet 的原始资料。检索限于状态隔离、可复核轨迹、限额试投与预算约束。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Hyper-τ 论文](https://arxiv.org/abs/2609.04611)，初稿 2026-09-04；[上游 README](https://github.com/sierra-research/hyper-tau-bench/blob/main/README.md)与[评分变更记录 1.0.2](https://github.com/sierra-research/hyper-tau-bench/blob/main/CHANGELOG.md) | 分离策略可见输入、模拟状态与独立评分，保留逐任务轨迹以便复跑。Hyper-τ 衡量客服 Agent 构建，其轨迹还包括外层构建与内层对话。本项目采用状态隔离、逐拍留痕和评测版本标记。 |
| [Resilience4j v2.4.0 发布记录](https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0)与[断路器文档](https://resilience4j.readme.io/docs/circuitbreaker) | 半开状态限制探测流量，积累结果后再决定是否恢复。广告投放的转化成熟可能滞后，单次试投也可能自然落空。本项目限制每次试投为一个机会，只用已收到的成熟正转化解锁正常投放。 |
| [AuctionNet 论文](https://arxiv.org/abs/2412.10798)，初稿 2024-12-14；[上游仓库](https://github.com/alimama-tech/AuctionNet) | 将机会生成与决策逻辑分开，在共同预算约束下比较策略。AuctionNet 模拟多方竞价并利用真实平台数据校准机会。本项目采用配对机会与硬预算，沿用独立生成的小规模合成输入。 |

## 2026-12-28 · 阶段 5 配对压力回放

本轮核查聚焦可独立复算的场景、配对机会和失败分母。下列资料只用于设计，试验输入由本项目的 Python 标准库代码生成。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AD-Bench v2 论文](https://arxiv.org/html/2602.14257v2)，2026-06-22 | 用参考工具轨迹与可核对结果定位失败。原评测面向广告分析和检索；本项目记录逐拍可见报表、回执和动作，结算后按账本核对投放成本和成熟转化。 |
| [Soku AdsBench 方法](https://adsbench.ai/methodology/)，更新于 2026-08-26 | 固定输入、确定性答案、重复评测，单列失败。原评测冻结一个真实账户并重复运行 Agent；本项目使用版本化合成案例，在不同种子上比较规则策略，按预算档对同案差值进行配对重采样。 |
| [Parallel AdsBench 上游规范](https://github.com/parallel-ai-inc/google-ads-ai-agent-benchmark)，README 标注 v1.3.0、2026-12，另声明冻结的 v1.2.0 开发组 | 固定开发与评估输入，使用严格评分和独立核对。上游评分针对广告账户分析任务；本项目采用互斥且公开的种子、整数分账本和独立测试复算，评估逐拍投放与恢复。 |

## 2026-12-28 · 阶段 6 进程协议与边界

本轮只核查进程接入、轨迹版本与边界检查，复用阶段 5 的配对案例和评分资料。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Harness-Bench v2](https://arxiv.org/abs/2605.27922v2)，2026-10-15 | 同任务条件下记录实际运行配置、轨迹和失败原因。原文比较模型与执行框架组合。本项目标明策略及传输身份，记录输入证据、回退动作和延时，以同一合成案例和评分器比较脚本与基线。 |
| [Harbor ATIF 上游文档](https://github.com/harbor-framework/harbor/blob/main/docs-mintlify/agents/atif.mdx)和[发布记录](https://github.com/harbor-framework/harbor/releases)，文档记载 ATIF v2.0 于 2026-12-18 推出 | 按版本解释不同 Agent 的可核查轨迹。ATIF 面向通用会话和工具历史。本项目沿用已有逐拍轨迹，只给小型进程线协议单独标版本，保存可见证据和实际生效动作。 |
| [Python 3.12 subprocess 文档](https://docs.python.org/3.12/library/subprocess.html#subprocess.Popen.communicate)与[selectors 文档](https://docs.python.org/3.12/library/selectors.html)，核查页面为 3.12.16，本机为 3.12.13 | `communicate()` 会在内存中缓存输出，Unix selector 支持管道。本项目双向使用非阻塞管道，响应最多读到上限加一字节，统一期限内检查进程退出，错误或超时时终止并回收直接子进程。 |

## 2026-12-28 · 阶段 7 发布复现

评测设计复用本窗口阶段 4–6 已核查的原文，本轮检索聚焦无安装步骤的 CI 与干净目录复现。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [GitHub 托管 Ubuntu 24.04 清单](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md)，镜像 20261129.29.1，系统 Python 3.12.3；[GitHub Actions Python 指南](https://docs.github.com/en/actions/tutorials/build-and-test-code/python)，核查时的在线版 | 通用指南通过 setup action 选择解释器，并示范依赖安装。项目只要求 Python 3.12 标准库，CI 指定 `ubuntu-24.04` 并调用镜像自带的 `python3.12`。 |
| [actions/checkout v6.0.2 发布记录](https://github.com/actions/checkout/releases/tag/v6.0.2)、[同版参数](https://github.com/actions/checkout/blob/v6.0.2/action.yml)和[GitHub Actions 工作流规范](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)，核查时的在线版 | 上游支持按提交检出并关闭凭据持久化。项目只需要检出候选代码来复跑测试，固定该版本的完整提交，授予 `contents: read` 并关闭凭据持久化。评测命令和输入仍可在本机离线复跑。 |

## 2026-12-28 · 阶段 8 恢复预算预留

内置检索聚焦预算紧张时的恢复试投与迟到反馈，配对机会和硬预算的依据复用阶段 4 已核查的 AuctionNet。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [TWICE v1](https://arxiv.org/abs/2607.25404v1)，2026-07-28 | 投放时点与转化成熟时点分别建模，避免把未成熟的观测当作最终结果。原文训练长周期转化预测模型；本实验只从当前可见报表累加消耗，沿用原来的成熟转化与试投门槛。 |
| [Resilience4j v2.4.0 发布记录](https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0)与 [CircuitBreaker 上游文档](https://resilience4j.readme.io/docs/circuitbreaker)，2026-12-28 核查 | 半开时限量探测，再按完成的请求结果判定是否恢复。服务请求的结果和广告转化的迟到机制不同；本实验保留现有半开规则，只检验在普通投放时预留未来可用预算的影响。 |

## 2026-12-28 · 阶段 9 暂停证据

内置检索限于预算紧张时的低量波动与转化成熟。配对重放复用阶段 5 的冻结案例，恢复状态机沿用阶段 4 核查过的限量试投。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Ads 目标出价变更与问答](https://support.google.com/google-ads/answer/17125145?hl=en-AU)，变更于 2026-08-17 开始推出，2026-08-27 完成 | 预算受限时仍需等待转化周期再评估成效。上游说明面向真实自动出价，本实验只使用已成熟批次，并核查最近一批是否仍能代表当前状态。 |
| [Google Ads Demand Gen 成效指南](https://support.google.com/google-ads/answer/16797388?hl=en-131)，2026-12-28 查阅在线版，页面未标发布日期 | 低转化量时天然波动较大，应结合更长窗口。真实平台的建议针对长期广告系列，本实验只借鉴低量需谨慎判定的原则，用本地机会成本上限推导可见消耗门槛。 |
| [TWICE v1](https://arxiv.org/abs/2607.25404v1)，2026-07-28 | 分开处理投放和反馈成熟时点。原文用于训练长周期转化预测模型，本实验沿用显式成熟状态，缺失转化保持未知。201 分和三拍是合成规则的配置，来自本地成本上限与正常成熟时点。 |

## 2026-12-28 · 阶段 10 待确认回执与预算预留

内置检索聚焦小预算节奏、回执超时与幂等重试，配对输入和评分复用阶段 5 的冻结案例。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Feedback Control for Small Budget Pacing v2](https://arxiv.org/abs/2509.25429v2)，2026-03-09 | 该研究结合支出反馈与状态门槛控制真实竞价节奏。本实验只借鉴用可见状态约束支出的做法，复用合成环境的固定预留额，并用待确认回执决定是否延长门槛。 |
| [Google Ads API 错误指南](https://developers.google.com/google-ads/api/docs/best-practices/understand-api-errors)，2026-12-02 更新；[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3（2026-12-09） | 指南将请求超时与其他错误区分，并对部分暂时性错误建议退避。模拟器仅呈现待确认业务键，且投放动作同时处理重试与新增机会。实验观察延长普通投放预留如何影响支出和重试次数，沿用原有重试和评分机制。 |
| [AWS Builders’ Library 幂等重试](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)，2026-12-28 核查在线版，页面未标修订日期 | 用调用方业务标识识别重复请求。在本地已有按键去重的账本上，继续逐案核验重试和重复扣费，并用待确认键作为可见决策证据。 |

## 2026-12-28 · 阶段 11 独立回执重试

用内置搜索核查可重试错误、重复请求识别与轨迹复算。实验沿用阶段 5 的冻结案例和阶段 10 的预算预留。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Ads API 错误分类](https://developers.google.com/google-ads/api/docs/best-practices/error-types)，2026-12-02 更新；[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3（2026-12-09） | 指南对可重试错误建议限制尝试次数，并采用带抖动的指数退避。本轮模拟仅有可见的待确认键和按拍预定的回执时点。采用独立动作和重试次数核算，固定时钟下暂不拟合退避和请求成本。 |
| [Google AIP-155](https://google.aip.dev/155)，2019-05-06 批准，页面变更记录最近一项为 2024-01-08 | 复用同一个请求标识以避免重复执行。模拟器沿用已结算的业务键做幂等校验，并单独记录每次尝试。回执仍在预定时点清空，模拟重试只产生尝试记录。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订 | 用工具轨迹回放核验结果。阶段 11 在合成投放轨迹上附上每次分歧的可见观测及实际重试业务键，从完整轨迹复算账本与评分。 |

## 2026-12-28 · 阶段 12 回执反馈与调用成本

内置检索限于重试成本、幂等响应和轨迹复算。配对场景继续使用阶段 5 的冻结输入。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AWS SDK 重试行为变更公告](https://aws.amazon.com/blogs/developer/announcing-updated-retry-behavior-for-aws-sdks-and-tools/)，2026-05-20 发布，公告列出 2026-11 默认切换 | 上游以重试配额计量尝试，并按错误类型调整成本与退避。合成实验只采用可复算的每键每次一个调用单位，单列于投放消耗之外。 |
| [Google AIP-155](https://google.aip.dev/155)，2019-05-06 批准，复核在线版 | 已成功请求的重复调用应尽量返回原响应。实验沿用原业务键和账本去重；提前两拍可读取、下一拍可观察的回执规则是实验假设。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订 | 复用工具轨迹的复算方法。原评测衡量广告分析任务，本实验用逐拍可见待确认键、实际重试和最终账本核对回执与投放指标。 |

## 2026-12-28 · 阶段 13 回执确认后的预算释放

新额度窗口内用内置搜索查阅原文，检索限于预算反馈与迟到转化的状态区分。合成回执机制继续沿用阶段 12 的版本。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Feedback Control for Small Budget Pacing v2](https://arxiv.org/abs/2509.25429v2)，2026-03-09 修订 | 以支出反馈和状态门槛控制小预算节奏。原文调节竞价系统的支出速率，本轮沿用离散额度门槛，只在可见状态刚切换时检验一拍预留。 |
| [Google Ads 转化迟到说明](https://support.google.com/google-ads/answer/9347141?hl=en)，2026-12-28 核查在线版，页面未标发布日期 | 转化迟到会改变阶段性 CPA 的解读。上游提供延迟估计，本轮用已成熟批次作为单独证据，不估计未成熟转化。 |
| [Google Ads API 离线转化文档](https://developers.google.com/google-ads/api/docs/conversions/upload-offline)，2026-12-28 核查在线版；同期[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3（2026-12-09） | 上游分别说明导入成功和转化归因到账。本项目的回执确认针对已扣费的投放写入，采用的是回执与成效分别判断的原则。候选规则只看待确认键的前后变化以及当前可见的成熟报表，保留原回执时钟。 |

## 2026-12-28 · 阶段 14 回执分拍确认

用内置搜索核查近一年发布及相关原文，本批限于逐键确认、部分批次结果和可复盘轨迹。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Amazon EventBridge Pipes 批处理文档](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes-batching-concurrency.html)，2026-12-28 核查在线版，页面未标发布日期 | 部分批次失败以消息标识区分结果，只重试剩余消息。本实验的投放已入账，未确认键表示暂时无法读取回执。采用逐键保留待确认状态的做法，继续按业务键去重和计量重试。 |
| [Amazon EventBridge 增强事件总线发布记录](https://aws.amazon.com/blogs/aws/introducing-enhanced-custom-event-buses-in-amazon-eventbridge-for-enterprise-scale-event-driven-applications/)，2026-09-24 | 发布记录区分有序投递、重放和同步确认。本实验用离散拍模拟提前读取和原计划推送两条路径，保留原推送拍，不引入上游队列、排序保证或价格。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原评测回放专家工具轨迹以重算分析答案。本轮复用轨迹复核思路，从冻结的合成机会和观察到的动作独立复算每个业务键的待确认拍、确认拍和账本评分。 |

## 2026-12-28 · 阶段 15 回执时钟核对

本批内置检索限于回执分拍后的轨迹归因，复用阶段 14 已核查的上游发布记录。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原文重放专家工具轨迹来更新广告分析答案。本轮固定合成机会、事件和规则，比较两个已有回执时钟的可见观测、动作及最终成熟批次，逐拍解释汇总差异。 |
| [Amazon EventBridge Pipes 批处理文档](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-pipes-batching-concurrency.html)，2026-12-28 复核在线版，页面未标发布日期 | 上游按消息标识处理部分批次失败。这里的投放写入已成功扣费，未确认仅代表回执还不可见。核对继续保留逐键确认拍和重试次数，以免把整个批次视为同一状态。 |

## 2026-12-28 · 阶段 16 单条待确认回执

本批内置检索聚焦回执重试与新投放的判定边界，分拍规则沿用阶段 14 已核查的资料和合成配置。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原文回放专家工具轨迹重算广告分析答案。本轮用相同合成机会、预算和分拍时钟重放两种投放规则，从可见观测和实际动作复算结果。 |
| [Google Ads API 错误分类](https://developers.google.com/google-ads/api/docs/best-practices/error-types)，2026-12-02 更新，2026-12-28 核查 | 上游分别处理可重试错误和状态同步错误。本轮的待确认键表示已入账的模拟操作，仍按原路径重试。新投放独立检查当前报表和可见预算。 |
| [Stripe 幂等请求参考](https://docs.stripe.com/api/idempotent_requests)，API v1/v2 在线版，页面未标发布日期，2026-12-28 核查 | 上游以同键保护已成功的操作，两个版本对失败结果的处理不同。模拟器沿用已入账键去重和逐键统计调用，保留本项目自己的回执时钟和预算规则。 |

## 2026-12-28 · 阶段 17 首次可见回执的重试等待

本批内置检索聚焦重试等待、调用成本和确认时长。沿用阶段 16 的合成输入与分拍时钟。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AWS SDK 重试默认行为发布记录](https://aws.amazon.com/blogs/developer/updated-default-retry-behavior-for-aws-sdks-and-tools/)，2026-11-10 发布，2026-12-28 核查 | 上游按错误类别调整重试间隔和配额。合成观测只有待确认键，采用固定一拍的首次等待并沿用每键每次一个调用单位。 |
| [AWS SDK 重试参考](https://docs.aws.amazon.com/sdkref/latest/guide/feature-retry-behavior.html)，2026-12-28 核查在线版，默认启用日期以上述发布记录为准 | 标准模式的重试配额约束重试，首发请求单独处理。本阶段只推迟独立重试，投放及其附带的重试仍沿用阶段 16 的规则。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原文通过重放专家工具轨迹更新广告分析答案。本轮用合成的逐拍可见键、确认拍和实际重试复算调用量及等待时长，并用结算账本核对投放指标。 |

## 2026-12-28 · 阶段 18 跨批次回执重叠

本批内置检索限于不同批次的确认与重试能否并行，以及如何复算重叠轨迹。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Cloud Pub/Sub 订阅重试策略](https://docs.cloud.google.com/pubsub/docs/subscription-retry-policy)，2026-12-28 核查在线版；同日查阅[发布记录](https://docs.cloud.google.com/pubsub/docs/release-notes)，2026 年条目未用于定标 | 上游可按单条消息退避，并在前一条消息等待重投时继续处理其他消息。本轮用合成投放批次独立推送回执，保留逐键读取和同键去重。模拟写入已扣费，回执仍不可见，时钟也沿用本项目的拍数，因此未移植上游重投或退避规则。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原文通过工具轨迹重放来更新分析答案。本轮固定合成输入，逐拍从可见键核对重叠，从逐批推送时钟和实际重试独立重算确认与结算。 |

## 2026-12-28 · 阶段 19 混合新旧键时的独立重试

本批内置检索只核查逐条重试机制和可复算轨迹。采用阶段 18 的冻结输入与回执时钟。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Cloud Pub/Sub 订阅重试策略](https://docs.cloud.google.com/pubsub/docs/subscription-retry-policy)，2026-12-10 更新，2026-12-28 核查；同日核查[发布记录](https://docs.cloud.google.com/pubsub/docs/release-notes)，2026 年功能条目未用于定标 | 上游逐消息应用重投退避，单条消息等待时可继续处理其他消息。合成环境的写入已扣费，重试用于读取回执。采用逐键选择，用上一拍的可见性决定是否进入独立重试，仍按键计一个调用单位。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 复核 | 原文用专家工具轨迹重放更新广告分析答案。这里用确定性规则和合成机会，记录动作分歧两侧的观测、实际逐键重试、确认拍和投放评分，可从同一输入与账本复算。 |

## 2026-12-28 · 阶段 20 扣费前的写入拒绝

本批内置检索聚焦同批写入的部分失败，以及如何复算失败与迟到回执的成本。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Ads API 部分失败](https://developers.google.com/google-ads/api/docs/best-practices/partial-failures)，2026-12-02 更新，2026-12-28 核查 | 上游在支持部分失败的接口上允许同批部分操作成功，并按操作索引返回失败。本轮借鉴逐键入账，在合成批次中预设一个扣费前拒绝的机会，同批其他机会仍走原预算和账本路径。模拟器暂不向策略返回显式错误，也不复用真实接口或数据。 |
| [Google Ads API 发布记录](https://developers.google.com/google-ads/api/docs/release-notes)，v26.3 于 2026-12-09 发布，2026-12-28 核查 | 发布记录明确写入响应字段可随操作状态而异。本轮单独标记合成故障版本，继续使用本项目的既有观测字段、回执时钟和评分窗口。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文通过工具轨迹回放复算广告分析答案。本轮以冻结的合成场景和同一确定性规则对照，保留动作分歧的可见证据以及逐键账本、重试与确认轨迹。 |

## 2026-12-28 · 阶段 21 显式写入拒绝回执

用内置搜索复核近一年的原始资料，本批聚焦同批部分失败如何按操作区分，以及如何复核策略实际看到的反馈。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Ads API 部分失败](https://developers.google.com/google-ads/api/docs/best-practices/partial-failures)，2026-12-02 更新，2026-12-28 核查 | 上游提供逐操作结果，通过空结果和 `partial_failure_error` 定位失败。本轮借鉴逐键区分，在下一拍独立呈现拒绝键与已扣费的待确认键。模拟器使用固定拒绝、合成机会和自己的拍时钟。 |
| [Google Ads API 发布记录](https://developers.google.com/google-ads/api/docs/release-notes)，v26.3 于 2026-12-09 发布，2026-12-28 核查 | 用发布记录核对上游文档版本。本轮给合成观测独立版本，继续使用项目自己的动作协议与评分。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文回放专家工具轨迹来重算广告分析答案。本轮记录同拍两侧的可见证据和动作，从冻结机会与预算独立复算是否实际触发拒绝。 |

## 2026-12-28 · 阶段 22 下一拍限次重提

本批用内置搜索核对近一年的原始资料，聚焦部分失败后的限次重提及轨迹复算。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Google Ads API 错误分类](https://developers.google.com/google-ads/api/docs/best-practices/error-types)，2026-12-02 更新，2026-12-28 核查 | 上游区分暂时错误、校验错误和同步错误，并为暂时错误设置重试上限和退避。本轮在合成契约中只允许明确拒绝的原键于下一拍重提一次，实验固定机会保留一拍，未移植指数退避及抖动。 |
| [Google Ads API 部分失败](https://developers.google.com/google-ads/api/docs/best-practices/partial-failures)，2026-12-02 更新。[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3 于 2026-12-09 发布，两页均于 2026-12-28 核查 | 上游按操作处理部分成功。本轮沿用逐键回执，只对尚未扣费的被拒绝键重提。普通回执读取仍按已入账键处理。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文用工具轨迹回放重算分析答案。本轮固定配对输入，保存导致重提的报表和动作，按实际成交拍及结算账本复算窗口指标。 |

## 2026-12-28 · 阶段 23 重提后的暂停复核

本批内置检索聚焦投放归属批次、成熟反馈与暂停依据。复用已核查的轨迹复算方法，评估阶段 22 的重提批次进入零转化证据时能否降低误停。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [TWICE v1](https://arxiv.org/abs/2607.25404v1)，2026-07-28 发布，2026-12-28 核查 | 原文区分点击批次和转化到达时钟，并建模不同批次的反馈组成。本轮沿用合成账本的实际投放拍与报表成熟拍，追踪重提批次是否进入暂停依据。实验使用确定性规则和已成熟观测，无需学习延迟分布。 |
| [Google Ads API 转化报告文档](https://developers.google.com/google-ads/api/docs/conversions/reporting)，2026-12-08 更新。[v26.3 发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 2026-12-09 发布，两者均于 2026-12-28 核查 | 上游报告提供按转化时间的指标，按转化动作拆分时可排除零转化行。本项目采集的是保留显式零值和未成熟空值的合成投放批次，本轮只用有消耗、已成熟的批次复核暂停。v26.3 的 Lift 结果区分统计精度不足和试验尚在进行，适用于其试验报告。本轮未从发布记录引入策略阈值。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文重放专家轨迹更新广告分析答案。本轮在固定合成输入下保存导致两侧动作分歧的可见报表，并独立重算账本和评分。 |

## 2026-12-28 · 阶段 24 重提后的证据覆盖

本批用内置搜索复核近一年原文，范围限于重提后的批次归属、决策期成熟可见性和证据轨迹。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [TWICE v1](https://arxiv.org/abs/2607.25404v1)，2026-07-28 发布，2026-12-28 核查 | 原文区分点击时钟与转化到达时钟，以学习延迟分布。本轮在合成环境分别核对业务键、实际扣费拍、决策中首次可见成熟拍和终局成熟值，采用时点分离，不引入预测模型。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文回放专家工具轨迹再生广告分析答案。本轮回放已有确定性规则，逐拍核对零转化证据对与实际暂停动作，覆盖率分开计数。数据、动作和评分均来自本项目的合成回放。 |
| [Google Ads API 转化报告](https://developers.google.com/google-ads/api/docs/conversions/reporting)，2026-12-08 更新。[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3（2026-12-09），两者均于 2026-12-28 核查 | 上游说明转化数据有延迟，全零指标的查询可能没有行。本项目报表显式区分已成熟零值与未成熟空值。本轮沿用该区别并跟踪最终结算，未采用真实账户字段、回填时钟或上游试验阈值。 |

## 2026-12-28 · 阶段 25 重提证据消耗门槛

本批内置检索聚焦可控覆盖和决策证据复放，核对近一年已发布的论文、上游文档和发布记录。

2026-12-28 复跑阶段 25 时，通过内置搜索复核了下表的四个原始链接、论文版本及发布记录。沿用受控输入、逐拍证据和独立复算的方法。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [AgentCE-Bench v2](https://arxiv.org/abs/2604.06111v2)，2026-04-10 修订，2026-12-28 核查 | 原文用可调参数构造轻量环境，分别控制推理步数和难度。本轮借鉴显式控制输入，冻结两个回执延迟与三档预算，用原账本执行两种规则，覆盖暂停门槛两侧。原文评估网格规划和外部模型，本轮仅做合成投放回归。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 原文回放专家工具轨迹更新答案并考察轨迹覆盖。本轮保存导致暂停与缩量分歧的成熟批次、逐拍观测和账本，用固定合成机会独立复算。 |
| [Google Ads API 转化报告](https://developers.google.com/google-ads/api/docs/conversions/reporting)，2026-12-08 更新。[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3（2026-12-09），两者均于 2026-12-28 核查 | 上游强调转化数据存在延迟，且全零查询可能省略行。本轮继续区分待成熟与成熟零值，按观察时点核对转化证据。两个回执延迟和 201 分门槛来自本地模拟及既有策略。 |

## 2026-12-28 · 阶段 26 原始种子机会的重提回放

本批内置检索聚焦配对复放和稀少分歧如何报告，复用阶段 25 已核查的原文与发布记录。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [NIST AI 800-2 初版公开征求意见稿](https://doi.org/10.6028/NIST.AI.800-2.ipd)，2026-01 发布，2026-12-28 核查 | 原文讨论针对同一批测试项目报告配对差异和不确定性。本轮按预算分层复用配对重采样，并同时列出案例数、动作分歧数与误停分母。确定性规则的变化来自合成案例，区间只反映该批样本提供的信息。 |
| [Soku AdsBench 方法说明](https://adsbench.ai/methodology/)，2026-08-26 更新，2026-12-28 核查 | 上游冻结账户快照并保留工具调用轨迹。本轮冻结两组公开种子，配对共享机会、事件和预算，并对分歧局保留完整轨迹。所有投放输入来自本地合成生成器。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 沿用原文有关回放轨迹与核验答案的思路，以实际提交、报表和逐键账本复核动作差异。本轮评估规则的逐拍投放成本和恢复结果。 |

## 2026-12-28 · 阶段 27 报表恢复后的暂停

本批内置检索聚焦报表更新与转化成熟是否表达同一时点，复用已核实的轨迹复放方法。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [TWICE v1](https://arxiv.org/abs/2607.25404v1)，2026-07-28 发布，2026-12-28 核查 | 原文分开广告交互发生与转化到达时钟。本轮按投放拍判断支持暂停的成熟批次处于报表恢复前还是恢复后，沿用本地的成熟与预算规则。研究建模长周期转化，本实验只使用可见的合成报表。 |
| [Google Ads API 转化报告](https://developers.google.com/google-ads/api/docs/conversions/reporting)，2026-12-08 更新。[发布记录](https://developers.google.com/google-ads/api/docs/release-notes)列出 v26.3 于 2026-12-09 发布，均于 2026-12-28 核查 | 文档说明转化数据存在可见延迟，报告可按转化时间聚合。本轮让策略记住上一轮报表滞后，判断原暂停证据的投放先后。缩量预算和每次报表间隙的触发上限来自本地契约。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 复用可见轨迹重算的思路，保留两侧的报表、动作及最终账本，核对额外缩量是否发生在合成故障窗口。 |

## 2026-12-28 · 阶段 28 报表恢复时落地页仍故障

本批内置检索聚焦恢复信号出现后的有限试探，再核对本窗口已查证的广告报表及轨迹复算资料。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Resilience4j CircuitBreaker 文档](https://resilience4j.readme.io/docs/circuitbreaker)及 [v2.4.0 发布记录](https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0)，2026-12-28 核查 | 上游半开状态通过少量真实调用观察后端能否恢复。本轮分别控制报表与落地页时点，记录限额投放发生时落地页是否仍故障。上游根据调用响应判定，本实验只向策略提供报表与回执，并从终局和故障窗口核算额外成本。 |
| [Google Ads API 转化报告](https://developers.google.com/google-ads/api/docs/conversions/reporting)，2026-12-08 更新，2026-12-28 核查 | 上游区分可见数据与转化发生时点。本轮保持报表延迟及转化成熟时钟固定，只调整合成落地页故障结束拍。 |
| [AD-Bench v2](https://arxiv.org/abs/2602.14257v2)，2026-06-22 修订，2026-12-28 核查 | 沿用动作轨迹重算方法，在原故障和延长故障下分别配对两种规则，把新增扣费归入实际投放对应的故障或恢复窗口。 |

## 2026-12-28 · 阶段 29 报表恢复后的等待

本批内置核查比较两种执行时序：立即有限投放，或保持回执读取并等待下一拍报表。复用本窗口核查的上游发布记录和配对测量资料。

| 原始资料与版本 | 可借鉴的方法、与本项目的差异及采用决定 |
| --- | --- |
| [Resilience4j Retry 文档](https://resilience4j.readme.io/docs/retry)及 [v2.4.0 发布记录](https://github.com/resilience4j/resilience4j/releases/tag/v2.4.0)，2026-12-28 核查 | 文档将重试间隔和触发条件分别配置。本轮只改变暂停复核当拍的投放动作，保留回执读取、触发和预算门槛。上游处理服务调用的失败，本实验处理合成投放的延迟观测。 |
| [Google Ads API 错误分类](https://developers.google.com/google-ads/api/docs/best-practices/error-types)，2026-12-02 更新，2026-12-28 核查 | 上游按错误类别确定是否等待和重试。本轮把读取已扣费回执与新增投放分开，仍用本地固定一拍与原幂等账本，无真实接口调用。 |
| [NIST AI 800-2 初版公开征求意见稿](https://doi.org/10.6028/NIST.AI.800-2.ipd)，2026-01 发布，2026-12-28 核查 | 沿用可比场景、固定评分和分项报告的做法，对照三种设定分别复算消耗、成熟转化、误停和时延。 |
