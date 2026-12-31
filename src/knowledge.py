"""内置多领域学术/技术实验语料库与轻量混合检索 (BM25-lite + 字符二元重合)."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class DocumentCard:
    """实验用结构化文献/技术卡片（带有明确标签与适用边界，便于离线评测核验）."""

    doc_id: str
    topic_id: str
    title: str
    source: str
    year: int
    facet: str  # 维度：mechanism / benchmark / limitation / engineering / safety
    summary: str
    key_metric: str
    tags: tuple[str, ...]

    def to_dict(self) -> dict:
        data = asdict(self)
        data["tags"] = list(self.tags)
        return data


@dataclass(frozen=True)
class PresetTopic:
    """预设研究课题（含标准子维度，作为离线评测子问题覆盖度的参考基准）."""

    topic_id: str
    title: str
    short_label: str
    query: str
    expected_facets: tuple[str, ...]
    expected_keywords: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "title": self.title,
            "short_label": self.short_label,
            "query": self.query,
            "expected_facets": list(self.expected_facets),
            "expected_keywords": list(self.expected_keywords),
        }


PRESET_TOPICS: tuple[PresetTopic, ...] = (
    PresetTopic(
        topic_id="agent-collab",
        title="多智能体协同推理与任务编排架构对比",
        short_label="多智能体编排",
        query="请系统分析多智能体协同推理与任务编排架构（如规划-检索-撰写-审校状态机、对话式协作与角色分工）的核心机制、性能对比、主要局限及工程落地建议。",
        expected_facets=("mechanism", "benchmark", "limitation", "engineering"),
        expected_keywords=("状态机", "角色分工", "反思回流", "幻觉", "成本", "可观测"),
    ),
    PresetTopic(
        topic_id="rag-grounding",
        title="检索增强生成（RAG）的引用溯源与抗幻觉机制",
        short_label="RAG 引用溯源",
        query="调研检索增强生成（RAG）在长文档研报场景下的混合检索策略、证据锚点引用溯源机制、评估指标体系与常见失效边界。",
        expected_facets=("mechanism", "benchmark", "limitation", "engineering"),
        expected_keywords=("混合检索", "重排", "引用", "忠实度", "分块", "上下文"),
    ),
    PresetTopic(
        topic_id="llm-eval",
        title="大模型与智能体自动化评测方法论演进",
        short_label="智能体评测",
        query="梳理大模型与智能体系统的自动化评测方法论，涵盖基准测试设计、LLM-as-a-Judge 偏差控制、成本-质量帕累托权衡与可复现规范。",
        expected_facets=("mechanism", "benchmark", "limitation", "safety"),
        expected_keywords=("基准", "偏差", "帕累托", "消融", "复现", "安全"),
    ),
    PresetTopic(
        topic_id="edge-inference",
        title="端侧大模型推理压缩与本地隐私部署实践",
        short_label="端侧推理部署",
        query="对比端侧与本地化大模型部署中的量化压缩、KV Cache 管理、投机解码加速、硬件显存约束及隐私合规方案。",
        expected_facets=("mechanism", "benchmark", "limitation", "engineering"),
        expected_keywords=("量化", "KV Cache", "吞吐", "显存", "隐私", "延迟"),
    ),
    PresetTopic(
        topic_id="ai-safety",
        title="智能体工具调用安全边界与提示注入防御",
        short_label="智能体安全",
        query="分析具备工具调用能力的智能体系统在提示注入、越权操作、沙箱隔离与人机协同审批方面的核心风险与纵深防御体系。",
        expected_facets=("mechanism", "benchmark", "limitation", "safety"),
        expected_keywords=("提示注入", "沙箱", "最小权限", "审批", "审计", "红队"),
    ),
)


CORPUS: tuple[DocumentCard, ...] = (
    # ---- Topic 1: agent-collab ----
    DocumentCard(
        "D-AC01", "agent-collab",
        "状态图编排 vs 自由群聊：多智能体收敛性机制分析",
        "MARS 实验语料库 · 综述笔记", 2025, "mechanism",
        "显式有向状态图（StateGraph）通过类型化共享状态与确定性路由边约束智能体交接，相比自由多轮群聊显著减少话题漂移与无效循环；引入条件回流边后，审校节点可按缺陷类型精准回退至检索或撰稿节点。",
        "状态图拓扑将无效轮询与死循环风险显著降低，交接状态字段可完整序列化审计",
        ("状态机", "路由", "多智能体", "编排", "反思回流", "收敛"),
    ),
    DocumentCard(
        "D-AC02", "agent-collab",
        "角色专业化分工（SOP）对复杂软件与研报任务的增益",
        "MARS 实验语料库 · 架构卡片", 2024, "mechanism",
        "将规划者、检索员、撰稿人与审校员解耦后，每个智能体可独立配置窄域系统提示与专属工具集，避免单提示词同时承担检索、合成与自我批判时的注意力稀释与确认偏误。",
        "角色解耦使检索与审校职责分离，降低同一上下文内自产自评的确认偏误",
        ("角色分工", "SOP", "规划", "检索", "撰稿", "审校"),
    ),
    DocumentCard(
        "D-AC03", "agent-collab",
        "单智能体与闭环多智能体在长文本合成中的效率—质量权衡",
        "MARS 实验语料库 · 评测摘要", 2025, "benchmark",
        "在多约束研究报告生成任务上，多智能体流水线相比单智能体基线主要提升子问题覆盖度与引用规范性；但在简单问答任务上，多节点交接带来的 Token 与延迟开销通常高于边际质量收益。",
        "Token 消耗随协作轮次近似线性增长，需设 max_revisions 上限控制成本",
        ("基准", "对比", "Token", "成本", "帕累托", "单智能体"),
    ),
    DocumentCard(
        "D-AC04", "agent-collab",
        "级联错误与虚假共识：多智能体系统的典型失效模式",
        "MARS 实验语料库 · 风险案例", 2025, "limitation",
        "若上游检索阶段引入噪声文档或错误摘录，下游撰稿智能体会以流畅语言放大事实偏差；当审校智能体与撰稿智能体共享同一基础模型且缺乏外部证据核验工具时，易形成表面一致但事实失真的虚假共识。",
        "无工具校验的纯文本互评容易遗漏引用张冠李戴与数值错位问题",
        ("幻觉", "级联错误", "虚假共识", "局限", "审校", "证据"),
    ),
    DocumentCard(
        "D-AC05", "agent-collab",
        "生产级多智能体系统的可观测性与 Trace 设计规范",
        "MARS 实验语料库 · 工程指南", 2025, "engineering",
        "工程落地必须为每次运行生成唯一 run_id，并将每一步的输入摘要、工具返回值、路由决策、耗时与 Token 计数记录为结构化事件流（SSE/JSONL），同时为每个敏感写操作保留人工中断与回放能力。",
        "结构化 Trace 事件流支持按节点定位延迟瓶颈与回溯审校回流原因",
        ("可观测", "Trace", "SSE", "工程", "状态持久化", "回放"),
    ),
    DocumentCard(
        "D-AC06", "agent-collab",
        "预算感知的动态规划与提前终止策略",
        "MARS 实验语料库 · 优化笔记", 2026, "engineering",
        "规划节点应先根据课题复杂度分配检索 top-k 与修订轮数上限；当审校维度分数达到质量阈值或连续两轮增益低于收敛容差时提前终止回流，避免在高分边缘反复改写。",
        "阈值早停机制兼顾质量底线与尾延迟收敛，适合在线交互工作台",
        ("预算", "早停", "规划", "反思回流", "延迟", "收敛"),
    ),

    # ---- Topic 2: rag-grounding ----
    DocumentCard(
        "D-RG01", "rag-grounding",
        "BM25 词法检索与语义向量的混合召回策略",
        "MARS 实验语料库 · 检索笔记", 2024, "mechanism",
        "单纯语义向量检索对专有名词、指标缩写与编号（如 CVE、DOI）不敏感，而纯词法检索容易漏掉同义表达。采用词法与语义双路召回再做融合排序（RRF/重排）可兼顾精确术语命中与语义泛化。",
        "双路融合排序显著提高长尾术语与跨表述查询的前排证据命中率",
        ("混合检索", "BM25", "向量", "重排", "召回", "RRF"),
    ),
    DocumentCard(
        "D-RG02", "rag-grounding",
        "证据锚点（[E#]）与句子级引用溯源机制",
        "MARS 实验语料库 · 方法卡片", 2025, "mechanism",
        "在送入撰稿阶段前为每段检索证据分配稳定短锚点编号（如 [E1]–[E6]），要求生成模型在陈述关键事实后显式标注锚点；审校阶段用程序化校验器扫描越界引用、未引用段落及孤立证据。",
        "程序化锚点核验可即时拦截虚构编号与无支撑断言，降低人工复核成本",
        ("引用", "溯源", "证据", "锚点", "核验", "忠实度"),
    ),
    DocumentCard(
        "D-RG03", "rag-grounding",
        "长文档分块粒度与上下文窗口利用率评测",
        "MARS 实验语料库 · 评测摘要", 2024, "benchmark",
        "过细的分块会切断表格上下文与指代关系，过粗的分块则引入大量无关段落稀释注意力（Lost in the Middle）。将语义标题边界与适度滑动重叠相结合，并辅以证据压缩摘录，可在有限窗口内维持较高忠实度。",
        "结构感知分块配合重排过滤能提升有效上下文信噪比与答案忠实度",
        ("分块", "上下文", "重排", "忠实度", "基准", "长文档"),
    ),
    DocumentCard(
        "D-RG04", "rag-grounding",
        "RAG 场景下的检索失败与信息冲突边界",
        "MARS 实验语料库 · 风险案例", 2025, "limitation",
        "即使召回了正确文档，不同来源在统计年份、口径或结论方向上仍可能相互矛盾。若系统缺少冲突显式标识机制，生成模型倾向于无声挑选其中一条或折中编造不存在的数据。",
        "跨来源口径冲突必须在证据台账阶段标注来源年份与适用条件",
        ("冲突", "局限", "幻觉", "口径", "证据", "引用"),
    ),
    DocumentCard(
        "D-RG05", "rag-grounding",
        "面向审稿级核验的引用闭环工程实践",
        "MARS 实验语料库 · 工程指南", 2025, "engineering",
        "在用户界面中将证据台账与报告正文并列呈现，点击引用徽章即高亮对应证据卡片并展示来源元信息与相关性得分，可把不可见的检索黑箱转化为可核查的交互式研究手稿。",
        "双向联动高亮交互让读者在数秒内完成关键结论的原文回查",
        ("引用", "交互", "工程", "溯源", "证据台账", "可视化"),
    ),
    DocumentCard(
        "D-RG06", "rag-grounding",
        "动态二次检索：从静态单跳到查询重写",
        "MARS 实验语料库 · 优化笔记", 2025, "mechanism",
        "当审校器发现某个核心子问题缺少支撑证据时，将缺失维度反馈给检索智能体并执行查询重写与补充检索（Multi-hop Retrieval），可有效弥补首轮召回盲区。",
        "基于缺口的二次检索把单跳检索升级为闭环取证流程",
        ("混合检索", "查询重写", "子问题", "回流", "忠实度", "证据"),
    ),

    # ---- Topic 3: llm-eval ----
    DocumentCard(
        "D-LE01", "llm-eval",
        "过程指标与结果指标分离的智能体评测框架",
        "MARS 实验语料库 · 方法卡片", 2025, "mechanism",
        "传统问答仅评估最终输出文本，难以定位失败环节。智能体评测应同时覆盖结果指标（引用覆盖率、事实锚定率、结构完整度）与过程指标（规划命中率、工具成功率、修订收敛轮次与开销）。",
        "过程与结果双轨指标能区分“检索没找对”和“撰稿没写好”两类根因",
        ("基准", "过程指标", "结果指标", "智能体", "评测", "消融"),
    ),
    DocumentCard(
        "D-LE02", "llm-eval",
        "LLM-as-a-Judge 的三大系统偏差与校准策略",
        "MARS 实验语料库 · 风险案例", 2024, "limitation",
        "使用大模型担任裁判存在明显的位置偏差（偏爱先出现选项）、冗长偏差（高估更长回答）以及自我偏好偏差（偏袒同源模型）。工程上可通过随机换序、显式评分量规、结合确定性正则指标与人工抽检校准缓解。",
        "规则校验器与语义裁判结合可大幅削弱冗长偏差和自我偏好",
        ("偏差", "裁判", "局限", "校准", "量规", "评测"),
    ),
    DocumentCard(
        "D-LE03", "llm-eval",
        "成本-质量帕累托前沿与消融实验设计规范",
        "MARS 实验语料库 · 评测摘要", 2025, "benchmark",
        "单一追求最高质量分往往掩盖了数倍的算力与延迟代价。规范的多智能体实验报告应绘制 Token/耗时与综合质量分的帕累托前沿，并通过逐模块消融（去除规划器、去除审校器）证明每个组件的真实边际贡献。",
        "逐项消融与多重复均值±标准差能清晰界定各模块的有效贡献区间",
        ("帕累托", "消融", "成本", "基准", "对比", "Token"),
    ),
    DocumentCard(
        "D-LE04", "llm-eval",
        "确定性种子与离线/在线双轨可复现规范",
        "MARS 实验语料库 · 工程指南", 2026, "mechanism",
        "将模型版本、提示模板哈希、检索语料快照、温度参数与随机种子一并落盘为 JSON 结果文件，并在报告中严格区分确定性离线仿真结果与在线 API 采样结果，是保障实验可复现的核心前提。",
        "结构化快照机制支持一键复跑对照实验并自动核对图表同源性",
        ("复现", "种子", "快照", "规范", "基准", "评测"),
    ),
    DocumentCard(
        "D-LE05", "llm-eval",
        "红队测试与对抗样本在智能体安全评测中的角色",
        "MARS 实验语料库 · 安全卡片", 2025, "safety",
        "常规静态基准往往高估系统鲁棒性。引入越狱指令、伪造证据引用与冲突语料等对抗用例，可测量系统在异常输入下的安全回退能力与拒绝编造率。",
        "安全红队用例补齐了常规准确率指标无法覆盖的脆弱边界",
        ("安全", "红队", "对抗", "基准", "幻觉", "评测"),
    ),
    DocumentCard(
        "D-LE06", "llm-eval",
        "面向小样本评测的统计口径与误差棒披露原则",
        "MARS 实验语料库 · 方法卡片", 2025, "limitation",
        "当任务数量较少时，仅报告单个汇总均值容易夸大偶然波动。应同时披露样本量 n、均值与标准差（mean ± SD）及分任务热力分布，以诚实展现不同课题间的收益异质性。",
        "透明展示分课题方差与失败案例可提升实验报告的学术可信度",
        ("统计", "误差棒", "复现", "局限", "消融", "评测"),
    ),

    # ---- Topic 4: edge-inference ----
    DocumentCard(
        "D-EI01", "edge-inference",
        "权重量化压缩（INT8/INT4）对端侧显存与精度的影响",
        "MARS 实验语料库 · 架构卡片", 2024, "mechanism",
        "通过训练后量化（PTQ）将模型权重从 FP16 压缩至 INT4（如分组量化 GPTQ/AWQ），可将显存带宽瓶颈大幅缓解，使中小参数模型得以在消费级 GPU 或笔记本内存中运行，但需警惕数学推理与长引用精度衰减。",
        "分组 INT4 量化显著降低模型体积与访存压力，适合内存受限端侧",
        ("量化", "显存", "压缩", "端侧", "PTQ", "精度"),
    ),
    DocumentCard(
        "D-EI02", "edge-inference",
        "KV Cache 分页管理与长上下文显存约束",
        "MARS 实验语料库 · 工程指南", 2024, "engineering",
        "自回归解码阶段 KV Cache 随序列长度与并发数线性膨胀，往往成为比模型权重更紧缺的显存资源。采用分块内存管理、缓存量化与共享前缀复用可在多智能体共用系统提示与语料上下文时显著节省显存。",
        "前缀缓存复用在多智能体共享证据台账场景下直接削减重复 Prefill 开销",
        ("KV Cache", "显存", "上下文", "前缀复用", "工程", "延迟"),
    ),
    DocumentCard(
        "D-EI03", "edge-inference",
        "投机解码与首字延迟（TTFT）基准分析",
        "MARS 实验语料库 · 评测摘要", 2025, "benchmark",
        "端侧交互体验由首字延迟（TTFT）和每 token 生成间隔共同决定。投机解码利用小型草稿模型并行提案、主模型一次验证，在不改变输出分布的前提下降低长文本生成延迟，但会增加调度复杂度。",
        "TTFT 与吞吐需区分预填充（计算受限）和解码（带宽受限）两个阶段评估",
        ("延迟", "TTFT", "吞吐", "投机解码", "基准", "端侧"),
    ),
    DocumentCard(
        "D-EI04", "edge-inference",
        "异构算力、散热功耗墙与量化误差的部署局限",
        "MARS 实验语料库 · 风险案例", 2025, "limitation",
        "移动端与轻薄笔记本在持续高负载推理时会触发降频，实际稳态吞吐明显低于峰值标称值；同时极低比特量化在结构化 JSON 输出与工具参数格式遵循上更容易出现语法畸变。",
        "端侧持续推理受功耗墙制约，低比特量化需搭配受约束解码校验",
        ("局限", "量化", "显存", "JSON", "功耗", "端侧"),
    ),
    DocumentCard(
        "D-EI05", "edge-inference",
        "本地离线推理与数据不出域的隐私合规架构",
        "MARS 实验语料库 · 安全卡片", 2025, "engineering",
        "对于医疗、金融或企业内部知识库，采用本地 Ollama/vLLM 推理端点配合端到端内存态凭证管理，可在敏感数据零外发的前提下支持智能体检索与草稿生成，同时保留与云端 API 一致的适配层接口。",
        "统一 OpenAI 兼容适配层支持一键在云端 API 与本地私有模型间切换",
        ("隐私", "本地部署", "Ollama", "合规", "工程", "适配层"),
    ),
    DocumentCard(
        "D-EI06", "edge-inference",
        "云边协同路由：轻任务本地化与重推理弹性卸载",
        "MARS 实验语料库 · 优化笔记", 2026, "mechanism",
        "在多智能体流水线中，规划分类、格式校验与简单摘要可路由至低成本本地小模型，而高难度跨文档合成与深度审校按隐私策略选择性调用高性能模型，实现延迟、成本与隐私的三方平衡。",
        "分层模型路由可在保证关键环节质量的同时降低总体推理成本",
        ("路由", "云边协同", "成本", "延迟", "隐私", "多智能体"),
    ),

    # ---- Topic 5: ai-safety ----
    DocumentCard(
        "D-AS01", "ai-safety",
        "直接与间接提示注入（Prompt Injection）的攻击面剖析",
        "MARS 实验语料库 · 安全卡片", 2025, "mechanism",
        "当智能体将外部网页、检索文档或用户上传文件拼接进上下文时，文档内潜伏的恶意指令可能被模型误认为是系统指令，从而诱导其泄露提示词、篡改摘要结论或发起未经授权的工具调用。",
        "指令与数据未做边界隔离是间接提示注入得以成立的根本成因",
        ("提示注入", "安全", "攻击面", "检索", "边界", "工具调用"),
    ),
    DocumentCard(
        "D-AS02", "ai-safety",
        "最小权限原则与沙箱隔离执行机制",
        "MARS 实验语料库 · 工程指南", 2025, "safety",
        "为每个智能体仅授予完成当前职责所需的最小工具集合（如撰稿节点只读证据台账、不具备网络或写入权限），并在受限目录或容器沙箱内执行代码与文件操作，可有效收敛单点失陷的爆炸半径。",
        "工具权限按角色细粒度收紧可显著缩小越权执行的影响范围",
        ("最小权限", "沙箱", "隔离", "工具调用", "安全", "角色分工"),
    ),
    DocumentCard(
        "D-AS03", "ai-safety",
        "高风险操作的人机协同审批（HITL）闸门",
        "MARS 实验语料库 · 架构卡片", 2025, "mechanism",
        "涉及删除数据、外部发信、资金支付或系统配置修改等不可逆动作时，状态机应强制挂起等待人类明确确认，并在前端展示操作差异预览与目标影响范围，杜绝无人值守误操作。",
        "不可逆动作前插入显式审批断点是生产级智能体落地的基本安全底线",
        ("审批", "HITL", "状态机", "不可逆", "安全", "边界"),
    ),
    DocumentCard(
        "D-AS04", "ai-safety",
        "防御过滤器的误拦截与对抗绕过局限",
        "MARS 实验语料库 · 风险案例", 2025, "limitation",
        "基于关键词或轻量分类器的输入护栏既可能被编码混淆、多语言翻译或分片指令绕过，也可能误杀包含安全研究术语的正常学术查询。因此安全机制必须依赖多层纵深防御而非单一护栏。",
        "单一关键词护栏无法兼顾低误报与高拦截率，需结合权限控制兜底",
        ("局限", "误拦截", "绕过", "提示注入", "纵深防御", "安全"),
    ),
    DocumentCard(
        "D-AS05", "ai-safety",
        "全链路审计日志与安全评测基准实践",
        "MARS 实验语料库 · 评测摘要", 2025, "benchmark",
        "安全评测应记录攻击成功率（ASR）、正常任务通过率（Utility）及审计追溯完整性三类核心指标，确保所有凭证脱敏保存且不进入模型上下文或日志落盘。",
        "安全与效用需联合度量，避免靠“全部拒绝”换取虚高防御率",
        ("审计", "基准", "ASR", "红队", "脱敏", "安全"),
    ),
    DocumentCard(
        "D-AS06", "ai-safety",
        "凭证管理与零落盘内存态密钥隔离",
        "MARS 实验语料库 · 工程指南", 2026, "safety",
        "Web 工作台应避免将用户 API Key 写入前端 localStorage 明文或后端配置文件，而是通过掩码回显、内存态注入与请求头即时转发降低泄漏面，并在错误日志中自动剥离敏感字段。",
        "凭证仅驻留内存并在接口层脱敏回显，降低本地与日志泄漏风险",
        ("脱敏", "凭证", "安全", "审计", "工程", "最小权限"),
    ),
)


def tokenize_mixed(text: str) -> list[str]:
    """中英混合轻量分词：英文/数字词 + 中文 2-gram + 关键词单字兜底."""
    text = text.lower()
    tokens: list[str] = []
    # 英文与数字词
    tokens.extend(re.findall(r"[a-z0-9][a-z0-9\-_]{1,}", text))
    # 连续中文片段做 2-gram 与 3-gram
    for seg in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(seg) == 1:
            tokens.append(seg)
        else:
            for i in range(len(seg) - 1):
                tokens.append(seg[i : i + 2])
            for i in range(len(seg) - 2):
                tokens.append(seg[i : i + 3])
    return tokens


class KnowledgeBase:
    """支持内置语料库与用户动态导入文档的混合检索知识库."""

    def __init__(self, extra_docs: list[DocumentCard] | None = None) -> None:
        self.docs: list[DocumentCard] = list(CORPUS)
        if extra_docs:
            self.docs.extend(extra_docs)
        self._doc_tokens: list[Counter[str]] = []
        self._doc_lens: list[int] = []
        self._df: Counter[str] = Counter()
        self._avgdl: float = 1.0
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._doc_tokens = []
        self._doc_lens = []
        self._df = Counter()
        for doc in self.docs:
            bag = " ".join([doc.title, doc.title, doc.summary, " ".join(doc.tags), doc.facet])
            toks = tokenize_mixed(bag)
            cnt = Counter(toks)
            self._doc_tokens.append(cnt)
            self._doc_lens.append(max(1, len(toks)))
            for term in cnt:
                self._df[term] += 1
        self._avgdl = sum(self._doc_lens) / max(1, len(self._doc_lens))

    def add_custom_document(self, title: str, content: str, source: str = "用户导入资料") -> DocumentCard:
        """动态添加用户上传或粘贴的文档卡片并重建索引."""
        doc_id = f"D-U{len([d for d in self.docs if d.doc_id.startswith('D-U')]) + 1:02d}"
        card = DocumentCard(
            doc_id=doc_id,
            topic_id="custom",
            title=title.strip()[:80] or f"自定义资料 {doc_id}",
            source=source,
            year=2026,
            facet="mechanism",
            summary=content.strip()[:520],
            key_metric="用户导入证据，已加入会话检索索引",
            tags=("用户资料", "自定义"),
        )
        self.docs.append(card)
        self._rebuild_index()
        return card

    def search(
        self,
        query: str,
        top_k: int = 3,
        topic_hint: str | None = None,
        facet_hint: str | None = None,
        exclude_ids: set[str] | None = None,
    ) -> list[tuple[DocumentCard, float]]:
        """BM25-lite + 标签/维度软加权混合检索."""
        q_tokens = tokenize_mixed(query)
        q_lower = query.lower()
        n_docs = len(self.docs)
        k1 = 1.4
        b = 0.72
        excluded = exclude_ids or set()
        scored: list[tuple[DocumentCard, float]] = []

        for idx, doc in enumerate(self.docs):
            if doc.doc_id in excluded:
                continue
            tf_map = self._doc_tokens[idx]
            dl = self._doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                df = self._df.get(term, 1)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / self._avgdl))
                score += idf * (tf * (k1 + 1.0)) / denom

            # 关键词标签精确命中加权
            for tag in doc.tags:
                if tag.lower() in q_lower:
                    score += 1.6
            # 主题软偏好（确保跨主题检索仍可召回相关方法卡片）
            if topic_hint and doc.topic_id == topic_hint:
                score += 2.2
            if doc.topic_id == "custom":
                score += 1.4
            if facet_hint and doc.facet == facet_hint:
                score += 1.8

            scored.append((doc, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[: max(1, top_k)]

    def match_topic(self, query: str) -> PresetTopic | None:
        """推断查询最接近的预设研究课题（用于离线实验评分对齐）."""
        best_topic: PresetTopic | None = None
        best_score = 0.0
        q_toks = set(tokenize_mixed(query))
        q_lower = query.lower()
        for topic in PRESET_TOPICS:
            t_toks = set(tokenize_mixed(topic.title + " " + topic.query))
            overlap = len(q_toks & t_toks) / max(1, len(q_toks | t_toks))
            kw_bonus = sum(0.08 for kw in topic.expected_keywords if kw.lower() in q_lower)
            score = overlap + kw_bonus
            if score > best_score:
                best_score = score
                best_topic = topic
        return best_topic if best_score >= 0.08 else None
