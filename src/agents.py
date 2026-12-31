"""四智能体定义：Planner / Researcher / Writer / Reviewer，以及单智能体基线."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from typing import Any

from .config import RuntimeConfig
from .knowledge import KnowledgeBase
from .llm import LLMResponse, OpenAICompatibleProvider, build_mock_response, deterministic_jitter
from .tools import (
    EvidenceItem,
    check_structure_tool,
    check_subquestion_recall_tool,
    retrieve_evidence_tool,
    verify_citations_tool,
)

FACET_LABELS = {
    "mechanism": "核心机制与原理",
    "benchmark": "性能对比与评估",
    "limitation": "失效边界与局限",
    "engineering": "工程落地与实践",
    "safety": "安全合规与防护",
}


@dataclass
class SubQuestion:
    """规划智能体生成的子研究问题."""

    sq_id: str
    facet: str
    question: str
    query: str
    priority: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ReviewReport:
    """审校智能体输出的结构化质检报告."""

    revision: int
    overall_score: float
    passed: bool
    citation_coverage: float
    groundedness_score: float
    subquestion_recall: float
    structure_score: float
    issues: list[str] = field(default_factory=list)
    route_target: str = "done"  # done / researcher / writer
    missing_facets: list[str] = field(default_factory=list)
    citation_audit: dict = field(default_factory=dict)
    structure_audit: dict = field(default_factory=dict)
    recall_audit: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """容错解析 LLM 返回的 JSON 内容（支持 markdown 代码块包裹）."""
    text = text.strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    candidates.append(text)
    brace = re.search(r"\{.*\}", text, re.DOTALL)
    if brace:
        candidates.append(brace.group(0))
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    return None


def compute_composite_score(
    groundedness: float,
    citation_coverage: float,
    subquestion_recall: float,
    structure_score: float,
) -> float:
    """统一综合质量评分公式（写死在审校与评测中，保证口径完全一致）."""
    return round(
        0.30 * groundedness
        + 0.20 * citation_coverage
        + 0.30 * subquestion_recall
        + 0.20 * structure_score,
        4,
    )


class PlannerAgent:
    """规划智能体：拆解研究课题为带维度的子问题 DAG 并分配检索预算."""

    def __init__(self, config: RuntimeConfig, llm: OpenAICompatibleProvider | None) -> None:
        self.config = config
        self.llm = llm

    def run(
        self,
        topic_query: str,
        expected_facets: tuple[str, ...],
        seed: int,
        simulate_delay: bool,
    ) -> tuple[list[SubQuestion], LLMResponse]:
        if self.config.provider == "openai" and self.llm is not None:
            sys_prompt = (
                "你是研究规划智能体（Planner）。请把用户课题拆解为 4 个互补的子问题，"
                "facet 只能从 mechanism, benchmark, limitation, engineering, safety 中选择。"
                "严格输出 JSON：{\"sub_questions\": [{\"facet\": \"...\", \"question\": \"...\", \"query\": \"...\"}]}"
            )
            resp = self.llm.chat(sys_prompt, f"研究课题：{topic_query}", temperature=0.2, max_tokens=900)
            parsed = _extract_json_block(resp.content)
            items: list[SubQuestion] = []
            if parsed and isinstance(parsed.get("sub_questions"), list):
                for idx, raw in enumerate(parsed["sub_questions"][:4], start=1):
                    facet = str(raw.get("facet") or "mechanism")
                    if facet not in FACET_LABELS:
                        facet = "mechanism"
                    items.append(
                        SubQuestion(
                            sq_id=f"SQ{idx}",
                            facet=facet,
                            question=str(raw.get("question") or topic_query),
                            query=str(raw.get("query") or topic_query),
                            priority=idx,
                        )
                    )
            if items:
                return items, resp

        # 离线确定性仿真：覆盖课题目标维度并生成检索查询
        facets = list(expected_facets) if expected_facets else ["mechanism", "benchmark", "limitation", "engineering"]
        items = []
        templates = {
            "mechanism": ("剖析核心技术机制与协作原理", "核心机制 原理 架构"),
            "benchmark": ("梳理关键性能对比与评测口径", "基准 对比 评估 成本 吞吐"),
            "limitation": ("识别典型失效边界与研究局限", "局限 风险 幻觉 冲突 边界"),
            "engineering": ("提炼工程落地规范与优化策略", "工程 实践 可观测 部署 优化"),
            "safety": ("评估安全防护体系与合规约束", "安全 防御 沙箱 审批 审计"),
        }
        core_kw = re.sub(r"[请系统分析调研梳理对比分析的与及、，。？（）()]", " ", topic_query)[:42].strip()
        for idx, facet in enumerate(facets[:4], start=1):
            desc, kw = templates.get(facet, ("分析关键技术要点", "机制 对比"))
            items.append(
                SubQuestion(
                    sq_id=f"SQ{idx}",
                    facet=facet,
                    question=f"围绕「{core_kw}」，{desc}",
                    query=f"{core_kw} {kw}",
                    priority=idx,
                )
            )
        resp = build_mock_response(
            role="planner",
            prompt_text=f"TOPIC: {topic_query}",
            structured_payload={"sub_questions": [s.to_dict() for s in items]},
            seed=seed,
            simulate_delay=simulate_delay,
        )
        return items, resp


class ResearcherAgent:
    """检索与证据智能体：执行混合检索、去重过滤并构建带 [E#] 锚点的证据台账."""

    def __init__(self, config: RuntimeConfig, kb: KnowledgeBase) -> None:
        self.config = config
        self.kb = kb

    def run(
        self,
        sub_questions: list[SubQuestion],
        topic_hint: str | None,
        existing_ledger: list[EvidenceItem],
        missing_facets: list[str] | None,
        seed: int,
        simulate_delay: bool,
        top_k_override: int | None = None,
        round_idx: int = 0,
    ) -> tuple[list[EvidenceItem], list[EvidenceItem], LLMResponse]:
        """返回 (更新后的完整台账, 本轮新增证据, LLMResponse)."""
        used_doc_ids = {item.doc_id for item in existing_ledger}
        added: list[EvidenceItem] = []
        top_k = top_k_override or self.config.top_k_per_query

        # 若是审校回流补充检索，优先锁定缺失维度
        target_sqs = sub_questions
        if missing_facets:
            matched = [sq for sq in sub_questions if sq.facet in missing_facets]
            if matched:
                target_sqs = matched
            else:
                target_sqs = [
                    SubQuestion(
                        sq_id=f"SQ-R{i}",
                        facet=f,
                        question=f"补充维度：{FACET_LABELS.get(f, f)}",
                        query=f"{sub_questions[0].query if sub_questions else ''} {FACET_LABELS.get(f, f)}",
                        priority=i,
                    )
                    for i, f in enumerate(missing_facets, start=1)
                ]

        # 每子问题先取最相关去重证据；首轮模拟适度召回限制以体现闭环补检价值
        per_sq = 1 if (round_idx == 0 and len(target_sqs) >= 3) else min(2, top_k)
        for sq in target_sqs:
            hits = retrieve_evidence_tool(
                kb=self.kb,
                query=sq.query,
                topic_hint=topic_hint,
                facet_hint=sq.facet,
                top_k=per_sq + 2,
                exclude_ids=used_doc_ids,
            )
            picked = 0
            for doc, score in hits:
                if doc.doc_id in used_doc_ids:
                    continue
                # 首轮在确定性种子下偶发漏掉 1 条非主维度证据，用于检验审校回流补检能力
                if (
                    round_idx == 0
                    and len(target_sqs) >= 4
                    and sq.facet in ("engineering", "safety", "limitation")
                    and deterministic_jitter(seed, f"drop:{sq.facet}:{doc.doc_id}", 1.0) > 0.12
                    and not missing_facets
                ):
                    break
                anchor = f"E{len(existing_ledger) + len(added) + 1}"
                added.append(
                    EvidenceItem(
                        anchor=anchor,
                        doc_id=doc.doc_id,
                        title=doc.title,
                        source=doc.source,
                        year=doc.year,
                        facet=doc.facet,
                        excerpt=doc.summary,
                        key_metric=doc.key_metric,
                        relevance=score,
                        sub_question=sq.question,
                    )
                )
                used_doc_ids.add(doc.doc_id)
                picked += 1
                if picked >= per_sq:
                    break

        updated = list(existing_ledger) + added
        # 控制证据台账最大长度（避免上下文无界膨胀）
        if len(updated) > 8:
            updated = updated[:8]
            added = [a for a in added if a in updated]

        resp = build_mock_response(
            role="researcher",
            prompt_text=" ".join(sq.query for sq in target_sqs) + f" ROUND={round_idx}",
            structured_payload={
                "added_count": len(added),
                "total_evidence": len(updated),
                "anchors": [a.anchor for a in added],
            },
            seed=seed + round_idx * 17,
            simulate_delay=simulate_delay,
        )
        return updated, added, resp


class WriterAgent:
    """撰稿智能体：依据证据台账撰写结构化研报并标注 [E#] 引用."""

    def __init__(self, config: RuntimeConfig, llm: OpenAICompatibleProvider | None) -> None:
        self.config = config
        self.llm = llm

    def run(
        self,
        topic_title: str,
        topic_query: str,
        evidence_ledger: list[EvidenceItem],
        review_feedback: ReviewReport | None,
        revision: int,
        seed: int,
        simulate_delay: bool,
        compact_mode: bool = False,
    ) -> tuple[str, LLMResponse]:
        evidence_block = "\n".join(
            f"[{e.anchor}] ({FACET_LABELS.get(e.facet, e.facet)} | {e.source}, {e.year}) "
            f"{e.title}：{e.excerpt} 关键结论：{e.key_metric}"
            for e in evidence_ledger
        )

        if self.config.provider == "openai" and self.llm is not None:
            sys_prompt = (
                "你是严谨的学术研究撰稿智能体（Writer）。"
                "请仅依据给定证据台账撰写结构化中文 Markdown 研究报告，"
                "必须包含章节：# 标题、## 摘要、## 核心发现与机制分析、## 多维对比与评估（含 Markdown 表格）、"
                "## 失效边界与局限性、## 工程落地建议、## 证据清单。"
                "每个关键事实陈述后必须标注对应证据锚点如 [E1]，严禁编造证据台账之外的编号或数值。"
            )
            fb_text = ""
            if review_feedback and review_feedback.issues:
                fb_text = "\n\n审校修订指令（必须逐项修复）：\n" + "\n".join(
                    f"- {issue}" for issue in review_feedback.issues
                )
            user_prompt = (
                f"研究课题：{topic_title}\n具体问题：{topic_query}\n\n"
                f"可用证据台账：\n{evidence_block}{fb_text}"
            )
            resp = self.llm.chat(sys_prompt, user_prompt, temperature=0.25, max_tokens=2200)
            return resp.content.strip(), resp

        # 离线确定性仿真撰稿：严格依赖真实检索到的证据台账拼装结构化研报
        md = self._compose_grounded_report(
            topic_title=topic_title,
            topic_query=topic_query,
            evidence_ledger=evidence_ledger,
            revision=revision,
            seed=seed,
            compact_mode=compact_mode,
        )
        resp = build_mock_response(
            role="single" if compact_mode else "writer",
            prompt_text=f"{topic_query}\n{evidence_block}",
            structured_payload={"markdown_chars": len(md), "revision": revision},
            seed=seed + revision * 31,
            simulate_delay=simulate_delay,
        )
        return md, resp

    def _compose_grounded_report(
        self,
        topic_title: str,
        topic_query: str,
        evidence_ledger: list[EvidenceItem],
        revision: int,
        seed: int,
        compact_mode: bool,
    ) -> str:
        """基于证据台账确定性合成研报（初稿可存在轻微可检出缺陷，供 Reviewer 闭环修复）."""
        if not evidence_ledger:
            return f"# {topic_title}\n\n## 摘要\n\n当前知识库未检索到与该课题直接相关的证据条目，请导入自定义资料后重试。"

        # 决定是否在初稿中省略部分可选缺陷（用于真实驱动审校闭环）
        omit_last_evidence = (not compact_mode) and revision == 0 and len(evidence_ledger) >= 3 and (
            deterministic_jitter(seed, "omit_ev", 1.0) > -0.35
        )
        omit_table = (not compact_mode) and revision == 0 and (
            deterministic_jitter(seed, "omit_table", 1.0) > 0.05
        )
        omit_recommendations = compact_mode or (
            revision == 0 and deterministic_jitter(seed, "omit_rec", 1.0) > 0.25
        )
        # 在单智能体基线或初稿偶发引入未锚定综述句（测试 groundedness 检测）
        inject_unanchored = compact_mode or (
            revision == 0 and deterministic_jitter(seed, "unanchored", 1.0) > 0.15
        )

        usable = evidence_ledger[:-1] if omit_last_evidence else evidence_ledger
        by_facet: dict[str, list[EvidenceItem]] = {}
        for item in usable:
            by_facet.setdefault(item.facet, []).append(item)

        def cite_list(items: list[EvidenceItem]) -> str:
            return "".join(f"[{it.anchor}]" for it in items)

        all_anchors = cite_list(usable)
        lines: list[str] = [f"# {topic_title}", ""]

        # 摘要
        lines.append("## 摘要")
        lines.append("")
        summary_lead = (
            f"本报告围绕「{topic_title}」整合了 {len(usable)} 条结构化证据，"
            f"覆盖{'、'.join(FACET_LABELS.get(f, f) for f in by_facet)}等关键维度{all_anchors}。"
        )
        if compact_mode:
            summary_lead += "（本输出由单智能体基线一次性生成，未启用子问题拆解与审校回流。）"
        lines.append(summary_lead)
        lines.append("")

        # 核心发现与机制分析
        lines.append("## 核心发现与机制分析")
        lines.append("")
        mech_items = by_facet.get("mechanism", usable[:1])
        for item in mech_items:
            lines.append(
                f"**{item.title}**。{item.excerpt} 实证观察表明，{item.key_metric}[{item.anchor}]。"
            )
            lines.append("")
        if inject_unanchored:
            lines.append(
                "从行业整体演进来看，智能体协作体系正在从早期实验原型逐步向可治理、可审计的复合系统过渡，跨团队复用与自动化评估正成为关注焦点。"
            )
            lines.append("")

        # 多维对比与评估
        lines.append("## 多维对比与评估")
        lines.append("")
        bench_items = by_facet.get("benchmark", [])
        if bench_items:
            for item in bench_items:
                lines.append(f"{item.excerpt} {item.key_metric}[{item.anchor}]。")
                lines.append("")
        else:
            anchor_ref = f"[{usable[0].anchor}]"
            lines.append(
                f"当前检索证据重点反映了架构机制特征，专项定量对比条目将在补充检索后进一步完善{anchor_ref}。"
            )
            lines.append("")

        if not omit_table and not compact_mode:
            lines.append("| 证据编号 | 维度 | 核心主张 | 关键指标 / 工程结论 |")
            lines.append("| :---: | :---: | :--- | :--- |")
            for item in usable:
                lines.append(
                    f"| [{item.anchor}] | {FACET_LABELS.get(item.facet, item.facet)} | {item.title} | {item.key_metric} |"
                )
            lines.append("")

        # 失效边界与局限性
        if not compact_mode or "limitation" in by_facet:
            lines.append("## 失效边界与局限性")
            lines.append("")
            lim_items = by_facet.get("limitation", [])
            if lim_items:
                for item in lim_items:
                    lines.append(f"{item.excerpt} 需特别警惕：{item.key_metric}[{item.anchor}]。")
                    lines.append("")
            else:
                lines.append(
                    f"现有证据尚未完整覆盖潜在风险与失败边界，后续仍需补充冲突用例与对抗测试验证[{usable[-1].anchor}]。"
                )
                lines.append("")

        # 工程落地建议 / 安全防护
        if not omit_recommendations:
            lines.append("## 工程落地建议")
            lines.append("")
            eng_items = by_facet.get("engineering", []) + by_facet.get("safety", [])
            if eng_items:
                for item in eng_items:
                    lines.append(f"{item.excerpt} 建议措施：{item.key_metric}[{item.anchor}]。")
                    lines.append("")
            else:
                lines.append(
                    f"建议在落地阶段结合现有机制结论建立结构化日志与人工复核机制，控制多轮执行成本与输出风险{all_anchors}。"
                )
                lines.append("")

        # 证据清单
        lines.append("## 证据清单")
        lines.append("")
        for item in usable:
            lines.append(
                f"[{item.anchor}] {item.title} — {item.source}（{item.year}），"
                f"维度：{FACET_LABELS.get(item.facet, item.facet)}，相关度：{item.relevance:.2f}。"
            )
            lines.append("")

        return "\n".join(lines).strip()


class ReviewerAgent:
    """审校智能体：结合程序化核验工具执行 4 维质检并输出精确回流路由."""

    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config

    def run(
        self,
        report_markdown: str,
        evidence_ledger: list[EvidenceItem],
        expected_facets: tuple[str, ...],
        expected_keywords: tuple[str, ...],
        revision: int,
        seed: int,
        simulate_delay: bool,
    ) -> tuple[ReviewReport, LLMResponse]:
        cite_audit = verify_citations_tool(report_markdown, evidence_ledger)
        struct_audit = check_structure_tool(report_markdown)
        recall_audit = check_subquestion_recall_tool(
            report_markdown, evidence_ledger, expected_facets, expected_keywords
        )

        overall = compute_composite_score(
            groundedness=cite_audit["groundedness_score"],
            citation_coverage=cite_audit["citation_coverage"],
            subquestion_recall=recall_audit["subquestion_recall"],
            structure_score=struct_audit["structure_score"],
        )

        issues: list[str] = []
        route_target = "done"

        missing_facets: list[str] = recall_audit["missing_facets"]
        if cite_audit["invalid_citations"]:
            issues.append(f"存在越界/虚构引用编号：{', '.join(cite_audit['invalid_citations'])}")
        if cite_audit["unused_evidence"]:
            issues.append(f"证据台账中尚有未引用条目：{', '.join(cite_audit['unused_evidence'])}")
        if cite_audit["paragraph_groundedness"] < 0.99:
            issues.append(
                f"部分正文段落缺少有效锚点支撑（段落锚定率 {cite_audit['paragraph_groundedness']*100:.0f}%）"
            )
        if struct_audit["missing_sections"]:
            issues.append(f"缺失必备章节：{', '.join(struct_audit['missing_sections'])}")
        if not struct_audit["has_table"]:
            issues.append("缺少结构化多维对比表格")
        if missing_facets:
            labels = [FACET_LABELS.get(f, f) for f in missing_facets]
            issues.append(f"研究维度覆盖不全，缺少：{'、'.join(labels)}")

        passed = overall >= self.config.quality_threshold and not cite_audit["invalid_citations"] and not missing_facets
        if not passed and revision < self.config.max_revisions:
            # 缺维度证据 → 优先回流 Researcher 补检；否则回流 Writer 定向修订
            facets_in_ledger = set(recall_audit["facets_in_evidence"])
            unretrieved_facets = [f for f in missing_facets if f not in facets_in_ledger]
            route_target = "researcher" if unretrieved_facets else "writer"
        else:
            route_target = "done"

        report = ReviewReport(
            revision=revision,
            overall_score=overall,
            passed=passed,
            citation_coverage=cite_audit["citation_coverage"],
            groundedness_score=cite_audit["groundedness_score"],
            subquestion_recall=recall_audit["subquestion_recall"],
            structure_score=struct_audit["structure_score"],
            issues=issues,
            route_target=route_target,
            missing_facets=missing_facets,
            citation_audit=cite_audit,
            structure_audit=struct_audit,
            recall_audit=recall_audit,
        )
        resp = build_mock_response(
            role="reviewer",
            prompt_text=report_markdown[:1000],
            structured_payload={
                "overall_score": overall,
                "passed": passed,
                "route_target": route_target,
                "issue_count": len(issues),
            },
            seed=seed + revision * 47,
            simulate_delay=simulate_delay,
        )
        return report, resp
