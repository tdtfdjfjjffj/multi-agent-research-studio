"""投稿级多面板科研配图生成脚本（统一低饱和宣纸朱砂色板，300 dpi PNG + SVG）."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"

# 统一字体配置（兼容 Windows 常见中文字体）
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "PingFang SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.edgecolor"] = "#C9C3B8"
plt.rcParams["axes.linewidth"] = 0.9

# 统一低饱和学术色板（与 Web 宣纸朱砂主题同源）
PALETTE = {
    "single": "#8F8A82",       # 暖灰（B0 基线）
    "no_planner": "#C28840",   # 赭黄（B2 消融规划）
    "no_reviewer": "#5A7A8C",  # 石青（B1 消融审校）
    "full": "#B4432C",         # 朱砂赤（Ours 主方案）
}
BG_PAPER = "#FFFDF9"
INK = "#1C1B19"
MUTED = "#6B655D"
VERIFIED = "#2F5D50"


def _style_ax(ax: plt.Axes) -> None:
    ax.set_facecolor(BG_PAPER)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)
    ax.grid(axis="y", linestyle="--", linewidth=0.6, color="#E4DED3", alpha=0.85, zorder=0)
    ax.set_axisbelow(True)


def plot_fig1_architecture() -> None:
    """图 1：四智能体闭环状态机架构与数据流矢量示意图."""
    fig, ax = plt.subplots(figsize=(9.2, 4.0), facecolor=BG_PAPER)
    ax.set_facecolor(BG_PAPER)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.3)
    ax.axis("off")

    nodes = [
        (0.5, 2.25, 1.7, 1.15, "规划智能体\nPlanner", "拆解 4 维子问题\n分配检索预算", "#F6F3EC", INK),
        (2.8, 2.25, 1.75, 1.15, "检索智能体\nResearcher", "混合检索 + 去重\n建账 [E#] 锚点", "#F6F3EC", INK),
        (5.15, 2.25, 1.75, 1.15, "撰稿智能体\nWriter", "基于证据成稿\n标注引用溯源", "#F6F3EC", INK),
        (7.5, 2.25, 1.9, 1.15, "审校智能体\nReviewer", "4 维确定性核验\n路由决策与早停", "#FFF4F0", PALETTE["full"]),
    ]
    for x, y, w, h, title, desc, fc, ec in nodes:
        box = mpatches.FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.14",
            linewidth=1.5 if ec == PALETTE["full"] else 1.2, edgecolor=ec, facecolor=fc, zorder=3
        )
        ax.add_patch(box)
        ax.text(x + w / 2, y + h * 0.67, title, ha="center", va="center", fontsize=10.5, fontweight="bold", color=INK)
        ax.text(x + w / 2, y + h * 0.27, desc, ha="center", va="center", fontsize=7.8, color=MUTED, linespacing=1.35)

    # 共享状态底座
    state_bar = mpatches.FancyBboxPatch(
        (0.5, 0.35), 8.9, 0.72, boxstyle="round,pad=0.04,rounding_size=0.1",
        linewidth=1.0, edgecolor="#CFC8BC", facecolor="#F4F1EA", zorder=2
    )
    ax.add_patch(state_bar)
    ax.text(
        4.95, 0.71,
        "共享类型化状态与可观测事件流  |  SubQuestions  ·  EvidenceLedger [E1..En]  ·  Draft Markdown  ·  Trace (SSE / JSONL)",
        ha="center", va="center", fontsize=8.4, color=INK, fontweight="normal"
    )

    # 主前向箭头
    arrow_kw = dict(arrowstyle="-|>,head_width=0.22,head_length=0.3", lw=1.4, color="#4B463F")
    ax.annotate("", xy=(2.78, 2.82), xytext=(2.24, 2.82), arrowprops=arrow_kw)
    ax.annotate("", xy=(5.13, 2.82), xytext=(4.59, 2.82), arrowprops=arrow_kw)
    ax.annotate("", xy=(7.48, 2.82), xytext=(6.94, 2.82), arrowprops=arrow_kw)

    # 闭环回流箭头（标签加宣纸白衬底，避免压线）
    fb_kw = dict(arrowstyle="-|>,head_width=0.2,head_length=0.28", lw=1.4, color=PALETTE["full"], linestyle=(0, (4, 3)))
    ax.annotate("", xy=(6.02, 2.22), xytext=(8.10, 2.22),
                arrowprops=dict(**fb_kw, connectionstyle="arc3,rad=-0.34"))
    ax.text(
        7.06, 1.82, "定向修订（缺表/漏引）", ha="center", va="center", fontsize=7.9, color=PALETTE["full"],
        bbox=dict(boxstyle="round,pad=0.18", fc=BG_PAPER, ec="none", alpha=0.95), zorder=5
    )

    ax.annotate("", xy=(3.68, 2.22), xytext=(8.62, 2.22),
                arrowprops=dict(**fb_kw, connectionstyle="arc3,rad=-0.42"))
    ax.text(
        6.15, 1.32, "缺口补检（缺失研究维度时回流）", ha="center", va="center", fontsize=7.9, color=PALETTE["full"],
        bbox=dict(boxstyle="round,pad=0.18", fc=BG_PAPER, ec="none", alpha=0.95), zorder=5
    )

    # 顶部标题与通过出口（箭头从审校顶边竖直向上指向胶囊，避免穿框）
    ax.text(0.5, 3.88, "砚思 · 四智能体闭环研报协作状态机（StateGraph Architecture）", fontsize=12.5, fontweight="bold", color=INK)
    ax.annotate(
        "达标输出（Score ≥ τ）",
        xy=(8.45, 3.43), xytext=(8.45, 3.92),
        ha="center", va="center", fontsize=8.5, fontweight="bold", color=VERIFIED,
        bbox=dict(boxstyle="round,pad=0.3", fc="#EFF6F3", ec=VERIFIED, lw=1.0),
        arrowprops=dict(arrowstyle="<|-", color=VERIFIED, lw=1.3),
    )

    fig.tight_layout(pad=0.6)
    fig.savefig(RESULTS_DIR / "fig1_architecture.png", dpi=300, facecolor=BG_PAPER)
    fig.savefig(RESULTS_DIR / "fig1_architecture.svg", facecolor=BG_PAPER)
    plt.close(fig)


def plot_fig2_ablation(summary: list[dict]) -> None:
    """图 2：四配置 × 5 维质量指标分组柱状图（含误差棒 mean ± SD）."""
    metrics = [
        ("overall_mean", "overall_std", "综合质量分"),
        ("groundedness_mean", "groundedness_std", "证据锚定率"),
        ("coverage_mean", "coverage_std", "引用覆盖率"),
        ("recall_mean", "recall_std", "子问题召回"),
        ("structure_mean", "structure_std", "结构规范分"),
    ]
    x = np.arange(len(metrics))
    width = 0.19

    fig, ax = plt.subplots(figsize=(9.6, 4.7), facecolor=BG_PAPER)
    _style_ax(ax)

    for idx, row in enumerate(summary):
        means = [row[m[0]] for m in metrics]
        stds = [row[m[1]] for m in metrics]
        offset = (idx - 1.5) * width
        bars = ax.bar(
            x + offset, means, width,
            yerr=stds, capsize=3,
            error_kw=dict(ecolor="#3E3A35", lw=0.9, capthick=0.9),
            label=f"{row['label']} (n={row['n']})",
            color=PALETTE[row["mode"]],
            edgecolor="none",
            zorder=3,
        )
        # 仅在主方案与基线上标注数值，放在误差棒顶端上方，避免穿线碰撞
        if row["mode"] in ("full", "single"):
            for bar, val, sd in zip(bars, means, stds):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + sd + 0.018,
                    f"{val:.2f}",
                    ha="center", va="bottom",
                    fontsize=7.3,
                    color=PALETTE["full"] if row["mode"] == "full" else MUTED,
                    fontweight="bold" if row["mode"] == "full" else "normal",
                )

    ax.set_xticks(x)
    ax.set_xticklabels([m[2] for m in metrics], fontsize=10, color=INK)
    ax.set_ylim(0, 1.20)
    ax.set_ylabel("得分（0–1，越高越优）", fontsize=10, color=INK)
    ax.set_title("四种架构配置的多维度质量对比与消融分析（均值 ± 1 SD）", fontsize=12, fontweight="bold", color=INK, pad=12)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False, fontsize=9)

    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "fig2_ablation_comparison.png", dpi=300, facecolor=BG_PAPER, bbox_inches="tight")
    plt.close(fig)


def plot_fig3_dynamics(summary: list[dict], trajectory: list[dict], records: list[dict]) -> None:
    """图 3：双面板 — (a) 修订轮次质量收敛曲线；(b) Token 成本-质量帕累托分布."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 4.4), facecolor=BG_PAPER)
    _style_ax(ax1)
    _style_ax(ax2)

    # (a) 修订轮次收敛
    rounds = [t["round"] for t in trajectory]
    means = np.array([t["mean"] for t in trajectory])
    stds = np.array([t["std"] for t in trajectory])

    ax1.plot(rounds, means, color=PALETTE["full"], lw=2.3, marker="o", markersize=7, zorder=4, label="完整闭环（均值）")
    ax1.fill_between(rounds, np.clip(means - stds, 0, 1.0), np.clip(means + stds, 0, 1.0), color=PALETTE["full"], alpha=0.14, label="±1 SD 波动带")
    ax1.axhline(0.92, color=VERIFIED, linestyle="--", lw=1.2, label="审校阈值 τ = 0.92")
    for r, m in zip(rounds, means):
        ax1.text(r, m + 0.025, f"{m:.3f}", ha="center", va="bottom", fontsize=8.8, fontweight="bold", color=PALETTE["full"])
    ax1.set_xticks(rounds)
    ax1.set_xticklabels([f"第 {r} 轮" for r in rounds])
    ax1.set_ylim(0.55, 1.06)
    ax1.set_ylabel("综合质量分", fontsize=9.8, color=INK)
    ax1.set_title("(a) 闭环审校轮次收敛轨迹（n=15）", fontsize=10.8, fontweight="bold", color=INK, pad=10)
    ax1.legend(loc="lower right", frameon=False, fontsize=8.5)

    # (b) 成本-质量散点 + 均值质心
    for mode, color in PALETTE.items():
        pts = [r for r in records if r["mode"] == mode]
        xs = [r["total_tokens"] for r in pts]
        ys = [r["overall_score"] for r in pts]
        ax2.scatter(xs, ys, color=color, alpha=0.35, s=34, edgecolor="none", zorder=3)

    for row in summary:
        c = PALETTE[row["mode"]]
        ax2.scatter(row["tokens_mean"], row["overall_mean"], color=c, s=125, edgecolor=BG_PAPER, linewidth=1.6, zorder=5, label=row["label"])
        offsets = {
            "single": (140, -0.055, "left"),
            "no_reviewer": (150, -0.052, "left"),
            "no_planner": (0, -0.072, "center"),
            "full": (-140, -0.072, "right"),
        }
        dx, dy, ha = offsets.get(row["mode"], (60, 0.02, "left"))
        ax2.text(
            row["tokens_mean"] + dx, row["overall_mean"] + dy,
            f"{row['overall_mean']:.3f}",
            fontsize=8.2, color=c, fontweight="bold", ha=ha, va="center",
            bbox=dict(boxstyle="round,pad=0.16", fc=BG_PAPER, ec="none", alpha=0.84),
            zorder=6,
        )

    ax2.set_xlabel("平均 Token 消耗（Prompt + Completion）", fontsize=9.8, color=INK)
    ax2.set_ylabel("综合质量分", fontsize=9.8, color=INK)
    ax2.set_ylim(0.32, 1.06)
    ax2.set_title("(b) Token 成本与质量权衡分布", fontsize=10.8, fontweight="bold", color=INK, pad=10)
    ax2.legend(loc="lower right", frameon=False, fontsize=7.8)

    fig.tight_layout(w_pad=2.4)
    fig.savefig(RESULTS_DIR / "fig3_revision_dynamics.png", dpi=300, facecolor=BG_PAPER, bbox_inches="tight")
    plt.close(fig)


def plot_fig4_heatmap(topic_matrix: list[dict], summary: list[dict]) -> None:
    """图 4：分研究课题 × 架构配置综合得分热力矩阵."""
    modes = [s["mode"] for s in summary]
    mode_labels = [s["label"] for s in summary]
    topic_labels = [t["topic_short"] for t in topic_matrix]
    mat = np.array([[t["scores"][m] for m in modes] for t in topic_matrix])

    fig, ax = plt.subplots(figsize=(8.6, 4.3), facecolor=BG_PAPER)
    # 使用克制的低饱和暖色阶（宣纸白 → 浅赭 → 深朱砂）
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "paper_vermilion", ["#EFEBE3", "#E8C7B8", "#C96A53", "#8E2E1C"]
    )
    im = ax.imshow(mat, cmap=cmap, aspect="auto", vmin=0.38, vmax=1.0)

    ax.set_xticks(np.arange(len(modes)))
    ax.set_xticklabels(mode_labels, fontsize=9.2, color=INK)
    ax.set_yticks(np.arange(len(topic_labels)))
    ax.set_yticklabels(topic_labels, fontsize=9.6, color=INK)

    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            val = mat[i, j]
            txt_color = "#FFFDF9" if val >= 0.78 else INK
            ax.text(j, i, f"{val:.3f}", ha="center", va="center", fontsize=9.2, fontweight="bold" if val >= 0.90 else "normal", color=txt_color)

    cbar = fig.colorbar(im, ax=ax, fraction=0.032, pad=0.03)
    cbar.ax.tick_params(labelsize=8.5, colors=INK)
    cbar.set_label("综合质量分（每格 n=3 均值）", fontsize=9, color=INK)
    ax.set_title("跨领域研究课题 × 架构配置综合质量热力矩阵", fontsize=12, fontweight="bold", color=INK, pad=12)

    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "fig4_topic_heatmap.png", dpi=300, facecolor=BG_PAPER, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    summary_path = RESULTS_DIR / "eval_summary.json"
    runs_path = RESULTS_DIR / "eval_runs.json"
    if not summary_path.exists() or not runs_path.exists():
        raise FileNotFoundError("请先运行 python experiments/run_eval.py 生成实测数据。")
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    records = json.loads(runs_path.read_text(encoding="utf-8"))

    # 按 B0 -> B1 -> B2 -> Ours 统一展示顺序
    order = {"single": 0, "no_reviewer": 1, "no_planner": 2, "full": 3}
    ordered_summary = sorted(data["summary"], key=lambda r: order.get(r["mode"], 9))

    plot_fig1_architecture()
    plot_fig2_ablation(ordered_summary)
    plot_fig3_dynamics(ordered_summary, data["round_trajectory"], records)
    plot_fig4_heatmap(data["topic_matrix"], ordered_summary)
    print("已生成 4 张高清科研配图（results/fig1~fig4）。")


if __name__ == "__main__":
    main()
