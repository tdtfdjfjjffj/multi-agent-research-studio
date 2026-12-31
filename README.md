# 砚思 · 多智能体研报协作工作台

零重型外部依赖的多智能体研报协作应用（Python 3.12 标准库后端 + SSE 实时轨迹流 + 宣纸朱砂高审美 Web 工作台 + 可复现对照消融实验）。

- **完整实验报告**：[docs/EXPERIMENT_REPORT.md](./docs/EXPERIMENT_REPORT.md)（含架构图、源码解析、60 次实测对比与参考文献）
- **云端免费部署**：仓库已内置 `render.yaml` 与 `Procfile`，连接 Render / Zeabur / Railway 即可部署（`buildCommand` 留空，`startCommand` 为 `python -m src.server`）。

## 快速启动

```bash
# 1. 运行单元测试
pytest -q

# 2. 运行 60 次对照/消融实验（4 配置 × 5 课题 × 3 种子）
python experiments/run_eval.py

# 3. 生成 4 张投稿级科研配图（需要 matplotlib / numpy）
python experiments/plot_results.py

# 4. 启动 Web 工作台（默认 http://127.0.0.1:8765）
python -m src.server
```

## 双模式切换

- **离线仿真模式（默认）**：无需任何 API Key 即可跑通规划 → 检索 → 撰稿 → 审校闭环、双向引用高亮与完整消融实验。
- **在线 API 模式**：点击右上角「设置」，选择 `OpenAI 兼容 API`，填入任意兼容端点（DeepSeek、通义千问、OpenAI 或本地 Ollama）与模型名即可真实调用。API Key 仅驻留内存，不写入磁盘或浏览器本地存储。

## 目录结构

```text
multi-agent-research-studio/
├── src/
│   ├── config.py          # 运行配置与脱敏视图
│   ├── llm.py             # Mock + OpenAI 兼容双模式适配层
│   ├── knowledge.py       # 5 领域结构化实验语料库与混合检索
│   ├── tools.py           # 检索、引用核验、结构审计与覆盖率工具
│   ├── agents.py          # Planner / Researcher / Writer / Reviewer
│   ├── orchestrator.py    # 显式状态机、闭环回流与 B0/B1/B2 基线
│   └── server.py          # HTTP + SSE 实时服务
├── web/                   # 宣纸朱砂编辑部风格单页工作台
├── tests/                 # pytest 单元与集成测试
├── experiments/           # 评测脚本与 matplotlib 科研绘图脚本
├── results/               # 实测 JSON/CSV 数据与高清图表
└── docs/
    └── EXPERIMENT_REPORT.md
```

## 在线复跑评测

如需在真实大模型端点上复跑对照实验：

```bash
export OPENAI_BASE_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="your-key"
python experiments/run_eval.py --provider openai --model gpt-4o-mini
python experiments/plot_results.py
```
