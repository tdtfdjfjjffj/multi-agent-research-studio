"""多智能体状态机编排器：支持完整闭环及 B0/B1/B2 消融对照模式."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Callable, Literal

from .agents import (
    PlannerAgent,
    ResearcherAgent,
    ReviewReport,
    ReviewerAgent,
    SubQuestion,
    WriterAgent,
)
from .config import RuntimeConfig
from .knowledge import KnowledgeBase
from .llm import OpenAICompatibleProvider

PipelineMode = Literal["single", "no_reviewer", "no_planner", "full"]
EventCallback = Callable[[dict], None]


@dataclass
class RunResult:
    """一次多智能体协作运行的完整可审计结果."""

    run_id: str
    mode: PipelineMode
    provider: str
    model: str
    topic_id: str
    topic_title: str
    query: str
    seed: int
    status: str
    report_markdown: str
    sub_questions: list[SubQuestion] = field(default_factory=list)
    evidence_ledger: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)
    total_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_latency_ms: float = 0.0
    revision_count: int = 0
    final_metrics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "mode": self.mode,
            "provider": self.provider,
            "model": self.model,
            "topic_id": self.topic_id,
            "topic_title": self.topic_title,
            "query": self.query,
            "seed": self.seed,
            "status": self.status,
            "report_markdown": self.report_markdown,
            "sub_questions": [s.to_dict() if hasattr(s, "to_dict") else s for s in self.sub_questions],
            "evidence_ledger": self.evidence_ledger,
            "reviews": self.reviews,
            "trace": self.trace,
            "total_tokens": self.total_tokens,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_latency_ms": round(self.total_latency_ms, 2),
            "revision_count": self.revision_count,
            "final_metrics": self.final_metrics,
        }


class MultiAgentOrchestrator:
    """显式有向状态机编排器."""

    def __init__(self, config: RuntimeConfig, kb: KnowledgeBase | None = None) -> None:
        self.config = config
        self.kb = kb or KnowledgeBase()
        self.llm = OpenAICompatibleProvider(config) if config.provider == "openai" else None
        self.planner = PlannerAgent(config, self.llm)
        self.researcher = ResearcherAgent(config, self.kb)
        self.writer = WriterAgent(config, self.llm)
        self.reviewer = ReviewerAgent(config)

    def run(
        self,
        query: str,
        mode: PipelineMode = "full",
        topic_id: str | None = None,
        topic_title: str | None = None,
        seed: int = 42,
        simulate_delay: bool = False,
        on_event: EventCallback | None = None,
    ) -> RunResult:
        run_id = uuid.uuid4().hex[:10]
        matched = self.kb.match_topic(query)
        resolved_topic_id = topic_id or (matched.topic_id if matched else "custom")
        resolved_title = topic_title or (matched.title if matched else query[:28].strip())
        expected_facets = matched.expected_facets if matched else ("mechanism", "benchmark", "limitation", "engineering")
        expected_keywords = matched.expected_keywords if matched else ()
        topic_hint = matched.topic_id if matched else None

        trace: list[dict] = []
        prompt_tokens = 0
        completion_tokens = 0
        sim_latency_ms = 0.0
        t_start = time.perf_counter()

        def emit(event_type: str, node: str, message: str, payload: dict | None = None) -> None:
            evt = {
                "seq": len(trace) + 1,
                "ts_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                "type": event_type,
                "node": node,
                "message": message,
                "payload": payload or {},
            }
            trace.append(evt)
            if on_event:
                on_event(evt)

        emit("run_started", "orchestrator", f"已启动协作任务（模式：{mode}）", {"run_id": run_id, "mode": mode})

        sub_questions: list[SubQuestion] = []
        evidence_ledger = []
        report_md = ""
        reviews: list[ReviewReport] = []
        revision_count = 0

        # -------- B0: 单智能体基线 --------
        if mode == "single":
            emit("node_start", "researcher", "单智能体执行一次性浅层检索")
            sq = SubQuestion("SQ1", "mechanism", query, query, priority=1)
            sub_questions = [sq]
            evidence_ledger, added, r_resp = self.researcher.run(
                sub_questions=[sq],
                topic_hint=topic_hint,
                existing_ledger=[],
                missing_facets=None,
                seed=seed,
                simulate_delay=simulate_delay,
                top_k_override=2,
                round_idx=0,
            )
            prompt_tokens += r_resp.prompt_tokens
            completion_tokens += r_resp.completion_tokens
            sim_latency_ms += r_resp.latency_ms
            emit("node_done", "researcher", f"召回 {len(added)} 条基础证据", {"evidence": [e.to_dict() for e in evidence_ledger]})

            emit("node_start", "writer", "单智能体直接合成简报")
            report_md, w_resp = self.writer.run(
                topic_title=resolved_title,
                topic_query=query,
                evidence_ledger=evidence_ledger,
                review_feedback=None,
                revision=0,
                seed=seed,
                simulate_delay=simulate_delay,
                compact_mode=True,
            )
            prompt_tokens += w_resp.prompt_tokens
            completion_tokens += w_resp.completion_tokens
            sim_latency_ms += w_resp.latency_ms
            emit("node_done", "writer", f"初稿生成完成（{len(report_md)} 字）", {"chars": len(report_md)})

            # 评测阶段仍使用统一的独立校验器打分，保证与多智能体组完全公平
            final_rev, _ = self.reviewer.run(
                report_markdown=report_md,
                evidence_ledger=evidence_ledger,
                expected_facets=expected_facets,
                expected_keywords=expected_keywords,
                revision=0,
                seed=seed,
                simulate_delay=False,
            )
            reviews.append(final_rev)

        else:
            # -------- 阶段 1: 规划器（B2 消融时跳过） --------
            if mode == "no_planner":
                emit("node_skipped", "planner", "消融模式已跳过规划器，采用单一原始查询")
                sub_questions = [SubQuestion("SQ1", "mechanism", query, query, priority=1)]
            else:
                emit("node_start", "planner", "正在拆解研究课题与子问题维度")
                sub_questions, p_resp = self.planner.run(
                    topic_query=query,
                    expected_facets=expected_facets,
                    seed=seed,
                    simulate_delay=simulate_delay,
                )
                prompt_tokens += p_resp.prompt_tokens
                completion_tokens += p_resp.completion_tokens
                sim_latency_ms += p_resp.latency_ms
                emit(
                    "node_done",
                    "planner",
                    f"已拆解 {len(sub_questions)} 个子问题",
                    {"sub_questions": [s.to_dict() for s in sub_questions], "tokens": p_resp.total_tokens},
                )

            # -------- 阶段 2: 首轮检索与证据建账 --------
            emit("node_start", "researcher", "正在执行混合检索并构建 [E#] 证据台账")
            evidence_ledger, added, r_resp = self.researcher.run(
                sub_questions=sub_questions,
                topic_hint=topic_hint,
                existing_ledger=[],
                missing_facets=None,
                seed=seed,
                simulate_delay=simulate_delay,
                round_idx=0,
            )
            prompt_tokens += r_resp.prompt_tokens
            completion_tokens += r_resp.completion_tokens
            sim_latency_ms += r_resp.latency_ms
            emit(
                "node_done",
                "researcher",
                f"首轮建账 {len(evidence_ledger)} 条证据",
                {"evidence": [e.to_dict() for e in evidence_ledger], "added": len(added)},
            )

            # -------- 阶段 3 & 4: 撰稿 + 审校闭环 --------
            last_review: ReviewReport | None = None
            max_loops = 0 if mode == "no_reviewer" else self.config.max_revisions

            for rev_idx in range(max_loops + 1):
                emit(
                    "node_start",
                    "writer",
                    "正在撰写研报初稿" if rev_idx == 0 else f"执行第 {rev_idx} 轮定向修订",
                    {"revision": rev_idx},
                )
                report_md, w_resp = self.writer.run(
                    topic_title=resolved_title,
                    topic_query=query,
                    evidence_ledger=evidence_ledger,
                    review_feedback=last_review,
                    revision=rev_idx,
                    seed=seed,
                    simulate_delay=simulate_delay,
                    compact_mode=False,
                )
                prompt_tokens += w_resp.prompt_tokens
                completion_tokens += w_resp.completion_tokens
                sim_latency_ms += w_resp.latency_ms
                emit(
                    "node_done",
                    "writer",
                    f"第 {rev_idx} 版稿件完成（{len(report_md)} 字）",
                    {"revision": rev_idx, "chars": len(report_md), "tokens": w_resp.total_tokens},
                )

                if mode == "no_reviewer":
                    emit("node_skipped", "reviewer", "无审校模式：跳过回流质检")
                    eval_rev, _ = self.reviewer.run(
                        report_markdown=report_md,
                        evidence_ledger=evidence_ledger,
                        expected_facets=expected_facets,
                        expected_keywords=expected_keywords,
                        revision=rev_idx,
                        seed=seed,
                        simulate_delay=False,
                    )
                    reviews.append(eval_rev)
                    break

                emit("node_start", "reviewer", f"正在核验引用溯源、结构与维度覆盖（第 {rev_idx} 轮）")
                rev_report, rv_resp = self.reviewer.run(
                    report_markdown=report_md,
                    evidence_ledger=evidence_ledger,
                    expected_facets=expected_facets,
                    expected_keywords=expected_keywords,
                    revision=rev_idx,
                    seed=seed,
                    simulate_delay=simulate_delay,
                )
                prompt_tokens += rv_resp.prompt_tokens
                completion_tokens += rv_resp.completion_tokens
                sim_latency_ms += rv_resp.latency_ms
                reviews.append(rev_report)
                last_review = rev_report

                emit(
                    "review_done",
                    "reviewer",
                    f"第 {rev_idx} 轮综合分 {rev_report.overall_score:.3f}（{'通过' if rev_report.passed else '触发修订'}）",
                    rev_report.to_dict(),
                )

                if rev_report.route_target == "done" or rev_idx >= max_loops:
                    break

                revision_count += 1
                if rev_report.route_target == "researcher":
                    emit(
                        "route_feedback",
                        "researcher",
                        f"回流补检缺失维度：{', '.join(rev_report.missing_facets)}",
                        {"from": "reviewer", "to": "researcher", "missing_facets": rev_report.missing_facets},
                    )
                    evidence_ledger, added, r2_resp = self.researcher.run(
                        sub_questions=sub_questions,
                        topic_hint=topic_hint,
                        existing_ledger=evidence_ledger,
                        missing_facets=rev_report.missing_facets,
                        seed=seed,
                        simulate_delay=simulate_delay,
                        round_idx=rev_idx + 1,
                    )
                    prompt_tokens += r2_resp.prompt_tokens
                    completion_tokens += r2_resp.completion_tokens
                    sim_latency_ms += r2_resp.latency_ms
                    emit(
                        "node_done",
                        "researcher",
                        f"补充召回 {len(added)} 条证据，当前台账共 {len(evidence_ledger)} 条",
                        {"evidence": [e.to_dict() for e in evidence_ledger], "added": len(added)},
                    )
                else:
                    emit(
                        "route_feedback",
                        "writer",
                        f"回流撰稿节点修复 {len(rev_report.issues)} 项质检问题",
                        {"from": "reviewer", "to": "writer", "issues": rev_report.issues},
                    )

        final_rev = reviews[-1]
        total_latency_ms = sim_latency_ms if self.config.provider == "mock" else (time.perf_counter() - t_start) * 1000.0
        final_metrics = {
            "overall_score": final_rev.overall_score,
            "groundedness_score": final_rev.groundedness_score,
            "citation_coverage": final_rev.citation_coverage,
            "subquestion_recall": final_rev.subquestion_recall,
            "structure_score": final_rev.structure_score,
            "evidence_count": len(evidence_ledger),
            "revision_count": revision_count,
            "passed": final_rev.passed,
        }

        result = RunResult(
            run_id=run_id,
            mode=mode,
            provider=self.config.provider,
            model="mars-sim-engine-v1" if self.config.provider == "mock" else self.config.model,
            topic_id=resolved_topic_id,
            topic_title=resolved_title,
            query=query,
            seed=seed,
            status="completed",
            report_markdown=report_md,
            sub_questions=sub_questions,
            evidence_ledger=[e.to_dict() for e in evidence_ledger],
            reviews=[r.to_dict() for r in reviews],
            trace=trace,
            total_tokens=prompt_tokens + completion_tokens,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_latency_ms=round(total_latency_ms, 2),
            revision_count=revision_count,
            final_metrics=final_metrics,
        )
        emit("run_completed", "orchestrator", f"协作完成，最终质量分 {final_rev.overall_score:.3f}", {"final_metrics": final_metrics})
        return result
