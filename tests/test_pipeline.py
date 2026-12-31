"""多智能体系统核心单元与端到端集成测试."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import RuntimeConfig
from src.knowledge import KnowledgeBase, PRESET_TOPICS
from src.orchestrator import MultiAgentOrchestrator
from src.tools import EvidenceItem, verify_citations_tool


def test_knowledge_retrieval_and_custom_doc() -> None:
    kb = KnowledgeBase()
    hits = kb.search("状态机 反思回流 多智能体", top_k=3, topic_hint="agent-collab")
    assert len(hits) == 3
    assert hits[0][0].topic_id == "agent-collab"

    added = kb.add_custom_document(
        title="测试自定义证据",
        content="本测试文档说明多智能体协作在领域定制知识库下能够正确被混合检索召回并赋予唯一编号。",
    )
    assert added.doc_id.startswith("D-U")
    custom_hits = kb.search("领域定制知识库 混合检索", top_k=2)
    assert any(doc.doc_id == added.doc_id for doc, _ in custom_hits)


def test_citation_verifier_catches_invalid_anchor() -> None:
    ledger = [
        EvidenceItem("E1", "D1", "证据一", "来源A", 2025, "mechanism", "内容摘要", "指标A", 2.0, "子问题"),
    ]
    md = "# 标题\n\n这是一个充分锚定的正文段落并且包含足够长度的中文说明文字[E1]。\n\n这里包含了一个虚构的越界引用编号并且长度同样超过二十八个字符[E9]。"
    audit = verify_citations_tool(md, ledger)
    assert audit["invalid_citations"] == ["E9"]
    assert audit["citation_precision"] == 0.5
    assert audit["groundedness_score"] < 0.7


def test_full_closed_loop_pipeline_and_determinism() -> None:
    topic = PRESET_TOPICS[0]
    cfg = RuntimeConfig(provider="mock", max_revisions=2, quality_threshold=0.88)
    orch = MultiAgentOrchestrator(cfg)
    r1 = orch.run(topic.query, mode="full", topic_id=topic.topic_id, topic_title=topic.title, seed=42)
    r2 = orch.run(topic.query, mode="full", topic_id=topic.topic_id, topic_title=topic.title, seed=42)

    assert r1.status == "completed"
    assert r1.final_metrics["overall_score"] == r2.final_metrics["overall_score"]
    assert r1.total_tokens == r2.total_tokens
    assert r1.final_metrics["citation_coverage"] >= 0.99
    assert len(r1.sub_questions) == 4
    assert len(r1.evidence_ledger) >= 3
    assert any(e["type"] == "review_done" for e in r1.trace)


def test_closed_loop_outperforms_single_agent_baseline() -> None:
    cfg = RuntimeConfig(provider="mock", max_revisions=2, quality_threshold=0.90)
    orch = MultiAgentOrchestrator(cfg)
    full_scores = []
    single_scores = []
    for topic in PRESET_TOPICS:
        r_single = orch.run(topic.query, mode="single", topic_id=topic.topic_id, topic_title=topic.title, seed=101)
        r_full = orch.run(topic.query, mode="full", topic_id=topic.topic_id, topic_title=topic.title, seed=101)
        single_scores.append(r_single.final_metrics["overall_score"])
        full_scores.append(r_full.final_metrics["overall_score"])
    assert sum(full_scores) / len(full_scores) > sum(single_scores) / len(single_scores)


def test_config_masks_api_key() -> None:
    cfg = RuntimeConfig()
    cfg.update({"api_key": "sk-test-1234567890abcdef", "provider": "openai"})
    pub = cfg.public_view()
    assert "api_key" not in pub
    assert pub["has_api_key"] is True
    assert pub["api_key_masked"] == "sk-t…cdef"
