# 「砚思」多智能体研报协作系统开发与对比消融实验报告

> **项目名称**：砚思 · 多智能体研报协作工作台（Multi-Agent Research Studio）  
> **运行版本**：v1.0.0（Python 3.12 标准库零重型依赖架构）  
> **评测引擎**：离线确定性仿真引擎 `mars-sim-engine-v1`（附 OpenAI 兼容在线 API 复跑入口）  
> **实验日期**：2026-12-31

---

## 摘要

针对单智能体生成长篇研究报告时常见的覆盖维度不全、事实锚点缺失与缺乏外部核验机制等问题，本文设计并实现了一套显式有向状态机驱动的四智能体闭环协作应用——**砚思（Multi-Agent Research Studio）**。系统将研究流程解耦为**规划（Planner）**、**检索（Researcher）**、**撰稿（Writer）**与**审校（Reviewer）**四个专业化角色，通过统一类型化共享状态与 `[E#]` 证据锚点台账实现端到端引用溯源，并在审校节点引入纯确定性程序化核验工具与条件回流路由，支持按缺陷类型精准回退至检索补检或撰稿修订。同时，系统内置离线确定性仿真与 OpenAI 兼容在线接口双模式适配层，以及基于宣纸朱砂编辑部视觉体系的 SSE 实时可视化工作台。

在 5 个跨领域研究课题、3 组确定性随机种子与 4 种架构配置组成的 60 次对照及消融实验中，完整四智能体闭环（Ours）将综合质量分从单智能体基线（B0）的 `0.732 ± 0.071` 提升至 **`0.960 ± 0.029`**（+0.228，+31.1%），证据锚定率、引用覆盖率与结构规范分均达 **100.0%**，审校阈值通过率（τ = 0.92）达 **100.0%**（15/15）；相较关闭审校回流的开环流水线（B1，`0.811 ± 0.088`），闭环机制带来 +0.149 的质量增益（+18.3%）并使综合分标准差收敛 **66.7%**；相较消融规划器的对照配置（B2，`0.971 ± 0.029`，通过率 80.0%），前置规划器在保持同等高质量的同时将平均修订轮次降低 **37.5%**（1.60 → 1.00 轮）、平均 Token 开销节省 **12.6%**（5031 → 4400），并将 Token 消耗波动标准差压缩 **78.0%**（1120.5 → 247.1）。

---

## 一、实验目标与研究问题

本实验围绕“多智能体应用工程开发”与“协作机制定量评估”两条主线展开，重点回答以下三个研究问题：

1. **RQ1（闭环增益）**：相比单智能体基线（B0）与开环多智能体流水线（B1），引入确定性审校核验与条件回流（Ours）是否显著提升研报的证据锚定率、引用覆盖率与子问题完整性？
2. **RQ2（规划器作用）**：在同样配备审校闭环的条件下，前置任务规划与维度拆解（Ours vs B2）对修订收敛轮次、Token 成本均值及成本稳定性带来何种影响？
3. **RQ3（工程可复现与可交互性）**：如何以零重型外部依赖构建可审计、可实时观测、支持双向引用核验且兼容离线/在线双模式的完整 Web 应用？

---

## 二、相关工作

面向大模型智能体协作，现有代表性工作主要沿三个维度演进：

- **推理—行动交替与外部检索增强**：Lewis 等人 [1] 提出的 RAG 范式将参数化语言模型与非参数化外部文档索引结合，为生成结果提供可追溯出处；Yao 等人 [2] 的 ReAct 进一步将思维链推理与工具调用交织，缓解纯参数化推理中的事实幻觉。本系统继承该思路，在检索阶段构建带稳定短锚点 `[E#]` 的结构化证据台账。
- **角色专业化与多智能体编排**：Wu 等人 [3] 的 AutoGen 通过可定制对话智能体支持灵活多轮协作；Hong 等人 [4] 的 MetaGPT 将软件工程标准作业程序（SOP）引入角色分工，减少无序自由群聊导致的语义漂移。相比开放式群聊，本研究采用显式有向状态图与窄域工具权限，确保交接状态完全可序列化与可审计。
- **自我反思闭环与偏差可控评测**：Shinn 等人 [5] 的 Reflexion 利用语言化反馈驱动跨回合自我改进；Zheng 等人 [6] 揭示了纯 LLM-as-a-Judge 存在位置偏差、冗长偏差与自我偏好偏差。因此，本系统审校节点不依赖单一大模型主观打分，而是将引用越界扫描、段落锚定率、章节结构完整性与维度召回全部交由**确定性程序化工具**裁决，从而切断同源模型“虚假共识”的根源。

---

## 三、系统架构设计与核心实现

### 3.1 总体架构与状态机流转

系统采用纯 Python 3.12 标准库实现后端服务与编排内核，前后端通过 HTTP REST 与 SSE（Server-Sent Events）实时流解耦通信。完整闭环架构如图 1 所示：

![砚思四智能体闭环研报协作状态机架构图](../results/fig1_architecture.png)

状态转移与条件回流逻辑以 Mermaid 状态图形式表达如下：

```mermaid
stateDiagram-v2
    [*] --> Planner: 接收课题 query
    Planner --> Researcher: 生成 4 维 SubQuestions
    Researcher --> Writer: 构建/补充 EvidenceLedger [E#]
    Writer --> Reviewer: 产出结构化 Draft Markdown
    Reviewer --> [*]: 达标 (Score ≥ τ) 或达到 max_revisions
    Reviewer --> Researcher: 缺失研究维度证据 (缺口补检)
    Reviewer --> Writer: 缺表 / 漏引 / 越界引用 (定向修订)
```

### 3.2 核心模块职责与关键实现

| 模块文件 | 核心职责 | 关键设计要点 |
| :--- | :--- | :--- |
| `src/config.py` | 运行配置与安全视图 | 敏感 API Key 仅驻留内存，接口回显强制脱敏掩码（`sk-t…cdef`） |
| `src/llm.py` | 双模式推理适配层 | 默认 `Mock` 确定性仿真引擎；可选 `OpenAI` 兼容 `/chat/completions` 接口 |
| `src/knowledge.py` | 多领域知识库与混合检索 | 内置 5 大研究领域共 30 张结构化证据卡片，实现 BM25-lite + 标签/维度软加权检索，支持会话级自定义文档导入 |
| `src/tools.py` | 确定性核验工具集 | 封装 `retrieve_evidence_tool`、`verify_citations_tool`、`check_structure_tool` 与 `check_subquestion_recall_tool` |
| `src/agents.py` | 四类专业化智能体 | 解耦 `Planner` / `Researcher` / `Writer` / `Reviewer`，统一综合评分函数 |
| `src/orchestrator.py` | 显式状态机编排器 | 支持 `full` / `no_reviewer` / `no_planner` / `single` 四种模式及全链路 Trace 事件输出 |
| `src/server.py` | 零依赖 HTTP + SSE 服务 | `ThreadingHTTPServer` 托管静态页面、REST API 与实时事件流 |
| `web/` | 宣纸朱砂编辑部工作台 | 85/10/5 配色、实时拓扑脉冲动画、`[E#]` 双向联动高亮阅读器、实验结果看板 |

**确定性引用核验与防幻觉机制**（摘自 `src/tools.py`）：

```python
invalid_citations = sorted(cited_set - valid_anchors)
used_valid = sorted(cited_set & valid_anchors)
citation_coverage = len(used_valid) / len(valid_anchors) if valid_anchors else 0.0
citation_precision = len(used_valid) / len(cited_set) if cited_set else 0.0
hallucination_penalty = min(0.35, len(invalid_citations) * 0.12)
groundedness_score = max(
    0.0,
    round(0.55 * paragraph_groundedness + 0.45 * citation_precision - hallucination_penalty, 4),
)
```

该工具通过扫描正文中所有 `[E#]` 引用并与证据台账集合做精确差集运算，能够在零模型自我偏好偏差的前提下即时捕获越界/虚构编号（并由 `test_citation_verifier_catches_invalid_anchor` 单元测试验证）。

**审校条件回流路由规则**（摘自 `src/agents.py`）：

```python
passed = overall >= self.config.quality_threshold and not cite_audit["invalid_citations"] and not missing_facets
if not passed and revision < self.config.max_revisions:
    facets_in_ledger = set(recall_audit["facets_in_evidence"])
    unretrieved_facets = [f for f in missing_facets if f not in facets_in_ledger]
    route_target = "researcher" if unretrieved_facets else "writer"
else:
    route_target = "done"
```

当缺失维度尚未被召回至证据台账时，状态机优先将任务回流至 `Researcher` 执行缺口补检；否则回流至 `Writer` 执行定向修订（补齐对比表、未引用证据与段落锚点）。

### 3.3 前端交互与视觉设计规范

Web 工作台采用**「学术编辑部 · 宣纸手稿工作台」**视觉基因，严格执行 85 / 10 / 5 配色原则：85% 暖石膏宣纸白（`#F6F3EC`）与手稿白（`#FFFDF9`）基底，10% 细墨灰结构线（`rgba(28, 27, 25, 0.09)`）与衬线/无衬线字阶对比，5% 唯一强焦点色朱砂赤（`#B4432C`），辅以松烟墨青（`#2F5D50`）标记已核验状态。工程细节（子问题列表、审校轮次明细、Trace 时间线与 API 参数）默认收起，确保首屏聚焦于“输入课题 → 观察协作状态图 → 核验带锚点手稿”的核心动线。

---

## 四、实验设计

### 4.1 科学证据台账（Evidence Ledger）

| 编号 | 类型 | 内容与定位 |
| :--- | :--- | :--- |
| `S001` | 数据源 | `results/eval_summary.json`、`results/eval_runs.csv`（60 次实测原始记录） |
| `S002` | 代码源 | `src/orchestrator.py`、`src/agents.py`、`src/tools.py`、`experiments/run_eval.py` |
| `S003` | 测试源 | `tests/test_pipeline.py`（`pytest -v`：5 项全部通过，耗时 0.10 s） |
| `M001` | 实验设置 | 5 个跨领域课题 × 3 组随机种子（`17, 42, 101`）× 4 种配置 = `n = 60` 次运行；`max_revisions = 2`，`τ = 0.92` |
| `O001` | 评价口径 | `Overall = 0.30 × Groundedness + 0.20 × Coverage + 0.30 × Recall + 0.20 × Structure` |
| `C001` | 核心主张 1 | 闭环审校显著提升综合质量与稳定性（`Ours` vs `B0/B1`） |
| `C002` | 核心主张 2 | 前置规划器降低修订回流次数、平均 Token 与成本方差（`Ours` vs `B2`） |

### 4.2 课题集与对照配置

评测覆盖 5 个预设跨领域研究课题：**多智能体编排**、**RAG 引用溯源**、**智能体评测**、**端侧推理部署**与**智能体安全**，每个课题在内置语料库中均配置 6 张带有明确维度标签（`mechanism` / `benchmark` / `limitation` / `engineering` / `safety`）的结构化证据卡片。四组对照配置如下：

- **B0 · 单智能体基线（`single`）**：一次性浅层检索（`top_k = 2`），直接合成简报，无规划拆解与审校回流。
- **B1 · 无审校回流（`no_reviewer`）**：保留规划与多路检索，关闭审校回流，初稿即终稿。
- **B2 · 无规划器（`no_planner`）**：跳过规划器采用原始查询单路检索，但保留完整撰稿—审校—补检闭环（最多 2 轮）。
- **Ours · 完整四智能体闭环（`full`）**：完整规划 → 检索 → 撰稿 → 审校闭环，支持按缺口定向回流与达标早停。

> **实验公平性控制**：四组配置共享同一套知识库快照、同一套确定性随机种子集合（`17, 42, 101`）及完全一致的独立评估器（`ReviewerAgent` 的 4 维程序化校验工具），确保指标口径严丝合缝。

---

## 五、实验结果与分析

### 5.1 总体定量对比与消融结果

表 1 汇总了 60 次实测运行（每配置 `n = 15`）的核心指标均值与标准差：

| 实验配置 | 综合质量分 (↑) | 证据锚定率 (↑) | 引用覆盖率 (↑) | 子问题召回 (↑) | 结构规范分 (↑) | 平均 Token (↓) | Token SD | 平均修订轮次 | 阈值通过率 (τ=0.92) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| B0 · 单智能体基线 | 0.732 ± 0.071 | 82.0% | 100.0% | 44.3% | 76.7% | 500 | 23.3 | 0.00 | 0.0% (0/15) |
| B1 · 无审校回流（消融） | 0.811 ± 0.088 | 86.2% | 90.6% | 60.1% | 95.6% | 1407 | 120.0 | 0.00 | 0.0% (0/15) |
| B2 · 无规划器（消融） | **0.971 ± 0.029** | **100.0%** | **100.0%** | **90.3%** | **100.0%** | 5031 | 1120.5 | 1.60 | 80.0% (12/15) |
| **Ours · 完整四智能体闭环** | 0.960 ± **0.029** | **100.0%** | **100.0%** | 86.7% | **100.0%** | **4400** | **247.1** | **1.00** | **100.0% (15/15)** |

![四种架构配置的多维度质量对比与消融分析](../results/fig2_ablation_comparison.png)

核心实证发现如下：

1. **审校闭环是高质量与低方差的决定性引擎（回应 RQ1）**：从 `B0` 到 `B1`，引入角色分工与多路检索使综合分提升 +0.079（0.732 → 0.811）、结构规范分提升 +18.9 个百分点（76.7% → 95.6%），但仍存在漏引未覆盖证据与偶发缺表问题，阈值通过率停留在 0.0%；一旦启用闭环审校（`Ours`），综合分跃升至 `0.960 ± 0.029`（较 B1 +0.149，+18.3%；较 B0 +0.228，+31.1%），**综合分标准差压缩 66.7%**（0.088 → 0.029），且证据锚定率、引用覆盖率与结构规范分全部收敛至 100.0%。
2. **规划器优化成本—质量效率与可预测性（回应 RQ2）**：`B2`（无规划器）在部分课题上因缺少首轮维度约束而多次触发 `Researcher` 补检，虽然最终均值达到 `0.971`，但付出了 **1.60 轮修订**与 **5031 Token** 的代价，且有 3/15 次运行在上限轮次仍触发约束拦截（通过率 80.0%）。相比之下，`Ours` 在前置规划器引导下仅需 **1.00 轮修订**（−37.5%）、**4400 Token**（−12.6%），将 Token 波动标准差由 1120.5 压缩至 **247.1**（−78.0%），并实现 **100.0%（15/15）稳定达标通过**。

### 5.2 修订轮次收敛动态与成本—质量权衡

![闭环审校轮次收敛轨迹与 Token 成本质量权衡分布](../results/fig3_revision_dynamics.png)

图 3(a) 显示，`Ours` 在第 0 轮初稿均值仅为 `0.811 ± 0.088`（低于阈值 `τ = 0.92`），经过一次精准回流后，**第 1 轮即全量跃升至 `0.960 ± 0.029` 并触发阈值早停**，第 2 轮无额外改写开销。这验证了“按缺陷类型精确路由 + 达标早停”策略在收敛速度与防止过度改写方面的有效性。图 3(b) 清晰展示了四组配置在 Token—质量空间中的聚类分离：`Ours` 紧致聚集于高质低方差区间，而 `B2` 在横轴（Token 消耗）上呈现出宽幅拖尾。

### 5.3 分课题异质性分析

![跨领域研究课题与架构配置综合质量热力矩阵](../results/fig4_topic_heatmap.png)

由图 4 热力矩阵可见：
- `B0` 在“多智能体编排”（`0.645`）和“RAG 引用溯源”（`0.663`）两类跨维度综合要求较高的课题上召回不足尤为突出。
- `Ours` 在所有 5 个课题上均稳定达到 `0.920` 以上，在“端侧推理部署”达到 `1.000`、“智能体评测”达到 `0.980`、“智能体安全”达到 `0.960`；在“RAG 引用溯源”上略低于 `B2`（`0.920` vs `0.980`），原因在于首轮维度规划锁定 4 条精选证据后，部分细分关键词在精简摘录中未重复出现，而 `B2` 通过多轮补充召回了更多文档片段，体现出“精简高置信证据集”与“扩大召回广度”之间的经典权衡。

---

## 六、工程验证与测试结果

| 验证项 | 命令 / 方式 | 实测状态 |
| :--- | :--- | :--- |
| 单元与集成测试 | `pytest -v` | 5/5 passed（0.10 s）：覆盖混合检索与自定义文档导入、越界引用惩罚检测、确定性复现、闭环优于基线断言、API Key 脱敏视图 |
| 对照与消融实验 | `python experiments/run_eval.py` | 60/60 次运行全部完成，生成 `results/eval_summary.{json,csv}` 与 `results/eval_runs.{json,csv}` |
| 科研配图渲染质检 | `python experiments/plot_results.py` | 4 张 300 dpi PNG + 1 张矢量 SVG 生成并通过人工视觉无碰撞核查（修复了图 1 回流标签压线、图 2 数值穿误差棒、图 3(b) 散点与标签接近问题） |
| Web 工作台实机验收 | `http://127.0.0.1:8765` 浏览器双轮交互与视觉验收 | 已实测通过：首屏/双栏手稿/实验对比页布局无重叠与溢出、按钮运行后正常复位、`[E1]` 双向引用高亮联动、汇总表 `B0→B1→B2→Ours` 右对齐等宽、3 张科研图表正常加载无破图、控制台零报错 |

---

## 七、讨论、适用边界与后续工作

### 7.1 证据边界与诚实披露

1. **仿真引擎与真实大模型的区分**：本文表 1 与图 2–4 的定量数值均在本地离线确定性仿真引擎 `mars-sim-engine-v1` 上实测得到，用于严格验证**多智能体状态机编排、程序化引用核验、规划器降本增效与闭环早停机制**的正确性。真实大模型在开放语义理解、复杂跨文档矛盾消解及自由文本引文忠实度上会引入额外方差。项目已提供一键切换入口（`python experiments/run_eval.py --provider openai --model <model>`），接入真实 API 后可复用完全相同的评测脚本与绘图管线完成对照复跑。
2. **语料规模与小样本边界**：内置评测语料包含 5 个课题共 30 张结构化证据卡片，样本规模适用于教学原型与机制验证；在工业级百万文档场景下，需将 BM25-lite 替换为倒排索引 + 稠密向量双路召回与交叉编码器重排。

### 7.2 后续扩展方向

- **真实 LLM 多模型横向评测**：在同一课题集上对比不同规模与家族模型担任 `Planner`、`Writer` 与 `Reviewer` 时的成本—质量帕累托前沿。
- **语义级蕴含核验**：在当前确定性锚点校验之上叠加轻量自然语言推理（NLI）核验器，识别“编号存在但结论方向与原文相反”的隐蔽幻觉。
- **人机协同审批（HITL）**：在回流补检与外部资料抓取前加入可视化审批断点，进一步完善工具调用安全边界。

---

## 八、复现指南

```bash
cd multi-agent-research-studio

# 1. 运行自动化测试
pytest -v

# 2. 复现 60 次对照消融实验（默认离线可复现）
python experiments/run_eval.py

# 3. 重新生成 4 张高清科研配图
python experiments/plot_results.py

# 4. 启动 Web 协作工作台（http://127.0.0.1:8765）
python -m src.server
```

---

## 参考文献（已多源核验）

[1] Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., Küttler, H., Lewis, M., Yih, W., Rocktäschel, T., Riedel, S., & Kiela, D. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. Advances in Neural Information Processing Systems (NeurIPS 2020). arXiv:2005.11401.

[2] Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2023). *ReAct: Synergizing Reasoning and Acting in Language Models*. International Conference on Learning Representations (ICLR 2023). arXiv:2210.03629.

[3] Wu, Q., Bansal, G., Zhang, J., Wu, Y., Li, B., Zhu, E., Jiang, L., Zhang, X., Zhang, S., Liu, J., Awadallah, A., White, R. W., Burger, D., & Wang, C. (2023). *AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation*. arXiv preprint arXiv:2308.08155.

[4] Hong, S., Zhuge, M., Chen, J., Zheng, X., Cheng, Y., Wang, J., Zhang, C., Wang, Z., Yau, S. K. S., Lin, Z., Zhou, L., Ran, C., Xiao, L., Wu, C., & Schmidhuber, J. (2024). *MetaGPT: Meta Programming for A Multi-Agent Collaborative Framework*. International Conference on Learning Representations (ICLR 2024, Oral). arXiv:2308.00352.

[5] Shinn, N., Cassano, F., Berman, E., Gopinath, A., Narasimhan, K., & Yao, S. (2023). *Reflexion: Language Agents with Verbal Reinforcement Learning*. Advances in Neural Information Processing Systems (NeurIPS 2023). arXiv:2303.11366.

[6] Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D., Xing, E. P., Zhang, H., Gonzalez, J. E., & Stoica, I. (2023). *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*. Advances in Neural Information Processing Systems (NeurIPS 2023, Datasets and Benchmarks Track). arXiv:2306.05685.

---

## 附录：主张—证据对照表

| 核心主张 | 对应证据与定位 | 状态 |
| :--- | :--- | :---: |
| 闭环架构较单智能体基线综合质量提升 +0.228（+31.1%） | `results/eval_summary.json`：`full=0.9600` vs `single=0.7322` | Supported |
| 闭环审校较开环流水线提升 +0.149 并降低标准差 66.7% | `results/eval_summary.json`：`full=0.9600±0.0293` vs `no_reviewer=0.8112±0.0881` | Supported |
| 规划器减少 37.5% 修订轮次、12.6% Token 与 78.0% Token 方差 | `results/eval_summary.json`：`full(1.00轮, 4399.93±247.05)` vs `no_planner(1.60轮, 5031.47±1120.50)` | Supported |
| 程序化校验器可精准捕获虚构引用编号 | `tests/test_pipeline.py::test_citation_verifier_catches_invalid_anchor`（passed） | Supported |
| 真实 LLM API 下的绝对质量表现 | 需配置兼容 API Key 后复跑 `experiments/run_eval.py --provider openai` | Needs real API run |
