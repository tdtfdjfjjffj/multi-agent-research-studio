/* 砚思 · 多智能体研报协作工作台前端逻辑 */

const FACET_LABELS = {
  mechanism: "核心机制",
  benchmark: "性能对比",
  limitation: "局限边界",
  engineering: "工程落地",
  safety: "安全合规",
};

const NODE_LABELS = {
  orchestrator: "状态机",
  planner: "规划",
  researcher: "检索",
  writer: "撰稿",
  reviewer: "审校",
};

const MODE_LABELS = {
  full: "完整闭环（四智能体）",
  no_reviewer: "无审校回流（消融）",
  no_planner: "无规划拆解（消融）",
  single: "单智能体基线",
};

const state = {
  topics: [],
  selectedTopic: null,
  pipelineMode: "full",
  running: false,
  lastResult: null,
  settings: null,
  activeEdgeAnim: null,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

let toastTimer = null;
function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("is-hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("is-hidden"), 2600);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/* ---------- 视图切换 ---------- */
function switchView(viewName) {
  $$(".nav-tab").forEach((btn) => {
    const active = btn.dataset.view === viewName;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  $$(".view").forEach((sec) => {
    sec.classList.toggle("is-active", sec.id === `view-${viewName}`);
  });
  if (viewName === "experiments") {
    loadExperiments();
  }
}

/* ---------- 拓扑动画控制 ---------- */
function resetTopology() {
  $$(".topo-node").forEach((n) => {
    n.classList.remove("is-active", "is-done", "is-skipped");
  });
  $$(".edge-line, .edge-feedback").forEach((e) => {
    e.classList.remove("is-active");
    e.setAttribute("marker-end", "url(#arrowInk)");
  });
  $("#pulseDot").setAttribute("opacity", "0");
}

function setNodeState(nodeName, status) {
  const node = document.querySelector(`.topo-node[data-node="${nodeName}"]`);
  if (!node) return;
  node.classList.remove("is-active", "is-done", "is-skipped");
  if (status) node.classList.add(`is-${status}`);
}

function highlightEdge(edgeId) {
  const edge = document.getElementById(edgeId);
  if (!edge) return;
  $$(".edge-line, .edge-feedback").forEach((e) => {
    e.classList.remove("is-active");
    e.setAttribute("marker-end", "url(#arrowInk)");
  });
  edge.classList.add("is-active");
  edge.setAttribute("marker-end", "url(#arrowAccent)");
  animatePulseAlong(edge);
}

function animatePulseAlong(pathEl) {
  if (state.activeEdgeAnim) cancelAnimationFrame(state.activeEdgeAnim);
  const dot = $("#pulseDot");
  const totalLen = pathEl.getTotalLength();
  const duration = 680;
  const start = performance.now();
  dot.setAttribute("opacity", "1");

  function frame(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const pt = pathEl.getPointAtLength(totalLen * eased);
    dot.setAttribute("cx", String(pt.x));
    dot.setAttribute("cy", String(pt.y));
    if (t < 1) {
      state.activeEdgeAnim = requestAnimationFrame(frame);
    } else {
      dot.setAttribute("opacity", "0");
    }
  }
  state.activeEdgeAnim = requestAnimationFrame(frame);
}

/* ---------- 轻量 Markdown 渲染（支持标题、三线表、粗体与可点击 [E#] 引用角标） ---------- */
function renderMarkdown(md) {
  const lines = md.replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;

  const formatInline = (text) => {
    let safe = escapeHtml(text);
    safe = safe.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\[(E\d+)\]([。，；：！？]?)/g, (_, id, punct) => {
      const tag = `<button type="button" class="cite-tag" data-anchor="${id}">${id}</button>`;
      return punct ? `<span class="cite-punct">${tag}${punct}</span>` : tag;
    });
    return safe;
  };

  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) {
      i++;
      continue;
    }
    if (line.startsWith("# ")) {
      out.push(`<h1>${formatInline(line.slice(2))}</h1>`);
      i++;
      continue;
    }
    if (line.startsWith("## ")) {
      out.push(`<h2>${formatInline(line.slice(3))}</h2>`);
      i++;
      continue;
    }
    if (line.startsWith("|") && i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) {
      const headerCells = line.split("|").slice(1, -1).map((c) => c.trim());
      i += 2; // 跳过表头分隔线
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        rows.push(lines[i].trim().split("|").slice(1, -1).map((c) => c.trim()));
        i++;
      }
      const thHtml = headerCells.map((h) => `<th>${formatInline(h)}</th>`).join("");
      const trHtml = rows
        .map((r) => `<tr>${r.map((c) => `<td>${formatInline(c)}</td>`).join("")}</tr>`)
        .join("");
      out.push(`<table class="editorial-table"><thead><tr>${thHtml}</tr></thead><tbody>${trHtml}</tbody></table>`);
      continue;
    }
    out.push(`<p>${formatInline(line)}</p>`);
    i++;
  }
  return out.join("\n");
}

/* ---------- 证据 ↔ 正文双向联动高亮 ---------- */
function highlightAnchor(anchor) {
  $$(".ev-card").forEach((c) => {
    c.classList.toggle("is-highlighted", c.dataset.anchor === anchor);
  });
  $$(".cite-tag").forEach((t) => {
    t.classList.toggle("is-active", t.dataset.anchor === anchor);
  });
  $$("#reportBody p").forEach((p) => {
    const has = Boolean(p.querySelector(`.cite-tag[data-anchor="${anchor}"]`));
    p.classList.toggle("is-highlighted", has);
  });

  const card = document.querySelector(`.ev-card[data-anchor="${anchor}"]`);
  if (card) {
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

/* ---------- 渲染最终协作结果 ---------- */
function renderResult(result) {
  state.lastResult = result;
  const stage = $("#resultStage");
  stage.classList.remove("is-hidden");

  const m = result.final_metrics || {};
  const strip = $("#metricsStrip");
  strip.innerHTML = [
    { label: "综合质量分", value: Number(m.overall_score ?? 0).toFixed(3), cls: "is-primary" },
    { label: "证据锚定率", value: `${Math.round((m.groundedness_score ?? 0) * 100)}%`, cls: m.groundedness_score >= 0.9 ? "is-verified" : "" },
    { label: "引用覆盖率", value: `${Math.round((m.citation_coverage ?? 0) * 100)}%`, cls: "" },
    { label: "子问题召回", value: `${Math.round((m.subquestion_recall ?? 0) * 100)}%`, cls: "" },
    { label: "修订轮次 / Token", value: `${m.revision_count ?? 0} 轮 · ${result.total_tokens ?? 0}`, cls: "" },
  ]
    .map(
      (item) => `
      <div class="metric-item ${item.cls}">
        <div class="metric-label">${escapeHtml(item.label)}</div>
        <div class="metric-value">${escapeHtml(item.value)}</div>
      </div>`
    )
    .join("");

  // 渲染证据台账
  const ledger = result.evidence_ledger || [];
  $("#evidenceCount").textContent = `${ledger.length} 条`;
  $("#evidenceList").innerHTML = ledger
    .map(
      (ev) => `
      <div class="ev-card" data-anchor="${escapeHtml(ev.anchor)}">
        <div class="ev-top">
          <span class="ev-anchor">${escapeHtml(ev.anchor)}</span>
          <span class="ev-facet">${escapeHtml(FACET_LABELS[ev.facet] || ev.facet)}</span>
        </div>
        <div class="ev-title">${escapeHtml(ev.title)}</div>
        <p class="ev-excerpt">${escapeHtml(ev.excerpt)}</p>
        <div class="ev-source">${escapeHtml(ev.source)} · ${escapeHtml(ev.year)}</div>
      </div>`
    )
    .join("");

  $$(".ev-card").forEach((card) => {
    card.addEventListener("click", () => highlightAnchor(card.dataset.anchor));
  });

  // 渲染报告正文
  $("#reportBody").innerHTML = renderMarkdown(result.report_markdown || "");
  $$(".cite-tag").forEach((tag) => {
    tag.addEventListener("click", () => highlightAnchor(tag.dataset.anchor));
  });

  // 渲染子问题与审校记录（默认在折叠面板中）
  $("#sqList").innerHTML = (result.sub_questions || [])
    .map(
      (sq) => `
      <div class="compact-row">
        <strong>${escapeHtml(sq.sq_id)} · ${escapeHtml(FACET_LABELS[sq.facet] || sq.facet)}</strong><br/>
        ${escapeHtml(sq.question)}
      </div>`
    )
    .join("");

  $("#reviewList").innerHTML = (result.reviews || [])
    .map(
      (rv) => `
      <div class="compact-row">
        <strong>第 ${rv.revision} 轮 · ${Number(rv.overall_score).toFixed(3)}（${rv.passed ? "通过" : "触发回流"}）</strong><br/>
        ${rv.issues && rv.issues.length ? escapeHtml(rv.issues.join("；")) : "引用与结构检查全部通过。"}
      </div>`
    )
    .join("");

  $("#traceTimeline").innerHTML = (result.trace || [])
    .map(
      (e) => `
      <li>
        <span class="trace-time">${Number(e.ts_ms).toFixed(0)} ms</span>
        <span class="trace-node">${escapeHtml(NODE_LABELS[e.node] || e.node)}</span>
        <span>${escapeHtml(e.message)}</span>
      </li>`
    )
    .join("");

  stage.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ---------- 实时 SSE 运行协作 ---------- */
async function startCollaboration(ev) {
  ev.preventDefault();
  if (state.running) return;
  const query = $("#queryInput").value.trim();
  if (!query) {
    showToast("请先输入研究课题或选择下方示例");
    $("#queryInput").focus();
    return;
  }

  state.running = true;
  resetTopology();
  const runBtn = $("#runBtn");
  runBtn.disabled = true;
  runBtn.textContent = "正在协作";
  const statusEl = $("#runStateLabel");
  statusEl.textContent = "协作中";
  statusEl.className = "topology-status is-running";
  $("#liveCaption").textContent = "正在初始化状态机并调度智能体……";

  let prevNode = null;
  try {
    const resp = await fetch("/api/runs/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        mode: state.pipelineMode,
        topic_id: state.selectedTopic?.topic_id || null,
        topic_title: state.selectedTopic?.title || null,
        seed: 42,
      }),
    });

    if (!resp.ok) {
      const errData = await resp.json().catch(() => ({}));
      throw new Error(errData.error || `请求失败（HTTP ${resp.status}）`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        let evtName = "message";
        let dataLine = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) evtName = line.slice(6).trim();
          if (line.startsWith("data:")) dataLine += line.slice(5).trim();
        }
        if (!dataLine) continue;
        const payload = JSON.parse(dataLine);

        if (evtName === "trace") {
          handleTraceEvent(payload, prevNode);
          if (payload.type === "node_start") prevNode = payload.node;
        } else if (evtName === "result") {
          statusEl.textContent = "已完成";
          statusEl.className = "topology-status is-done";
          $("#liveCaption").textContent = `协作完成，综合质量分 ${Number(payload.final_metrics?.overall_score ?? 0).toFixed(3)}，共 ${payload.revision_count} 轮修订。`;
          renderResult(payload);
          showToast("研报已生成并完成引用核验");
          await reader.cancel().catch(() => {});
          return;
        } else if (evtName === "error") {
          throw new Error(payload.message || "执行出错");
        }
      }
    }
  } catch (err) {
    statusEl.textContent = "异常";
    statusEl.className = "topology-status";
    $("#liveCaption").textContent = err.message || "运行失败，请检查设置后重试。";
    showToast(err.message || "运行失败");
  } finally {
    state.running = false;
    runBtn.disabled = false;
    runBtn.textContent = "开始协作";
  }
}

function handleTraceEvent(evt, prevNode) {
  const { type, node, message } = evt;
  $("#liveCaption").textContent = message;

  if (type === "node_start") {
    if (prevNode === "planner" && node === "researcher") highlightEdge("edge-planner-researcher");
    if (prevNode === "researcher" && node === "writer") highlightEdge("edge-researcher-writer");
    if (prevNode === "writer" && node === "reviewer") highlightEdge("edge-writer-reviewer");
    setNodeState(node, "active");
  } else if (type === "node_done" || type === "review_done") {
    setNodeState(node, "done");
  } else if (type === "node_skipped") {
    setNodeState(node, "skipped");
  } else if (type === "route_feedback") {
    if (evt.payload?.to === "researcher") {
      highlightEdge("edge-reviewer-researcher");
    } else {
      highlightEdge("edge-reviewer-writer");
    }
  }
}

/* ---------- 加载预设课题与运行配置 ---------- */
async function loadBootstrap() {
  try {
    const [healthRes, topicsRes] = await Promise.all([
      fetch("/api/health"),
      fetch("/api/topics"),
    ]);
    const health = await healthRes.json();
    const topicsData = await topicsRes.json();
    state.settings = health.settings;
    syncSettingsUI();

    state.topics = topicsData.topics || [];
    const row = $("#topicRow");
    row.innerHTML = state.topics
      .map(
        (t) => `<button type="button" class="topic-chip" data-tid="${escapeHtml(t.topic_id)}">${escapeHtml(t.short_label)}</button>`
      )
      .join("");

    $$(".topic-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const t = state.topics.find((item) => item.topic_id === chip.dataset.tid);
        if (!t) return;
        state.selectedTopic = t;
        $("#queryInput").value = t.query;
        $$(".topic-chip").forEach((c) => c.classList.toggle("is-selected", c === chip));
      });
    });

    // 默认预填第一个课题，减少用户空屏犹豫
    if (state.topics.length) {
      const firstChip = row.querySelector(".topic-chip");
      if (firstChip) firstChip.click();
    }
  } catch {
    showToast("初始化失败，请确认后端服务正在运行");
  }
}

function syncSettingsUI() {
  const s = state.settings;
  if (!s) return;
  const badge = $("#modeBadge");
  const isOnline = s.provider === "openai";
  badge.classList.toggle("is-online", isOnline);
  $("#modeBadgeLabel").textContent = isOnline ? `在线 · ${s.model}` : "离线仿真";

  $("#providerSelect").value = s.provider;
  $("#apiBaseInput").value = s.api_base || "";
  $("#modelInput").value = s.model || "";
  $("#maxRevInput").value = s.max_revisions ?? 2;
  $("#thresholdInput").value = s.quality_threshold ?? 0.84;
  $("#keyMaskHint").textContent = s.has_api_key ? `当前已缓存密钥：${s.api_key_masked}` : "当前未设置密钥";
  $("#apiFields").classList.toggle("is-hidden", !isOnline);
}

/* ---------- 加载实验对比结果 ---------- */
async function loadExperiments() {
  try {
    const res = await fetch("/api/experiments");
    const data = await res.json();
    if (!data || data.available === false || !Array.isArray(data.summary)) {
      $("#expEmpty").classList.remove("is-hidden");
      $("#expContent").classList.add("is-hidden");
      return;
    }
    $("#expEmpty").classList.add("is-hidden");
    $("#expContent").classList.remove("is-hidden");

    const order = { single: 0, no_reviewer: 1, no_planner: 2, full: 3 };
    const ordered = [...data.summary].sort((a, b) => (order[a.mode] ?? 9) - (order[b.mode] ?? 9));
    const bestScore = Math.max(...ordered.map((r) => r.overall_mean));
    const tbody = $("#expSummaryTable tbody");
    tbody.innerHTML = ordered
      .map(
        (r) => `
        <tr class="${r.overall_mean === bestScore ? "is-best" : ""}">
          <td>${escapeHtml(r.label)}</td>
          <td class="num">${r.overall_mean.toFixed(3)} ± ${r.overall_std.toFixed(3)}</td>
          <td class="num">${(r.groundedness_mean * 100).toFixed(1)}%</td>
          <td class="num">${(r.coverage_mean * 100).toFixed(1)}%</td>
          <td class="num">${(r.recall_mean * 100).toFixed(1)}%</td>
          <td class="num">${(r.structure_mean * 100).toFixed(1)}%</td>
          <td class="num">${Math.round(r.tokens_mean)}</td>
          <td class="num">${r.revisions_mean.toFixed(2)}</td>
        </tr>`
      )
      .join("");

    // 表头数值列同步右对齐
    $$("#expSummaryTable thead th").forEach((th, idx) => {
      if (idx > 0) th.classList.add("num");
    });

    $("#expFootnote").textContent =
      `数据来源：results/eval_summary.json · 引擎：${data.provider === "mock" ? "离线确定性仿真引擎" : data.model} · ` +
      `样本规模：${data.num_topics} 个课题 × ${data.num_seeds} 组随机种子 × ${ordered.length} 种配置 = ${data.total_runs} 次实测运行。`;

    // 防止图表缓存并避免首次空请求 aborted
    const ts = Date.now();
    $$("#figureGrid img").forEach((img) => {
      const base = img.dataset.src || img.getAttribute("src")?.split("?")[0];
      if (base) img.setAttribute("src", `${base}?t=${ts}`);
    });
  } catch {
    showToast("加载实验结果失败");
  }
}

/* ---------- 事件绑定 ---------- */
function bindEvents() {
  $$(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  $$(".chip-mode").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pipelineMode = btn.dataset.mode;
      $$(".chip-mode").forEach((b) => b.classList.toggle("is-active", b === btn));
    });
  });

  $("#runForm").addEventListener("submit", startCollaboration);

  $("#copyReportBtn").addEventListener("click", async () => {
    if (!state.lastResult?.report_markdown) return;
    try {
      await navigator.clipboard.writeText(state.lastResult.report_markdown);
      showToast("已复制 Markdown 研报");
    } catch {
      showToast("复制失败，请手动选取文本");
    }
  });

  $("#toggleTraceBtn").addEventListener("click", () => {
    const drawer = $("#traceDrawer");
    const hidden = drawer.classList.toggle("is-hidden");
    $("#toggleTraceBtn").textContent = hidden ? "展开运行明细" : "收起运行明细";
  });

  $("#refreshExpBtn").addEventListener("click", loadExperiments);

  // 设置与导入资料抽屉
  const openModal = (id) => $(`#${id}`).classList.remove("is-hidden");
  const closeModal = (id) => $(`#${id}`).classList.add("is-hidden");

  $("#openSettingsBtn").addEventListener("click", () => openModal("settingsModal"));
  $("#modeBadge").addEventListener("click", () => openModal("settingsModal"));
  $("#openDocsBtn").addEventListener("click", () => openModal("docsModal"));

  $$("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });

  $$(".drawer-backdrop").forEach((bg) => {
    bg.addEventListener("click", (e) => {
      if (e.target === bg) bg.classList.add("is-hidden");
    });
  });

  $("#providerSelect").addEventListener("change", (e) => {
    $("#apiFields").classList.toggle("is-hidden", e.target.value !== "openai");
  });

  $("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      provider: $("#providerSelect").value,
      api_base: $("#apiBaseInput").value.trim(),
      model: $("#modelInput").value.trim(),
      api_key: $("#apiKeyInput").value.trim(),
      max_revisions: Number($("#maxRevInput").value),
      quality_threshold: Number($("#thresholdInput").value),
    };
    const res = await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const updated = await res.json();
    if (!res.ok) {
      showToast(updated.error || "保存失败");
      return;
    }
    state.settings = updated;
    $("#apiKeyInput").value = "";
    syncSettingsUI();
    closeModal("settingsModal");
    showToast("设置已保存");
  });

  $("#docsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = $("#docTitleInput").value.trim();
    const content = $("#docContentInput").value.trim();
    const res = await fetch("/api/documents", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, content }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "导入失败");
      return;
    }
    $("#docTitleInput").value = "";
    $("#docContentInput").value = "";
    closeModal("docsModal");
    showToast(`已加入检索库，当前共 ${data.doc_count} 篇资料`);
  });

  // 拓扑节点点击提示当前模式职责
  const nodeTips = {
    planner: "规划节点（Planner）：将复杂课题拆解为 4 个互补子问题维度，并分配检索预算。",
    researcher: "检索节点（Researcher）：执行 BM25-lite 混合检索，去重并构建带 [E#] 锚点的证据台账。",
    writer: "撰稿节点（Writer）：仅依据证据台账合成结构化研报，并在关键结论后标注引用编号。",
    reviewer: "审校节点（Reviewer）：运行确定性校验工具检测越界引用与覆盖缺口，触发定向回流修订。",
  };
  $$(".topo-node").forEach((node) => {
    node.addEventListener("click", () => {
      const tip = nodeTips[node.dataset.node];
      if (tip) $("#liveCaption").textContent = tip;
    });
  });
}

bindEvents();
loadBootstrap();
