"""智能体可调用的工具集：混合检索、引用锚点核验、结构完整性审计与子问题覆盖检查."""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .knowledge import DocumentCard, KnowledgeBase


@dataclass
class EvidenceItem:
    """带稳定锚点编号 [E#] 的结构化证据条目."""

    anchor: str
    doc_id: str
    title: str
    source: str
    year: int
    facet: str
    excerpt: str
    key_metric: str
    relevance: float
    sub_question: str

    def to_dict(self) -> dict:
        return asdict(self)


def retrieve_evidence_tool(
    kb: KnowledgeBase,
    query: str,
    topic_hint: str | None = None,
    facet_hint: str | None = None,
    top_k: int = 3,
    exclude_ids: set[str] | None = None,
) -> list[tuple[DocumentCard, float]]:
    """检索工具封装：返回匹配的文档卡片及相关性得分."""
    return kb.search(
        query=query,
        top_k=top_k,
        topic_hint=topic_hint,
        facet_hint=facet_hint,
        exclude_ids=exclude_ids,
    )


def verify_citations_tool(report_markdown: str, evidence_ledger: list[EvidenceItem]) -> dict:
    """确定性程序化引用核验工具（零 LLM 自我偏好偏差）."""
    valid_anchors = {item.anchor for item in evidence_ledger}
    cited_raw = re.findall(r"\[(E\d+)\]", report_markdown)
    cited_set = set(cited_raw)
    invalid_citations = sorted(cited_set - valid_anchors)
    used_valid = sorted(cited_set & valid_anchors)
    unused_evidence = sorted(valid_anchors - cited_set)

    # 统计实质性正文段落中含有效引用的比例
    paragraphs = [
        p.strip()
        for p in re.split(r"\n{2,}", report_markdown)
        if p.strip()
        and not p.strip().startswith("#")
        and not p.strip().startswith("|")
        and not p.strip().startswith("- **")
        and len(p.strip()) >= 28
    ]
    # 排除末尾参考来源列表
    body_paragraphs = [
        p for p in paragraphs if not re.match(r"^\[E\d+\]\s", p)
    ]
    grounded_paragraphs = sum(
        1 for p in body_paragraphs if any(a in valid_anchors for a in re.findall(r"\[(E\d+)\]", p))
    )

    citation_coverage = (
        len(used_valid) / len(valid_anchors) if valid_anchors else 0.0
    )
    paragraph_groundedness = (
        grounded_paragraphs / len(body_paragraphs) if body_paragraphs else 0.0
    )
    citation_precision = (
        len(used_valid) / len(cited_set) if cited_set else 0.0
    )
    # 若存在虚假/越界引用，严厉扣分
    hallucination_penalty = min(0.35, len(invalid_citations) * 0.12)
    groundedness_score = max(
        0.0,
        round(0.55 * paragraph_groundedness + 0.45 * citation_precision - hallucination_penalty, 4),
    )

    return {
        "valid_anchor_count": len(valid_anchors),
        "cited_count": len(used_valid),
        "invalid_citations": invalid_citations,
        "unused_evidence": unused_evidence,
        "body_paragraph_count": len(body_paragraphs),
        "grounded_paragraph_count": grounded_paragraphs,
        "citation_coverage": round(citation_coverage, 4),
        "citation_precision": round(citation_precision, 4),
        "paragraph_groundedness": round(paragraph_groundedness, 4),
        "groundedness_score": groundedness_score,
    }


def check_structure_tool(report_markdown: str) -> dict:
    """检查研报必备章节结构完整性."""
    required_sections = [
        ("summary", ("摘要", "核心摘要", "执行摘要")),
        ("findings", ("核心发现", "机制与", "技术机制")),
        ("comparison", ("对比", "评估", "基准")),
        ("limitations", ("局限", "边界", "风险")),
        ("recommendations", ("建议", "落地", "实践")),
        ("references", ("证据清单", "参考证据", "参考文献")),
    ]
    matched: list[str] = []
    missing: list[str] = []
    heading_text = "\n".join(
        line for line in report_markdown.splitlines() if line.strip().startswith("#")
    )
    for key, keywords in required_sections:
        if any(kw in heading_text for kw in keywords):
            matched.append(key)
        else:
            missing.append(key)
    score = len(matched) / len(required_sections)
    # 是否包含结构化对比表
    has_table = bool(re.search(r"^\|.+\|\n\|[-:\s|]+\|", report_markdown, re.MULTILINE))
    if has_table:
        score = min(1.0, score + 0.05)
    return {
        "matched_sections": matched,
        "missing_sections": missing,
        "has_table": has_table,
        "structure_score": round(score, 4),
    }


def check_subquestion_recall_tool(
    report_markdown: str,
    evidence_ledger: list[EvidenceItem],
    expected_facets: tuple[str, ...] | list[str],
    expected_keywords: tuple[str, ...] | list[str],
) -> dict:
    """评估研报对研究课题关键维度与核心术语的覆盖率."""
    facets_in_evidence = {item.facet for item in evidence_ledger}
    cited_anchors = set(re.findall(r"\[(E\d+)\]", report_markdown))
    facets_cited = {item.facet for item in evidence_ledger if item.anchor in cited_anchors}

    exp_f = list(expected_facets) if expected_facets else ["mechanism", "benchmark", "limitation", "engineering"]
    facet_recall = len(set(exp_f) & facets_cited) / len(exp_f)

    exp_kw = list(expected_keywords)
    if exp_kw:
        kw_hits = [kw for kw in exp_kw if kw.lower() in report_markdown.lower()]
        kw_recall = len(kw_hits) / len(exp_kw)
    else:
        kw_hits = []
        kw_recall = facet_recall

    score = round(0.6 * facet_recall + 0.4 * kw_recall, 4)
    return {
        "expected_facets": exp_f,
        "facets_in_evidence": sorted(facets_in_evidence),
        "facets_cited": sorted(facets_cited),
        "missing_facets": sorted(set(exp_f) - facets_cited),
        "keyword_hits": kw_hits,
        "keyword_total": len(exp_kw),
        "facet_recall": round(facet_recall, 4),
        "keyword_recall": round(kw_recall, 4),
        "subquestion_recall": score,
    }
