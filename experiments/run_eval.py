"""对照与消融实验评测脚本：4 配置 × 5 课题 × 3 种子 = 60 次真实可复现运行."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import RuntimeConfig
from src.knowledge import KnowledgeBase, PRESET_TOPICS
from src.orchestrator import MultiAgentOrchestrator

CONFIGS = [
    ("single", "B0 · 单智能体基线"),
    ("no_planner", "B2 · 无规划器（消融）"),
    ("no_reviewer", "B1 · 无审校回流（消融）"),
    ("full", "Ours · 完整四智能体闭环"),
]

DEFAULT_SEEDS = [17, 42, 101]


def run_benchmark(provider: str = "mock", model: str = "gpt-4o-mini", seeds: list[int] | None = None) -> dict:
    seeds = seeds or DEFAULT_SEEDS
    kb = KnowledgeBase()
    out_dir = ROOT / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    for mode, label in CONFIGS:
        cfg = RuntimeConfig(provider=provider, model=model, max_revisions=2, quality_threshold=0.92)
        orch = MultiAgentOrchestrator(cfg, kb)
        for topic in PRESET_TOPICS:
            for seed in seeds:
                res = orch.run(
                    query=topic.query,
                    mode=mode,  # type: ignore[arg-type]
                    topic_id=topic.topic_id,
                    topic_title=topic.title,
                    seed=seed,
                    simulate_delay=False,
                )
                fm = res.final_metrics
                # 记录每轮质量轨迹（供修订收敛曲线绘制）
                round_scores = [rv["overall_score"] for rv in res.reviews]
                records.append(
                    {
                        "mode": mode,
                        "label": label,
                        "topic_id": topic.topic_id,
                        "topic_short": topic.short_label,
                        "seed": seed,
                        "overall_score": fm["overall_score"],
                        "groundedness_score": fm["groundedness_score"],
                        "citation_coverage": fm["citation_coverage"],
                        "subquestion_recall": fm["subquestion_recall"],
                        "structure_score": fm["structure_score"],
                        "evidence_count": fm["evidence_count"],
                        "revision_count": fm["revision_count"],
                        "passed": fm["passed"],
                        "total_tokens": res.total_tokens,
                        "latency_ms": res.total_latency_ms,
                        "round_scores": round_scores,
                    }
                )

    # 汇总各配置统计量（均值 ± 标准差）
    summary: list[dict] = []
    for mode, label in CONFIGS:
        rows = [r for r in records if r["mode"] == mode]
        arr = lambda k: np.array([r[k] for r in rows], dtype=float)
        summary.append(
            {
                "mode": mode,
                "label": label,
                "n": len(rows),
                "overall_mean": round(float(arr("overall_score").mean()), 4),
                "overall_std": round(float(arr("overall_score").std(ddof=1)), 4) if len(rows) > 1 else 0.0,
                "groundedness_mean": round(float(arr("groundedness_score").mean()), 4),
                "groundedness_std": round(float(arr("groundedness_score").std(ddof=1)), 4) if len(rows) > 1 else 0.0,
                "coverage_mean": round(float(arr("citation_coverage").mean()), 4),
                "coverage_std": round(float(arr("citation_coverage").std(ddof=1)), 4) if len(rows) > 1 else 0.0,
                "recall_mean": round(float(arr("subquestion_recall").mean()), 4),
                "recall_std": round(float(arr("subquestion_recall").std(ddof=1)), 4) if len(rows) > 1 else 0.0,
                "structure_mean": round(float(arr("structure_score").mean()), 4),
                "structure_std": round(float(arr("structure_score").std(ddof=1)), 4) if len(rows) > 1 else 0.0,
                "tokens_mean": round(float(arr("total_tokens").mean()), 2),
                "tokens_std": round(float(arr("total_tokens").std(ddof=1)), 2) if len(rows) > 1 else 0.0,
                "latency_mean_ms": round(float(arr("latency_ms").mean()), 2),
                "revisions_mean": round(float(arr("revision_count").mean()), 3),
                "pass_rate": round(float(np.mean([1.0 if r["passed"] else 0.0 for r in rows])), 4),
            }
        )

    # 修订轮次收敛统计（针对 full 模式，补齐提前终止轮次的最终得分）
    full_rows = [r for r in records if r["mode"] == "full"]
    round_trajectory = []
    for r_idx in range(3):
        vals = [
            row["round_scores"][r_idx] if r_idx < len(row["round_scores"]) else row["round_scores"][-1]
            for row in full_rows
        ]
        round_trajectory.append(
            {
                "round": r_idx,
                "mean": round(float(np.mean(vals)), 4),
                "std": round(float(np.std(vals, ddof=1)), 4) if len(vals) > 1 else 0.0,
                "n": len(vals),
            }
        )

    # 分课题 × 配置均值矩阵
    topic_matrix = []
    for topic in PRESET_TOPICS:
        row_obj = {"topic_id": topic.topic_id, "topic_short": topic.short_label, "scores": {}}
        for mode, _ in CONFIGS:
            vals = [r["overall_score"] for r in records if r["mode"] == mode and r["topic_id"] == topic.topic_id]
            row_obj["scores"][mode] = round(float(np.mean(vals)), 4)
        topic_matrix.append(row_obj)

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provider": provider,
        "model": "mars-sim-engine-v1" if provider == "mock" else model,
        "quality_threshold": 0.92,
        "max_revisions": 2,
        "num_topics": len(PRESET_TOPICS),
        "num_seeds": len(seeds),
        "seeds": seeds,
        "total_runs": len(records),
        "summary": summary,
        "round_trajectory": round_trajectory,
        "topic_matrix": topic_matrix,
    }

    (out_dir / "eval_summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "eval_runs.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    # 导出 CSV 明细与汇总
    with (out_dir / "eval_runs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fieldnames = [
            "mode", "label", "topic_id", "topic_short", "seed",
            "overall_score", "groundedness_score", "citation_coverage",
            "subquestion_recall", "structure_score", "evidence_count",
            "revision_count", "passed", "total_tokens", "latency_ms",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            writer.writerow({k: r[k] for k in fieldnames})

    with (out_dir / "eval_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        fieldnames = list(summary[0].keys())
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary)

    print(f"已完成 {len(records)} 次评测运行（引擎：{payload['model']}）")
    for s in summary:
        print(
            f"  {s['label']:<22} | 综合={s['overall_mean']:.3f}±{s['overall_std']:.3f} "
            f"| 锚定={s['groundedness_mean']:.3f} | 覆盖={s['coverage_mean']:.3f} "
            f"| 召回={s['recall_mean']:.3f} | 结构={s['structure_mean']:.3f} "
            f"| Token={s['tokens_mean']:.0f} | 修订={s['revisions_mean']:.2f}"
        )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="运行多智能体对照与消融实验")
    parser.add_argument("--provider", choices=["mock", "openai"], default="mock")
    parser.add_argument("--model", default="gpt-4o-mini")
    args = parser.parse_args()
    run_benchmark(provider=args.provider, model=args.model)


if __name__ == "__main__":
    main()
