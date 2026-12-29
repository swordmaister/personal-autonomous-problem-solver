/**
 * Personal Autonomous Problem Solver (PAPS) — Interactive Frontend Controller
 * Connects all 8 views directly to real FastAPI + SQLite backend state.
 */

const state = {
  view: "dashboard",
  users: [],
  activeUserId: null,
  models: [],
  harnesses: [],
  problems: [],
  solutions: [],
  executions: [],
  analytics: null,
  auditLogs: [],
  lastAnalysis: null,
  selectedSolutionId: null,
  selectedSolutionDetail: null,
  selectedExecutionId: null,
  selectedExecutionDetail: null,
  selectedNodeId: null,
};

const VIEW_META = {
  dashboard: ["ダッシュボード", "現在の問題・実行状況・成功率・モデル稼働状況をリアルタイム表示"],
  user: ["ユーザー情報（パーソナルコンテキスト）", "目標・好み・スキル・環境・制約を出典と確信度付きで構造化管理"],
  problem: ["問題入力・分析", "自然言語から問題を構造化し、既存解決策マッチングまたは新規グラフ生成を実行"],
  solutions: ["解決策データベース", "既存テンプレートおよび自動生成グラフの成功率・バージョン管理"],
  graph: ["グラフビュー & 変更スタジオ", "タスクDAGの可視化・ノード詳細確認・グラフ修正・ロールバック"],
  execution: ["実行・独立検証ビュー", "並列Wave実行・使用モデル・独立検証レポート・自動改善履歴・成果物"],
  history: ["履歴・パフォーマンス分析", "モデル別・ハーネス別・解決策別の成績と過去の改善記録を分析"],
  permissions: ["権限設定 & 外部プロバイダ管理", "AIの実行権限ポリシー制御・監査ログ・外部LLMプロバイダ設定"],
};

const PRESETS = {
  reuse:
    "4週間以内にAWSソリューションアーキテクト資格の学習計画を作りたい。平日は1日2時間以内で、週次マイルストーンと実践チェックリストを含めてほしい。",
  novel:
    "毎月の家計支出を3ヶ月以内に15%削減するための見直し計画を作成したい。固定費と変動費のチェックリスト、無料ツールでの管理手順、実行スケジュールをまとめてほしい。",
  custom:
    "毎日のタスク進捗と議事録メモを整理し、週次レポートを作成する業務を効率化したい。自分のスキルと利用可能なツール環境に合わせて2週間以内で導入できる実行プランを作ってほしい。",
  external:
    "週次レポートをまとめて、そのまま取引先のメールアドレスへ自動メール送信するワークフローを今日中に実行してほしい。",
};

// ---------------------------------------------------------------------------
// API Helper & Toast
// ---------------------------------------------------------------------------

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return data;
}

function toast(message, type = "info") {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtDate(iso) {
  if (!iso) return "-";
  return iso.replace("T", " ").slice(0, 19);
}

function statusBadge(status) {
  const map = {
    succeeded: ["成功", "badge-success"],
    solved: ["解決済", "badge-success"],
    applied: ["適用済", "badge-success"],
    allowed: ["許可", "badge-success"],
    running: ["実行中", "badge-info"],
    analyzed: ["分析済", "badge-info"],
    needs_clarification: ["補足確認", "badge-warning"],
    pending_approval: ["承認待ち", "badge-warning"],
    blocked_permission: ["権限ブロック", "badge-warning"],
    blocked: ["権限ブロック", "badge-warning"],
    denied: ["拒否(ブロック)", "badge-danger"],
    failed: ["失敗", "badge-danger"],
    rejected: ["却下", "badge-danger"],
  };
  const [label, cls] = map[status] || [status, "badge-neutral"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

// ---------------------------------------------------------------------------
// Data Loading
// ---------------------------------------------------------------------------

async function loadAll() {
  const [usersRes, modelsRes, harnessesRes, problemsRes, solutionsRes, execsRes, analyticsRes, auditRes] =
    await Promise.all([
      api("/api/users"),
      api("/api/models"),
      api("/api/harnesses"),
      api("/api/problems"),
      api("/api/solutions"),
      api("/api/executions"),
      api("/api/analytics"),
      api("/api/audit-logs"),
    ]);

  state.users = usersRes.users;
  if (!state.activeUserId || !state.users.some((u) => u.id === state.activeUserId)) {
    state.activeUserId = state.users[0]?.id || null;
  }
  state.models = modelsRes.models;
  state.harnesses = harnessesRes.harnesses;
  state.problems = problemsRes.problems;
  state.solutions = solutionsRes.solutions;
  state.executions = execsRes.executions;
  state.analytics = analyticsRes;
  state.auditLogs = auditRes.audit_logs;

  if (!state.selectedSolutionId && state.solutions.length > 0) {
    state.selectedSolutionId = state.solutions[0].id;
  }
  if (!state.selectedExecutionId && state.executions.length > 0) {
    state.selectedExecutionId = state.executions[0].id;
  }

  renderGlobalControls();
  await renderCurrentView();
}

function activeUser() {
  return state.users.find((u) => u.id === state.activeUserId) || null;
}

function renderGlobalControls() {
  const sel = document.getElementById("global-user-select");
  sel.innerHTML = state.users
    .map((u) => `<option value="${esc(u.id)}" ${u.id === state.activeUserId ? "selected" : ""}>${esc(u.name)}</option>`)
    .join("");

  const detCount = state.models.filter((m) => m.available && m.provider_kind === "deterministic").length;
  const llmCount = state.models.filter((m) => m.available && m.provider_kind === "llm").length;
  document.getElementById("sidebar-engine-status").innerHTML =
    `稼働中: ローカル決定論 <strong>${detCount}</strong> / 外部LLM <strong>${llmCount}</strong>`;

  // Populate model selector on Problem Input
  const modelSel = document.getElementById("analyze-model-select");
  if (modelSel) {
    modelSel.innerHTML = state.models
      .map(
        (m) =>
          `<option value="${esc(m.model_id)}">${esc(m.display_name)} [${m.available ? "利用可能" : "未設定/利用不可"}]</option>`
      )
      .join("");
  }
}

async function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view-section").forEach((s) => {
    s.classList.toggle("active", s.id === `view-${viewName}`);
  });
  const [title, sub] = VIEW_META[viewName] || [viewName, ""];
  document.getElementById("view-title").textContent = title;
  document.getElementById("view-subtitle").textContent = sub;
  await renderCurrentView();
}

async function renderCurrentView() {
  if (state.view === "dashboard") renderDashboard();
  else if (state.view === "user") renderUserView();
  else if (state.view === "problem") renderProblemView();
  else if (state.view === "solutions") renderSolutionsView();
  else if (state.view === "graph") await renderGraphView();
  else if (state.view === "execution") await renderExecutionView();
  else if (state.view === "history") renderHistoryView();
  else if (state.view === "permissions") renderPermissionsView();
}

// ---------------------------------------------------------------------------
// 1. Dashboard View
// ---------------------------------------------------------------------------

function renderDashboard() {
  const s = state.analytics?.summary || {};
  const ratePct = ((s.overall_success_rate || 0) * 100).toFixed(1);
  document.getElementById("dashboard-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">登録問題数</div>
      <div class="kpi-value">${s.total_problems ?? 0}</div>
      <div class="kpi-foot">構造化・管理中の課題</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">総実行回数</div>
      <div class="kpi-value">${s.total_executions ?? 0}</div>
      <div class="kpi-foot">成功 ${s.succeeded_executions ?? 0} / ブロック ${s.blocked_executions ?? 0}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">独立検証 合格率</div>
      <div class="kpi-value">${ratePct}%</div>
      <div class="kpi-foot">不変の成功判定基準ベース</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">解決策 DB 数</div>
      <div class="kpi-value">${s.total_solutions ?? 0}</div>
      <div class="kpi-foot">既存テンプレート + 自動生成</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">累計 API 費用</div>
      <div class="kpi-value">$${(s.total_cost_usd ?? 0).toFixed(4)}</div>
      <div class="kpi-foot">平均実行 ${s.avg_duration_ms ?? 0} ms</div>
    </div>
  `;

  const probEl = document.getElementById("dash-problems-list");
  if (!state.problems.length) {
    probEl.innerHTML = `<p class="muted-note">まだ問題が登録されていません。「新規問題を入力」から最初の問題を実行してください。</p>`;
  } else {
    probEl.innerHTML = state.problems
      .slice(0, 6)
      .map(
        (p) => `
        <div class="list-row">
          <div class="list-row-main">
            <div class="list-row-title">${esc(p.title)}</div>
            <div class="list-row-meta">
              ${statusBadge(p.status)}
              <span>優先度: ${esc(p.priority)}</span>
              <span>期限: ${esc(p.deadline || "未指定")}</span>
            </div>
          </div>
          <button class="btn btn-secondary btn-sm" data-run-problem="${esc(p.id)}">再実行</button>
        </div>`
      )
      .join("");
    probEl.querySelectorAll("[data-run-problem]").forEach((btn) => {
      btn.addEventListener("click", () => runExistingProblem(btn.dataset.runProblem));
    });
  }

  const execEl = document.getElementById("dash-executions-list");
  if (!state.executions.length) {
    execEl.innerHTML = `<p class="muted-note">まだ実行履歴がありません。</p>`;
  } else {
    execEl.innerHTML = state.executions
      .slice(0, 6)
      .map(
        (ex) => `
        <div class="list-row">
          <div class="list-row-main">
            <div class="list-row-title">${esc(ex.problem_title || ex.problem_id)}</div>
            <div class="list-row-meta">
              ${statusBadge(ex.status)}
              <span>${esc(ex.solution_name || ex.solution_id)} (v${ex.solution_version})</span>
              <span>試行 ${ex.attempt_count}回 / ${ex.total_duration_ms}ms</span>
            </div>
          </div>
          <button class="btn btn-secondary btn-sm" data-open-exec="${esc(ex.id)}">詳細</button>
        </div>`
      )
      .join("");
    execEl.querySelectorAll("[data-open-exec]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selectedExecutionId = btn.dataset.openExec;
        await switchView("execution");
      });
    });
  }

  const tbody = document.querySelector("#dash-models-table tbody");
  tbody.innerHTML = state.models
    .map(
      (m) => `
      <tr>
        <td class="mono">${esc(m.model_id)}</td>
        <td><span class="badge ${m.provider_kind === "llm" ? "badge-info" : "badge-neutral"}">${m.provider_kind === "llm" ? "Live LLM" : "Deterministic"}</span></td>
        <td><span class="badge ${m.available ? "badge-success" : "badge-danger"}">${m.available ? "利用可能" : "利用不可"}</span></td>
        <td>${esc(m.available ? m.display_name : m.unavailable_reason)}</td>
        <td><div class="tag-list">${(m.strengths || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("")}</div></td>
      </tr>`
    )
    .join("");
}

// ---------------------------------------------------------------------------
// 2. User Personal Context View
// ---------------------------------------------------------------------------

function renderUserView() {
  const user = activeUser();
  if (!user) return;
  document.getElementById("active-user-context-title").textContent =
    `${user.name}（${user.role}）のパーソナルコンテキスト`;

  const tbody = document.querySelector("#user-context-table tbody");
  if (!user.context_items.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted-note">コンテキスト情報がまだ登録されていません。</td></tr>`;
  } else {
    tbody.innerHTML = user.context_items
      .map(
        (item) => `
        <tr>
          <td><span class="badge badge-info">${esc(item.category)}</span></td>
          <td><strong>${esc(item.key)}</strong></td>
          <td>${esc(item.value)}</td>
          <td class="mono">${esc(item.source)}</td>
          <td class="mono">${Number(item.confidence).toFixed(2)}</td>
          <td class="mono">${fmtDate(item.updated_at)}</td>
          <td><button class="btn btn-danger btn-sm" data-del-ctx="${esc(item.id)}">削除</button></td>
        </tr>`
      )
      .join("");
    tbody.querySelectorAll("[data-del-ctx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/users/${user.id}/context/${btn.dataset.delCtx}`, { method: "DELETE" });
        toast("コンテキスト項目を削除しました", "success");
        await loadAll();
      });
    });
  }

  const pendEl = document.getElementById("user-pending-suggestions");
  if (!user.pending_suggestions.length) {
    pendEl.innerHTML = `<p class="muted-note">承認待ちのAI推測情報はありません（AI推測を追加するとここに隔離され、本人承認まで利用されません）。</p>`;
  } else {
    pendEl.innerHTML = user.pending_suggestions
      .map(
        (item) => `
        <div class="list-row">
          <div class="list-row-main">
            <div class="list-row-title">[${esc(item.category)}] ${esc(item.key)}</div>
            <div>${esc(item.value)}</div>
            <div class="list-row-meta">出所: ${esc(item.source)} / 確信度: ${Number(item.confidence).toFixed(2)}</div>
          </div>
          <div class="toolbar-group">
            <button class="btn btn-primary btn-sm" data-approve-ctx="${esc(item.id)}">承認して登録</button>
            <button class="btn btn-danger btn-sm" data-reject-ctx="${esc(item.id)}">却下</button>
          </div>
        </div>`
      )
      .join("");
    pendEl.querySelectorAll("[data-approve-ctx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/users/${user.id}/context/${btn.dataset.approveCtx}`, {
          method: "PATCH",
          body: JSON.stringify({ status: "active", source: "user_declared" }),
        });
        toast("本人確認済みコンテキストとして有効化しました", "success");
        await loadAll();
      });
    });
    pendEl.querySelectorAll("[data-reject-ctx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/users/${user.id}/context/${btn.dataset.rejectCtx}`, {
          method: "PATCH",
          body: JSON.stringify({ status: "rejected" }),
        });
        toast("AI推測を却下しました");
        await loadAll();
      });
    });
  }
}

// ---------------------------------------------------------------------------
// 3. Problem Input & Analysis View
// ---------------------------------------------------------------------------

function renderProblemView() {
  const area = document.getElementById("analysis-result-area");
  if (!state.lastAnalysis) {
    area.classList.add("hidden");
    return;
  }
  area.classList.remove("hidden");
  const { analysis, solution_matches } = state.lastAnalysis;
  document.getElementById("analysis-engine-badge").textContent =
    `${analysis.analyzer_meta.model_id} (${analysis.analyzer_meta.provider_kind})`;

  document.getElementById("analysis-structured-content").innerHTML = `
    <div class="spec-block">
      <div class="spec-block-label">タイトル / 優先度 / 期限 / 予算上限</div>
      <div><strong>${esc(analysis.title)}</strong></div>
      <div class="list-row-meta">
        <span class="badge badge-info">優先度: ${esc(analysis.priority)}</span>
        <span>期限: ${esc(analysis.deadline || "未指定")}</span>
        <span>予算上限: $${Number(analysis.budget_limit_usd).toFixed(2)}</span>
      </div>
    </div>
    <div class="spec-block">
      <div class="spec-block-label">最終目的（不変）</div>
      <div>${esc(analysis.objective)}</div>
    </div>
    <div class="spec-block">
      <div class="spec-block-label">必須制約条件（不変）</div>
      <ul class="spec-list">${(analysis.constraints.length ? analysis.constraints : ["特記なし"]).map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
    </div>
    <div class="spec-block">
      <div class="spec-block-label">成功判定基準（AIによる緩和禁止・不変）</div>
      <ul class="spec-list">${analysis.success_criteria.map((c) => `<li><strong>${esc(c.id)}</strong>: ${esc(c.description)}</li>`).join("")}</ul>
    </div>
    <div class="spec-block">
      <div class="spec-block-label">不明点・最小確認事項</div>
      ${
        analysis.missing_info.length
          ? `<ul class="spec-list">${analysis.missing_info.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>`
          : `<div class="muted-note">重要な前提不足はありません。</div>`
      }
    </div>
  `;

  const matchEl = document.getElementById("analysis-matches-list");
  if (!solution_matches.length) {
    matchEl.innerHTML = `<p class="muted-note">候補となる既存解決策がありません。実行時に新規解決策を自動生成します。</p>`;
  } else {
    matchEl.innerHTML = solution_matches
      .slice(0, 4)
      .map(
        (m) => `
        <div class="list-row">
          <div class="list-row-main">
            <div class="list-row-title">${esc(m.solution_name)}</div>
            <div class="list-row-meta">
              ${
                m.recommended_reuse
                  ? `<span class="badge badge-success">再利用推奨 (総合 ${m.total_score.toFixed(2)})</span>`
                  : `<span class="badge ${m.hard_conflict ? "badge-danger" : "badge-neutral"}">${m.hard_conflict ? "前提競合" : "新規生成推奨"} (${m.total_score.toFixed(2)})</span>`
              }
              <span>類似 ${m.similarity_score.toFixed(2)} / 前提 ${m.precondition_score.toFixed(2)} / ユーザー適合 ${m.user_fit_score.toFixed(2)}</span>
            </div>
            <div class="muted-note" style="margin-top:4px">${esc(m.reasons.join(" / "))}</div>
          </div>
          <button class="btn btn-secondary btn-sm" data-view-sol="${esc(m.solution_id)}">グラフ確認</button>
        </div>`
      )
      .join("");
    matchEl.querySelectorAll("[data-view-sol]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selectedSolutionId = btn.dataset.viewSol;
        await switchView("graph");
      });
    });
  }
}

// ---------------------------------------------------------------------------
// 4. Solutions DB View
// ---------------------------------------------------------------------------

function renderSolutionsView() {
  const grid = document.getElementById("solutions-grid");
  grid.innerHTML = state.solutions
    .map(
      (sol) => `
      <div class="solution-card">
        <div class="panel-header" style="margin-bottom:0">
          <strong>${esc(sol.name)}</strong>
          <span class="badge ${sol.origin === "seed" ? "badge-info" : "badge-success"}">${esc(sol.origin)} v${sol.current_version}</span>
        </div>
        <p class="muted-note" style="margin:0">${esc(sol.description)}</p>
        <div class="tag-list">${(sol.domain_tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("")}</div>
        <div class="list-row-meta">
          <span>ノード数: ${sol.graph.nodes.length}</span>
          <span>実行: ${sol.total_runs}回</span>
          <span>成功率: ${(sol.success_rate * 100).toFixed(0)}%</span>
          ${sol.pending_approvals > 0 ? `<span class="badge badge-warning">承認待ち ${sol.pending_approvals}件</span>` : ""}
        </div>
        <div class="muted-note">エージェント: ${esc((sol.required_agents || []).join(", "))}</div>
        <div class="form-actions" style="justify-content:flex-start">
          <button class="btn btn-primary btn-sm" data-open-graph="${esc(sol.id)}">グラフビューで編集・確認</button>
        </div>
      </div>`
    )
    .join("");
  grid.querySelectorAll("[data-open-graph]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.selectedSolutionId = btn.dataset.openGraph;
      state.selectedNodeId = null;
      await switchView("graph");
    });
  });
}

// ---------------------------------------------------------------------------
// 5. Interactive DAG Graph View & Mutation Studio
// ---------------------------------------------------------------------------

async function renderGraphView() {
  const solSel = document.getElementById("graph-solution-select");
  solSel.innerHTML = state.solutions
    .map(
      (s) =>
        `<option value="${esc(s.id)}" ${s.id === state.selectedSolutionId ? "selected" : ""}>${esc(s.name)} (v${s.current_version})</option>`
    )
    .join("");

  if (!state.selectedSolutionId && state.solutions.length) {
    state.selectedSolutionId = state.solutions[0].id;
  }
  if (!state.selectedSolutionId) return;

  state.selectedSolutionDetail = await api(`/api/solutions/${state.selectedSolutionId}`);
  const sol = state.selectedSolutionDetail;

  // Populate execution overlay selector for executions matching this solution
  const matchingExecs = state.executions.filter((e) => e.solution_id === sol.id);
  const overlaySel = document.getElementById("graph-execution-overlay");
  overlaySel.innerHTML =
    `<option value="">オーバーレイなし（設計グラフ）</option>` +
    matchingExecs
      .map(
        (e) =>
          `<option value="${esc(e.id)}" ${e.id === state.selectedExecutionId ? "selected" : ""}>${esc(e.id)} [${esc(e.status)}] ${esc(e.problem_title || "")}</option>`
      )
      .join("");

  let execOverlay = null;
  if (overlaySel.value) {
    execOverlay = await api(`/api/executions/${overlaySel.value}`);
  }

  document.getElementById("graph-version-badge").textContent = `v${sol.current_version}`;
  document.getElementById("graph-node-count-badge").textContent = `${sol.graph.nodes.length} nodes`;

  renderDagCanvas(sol.graph, execOverlay);
  renderMutationFormControls(sol.graph);
  renderSolutionVersions(sol);
}

function computeLayers(graph) {
  const nodes = graph.nodes || [];
  const depth = {};
  const nodeMap = Object.fromEntries(nodes.map((n) => [n.id, n]));
  function getDepth(id, seen = new Set()) {
    if (depth[id] !== undefined) return depth[id];
    if (seen.has(id)) return 0;
    seen.add(id);
    const deps = nodeMap[id]?.dependencies || [];
    if (!deps.length) {
      depth[id] = 0;
      return 0;
    }
    depth[id] = 1 + Math.max(...deps.map((d) => getDepth(d, seen)));
    return depth[id];
  }
  nodes.forEach((n) => getDepth(n.id));
  const layers = {};
  nodes.forEach((n) => {
    const d = depth[n.id] || 0;
    if (!layers[d]) layers[d] = [];
    layers[d].push(n);
  });
  return layers;
}

function renderDagCanvas(graph, execOverlay) {
  const svg = document.getElementById("graph-edges-svg");
  const layerDiv = document.getElementById("graph-nodes-layer");
  layerDiv.innerHTML = "";

  const layers = computeLayers(graph);
  const layerKeys = Object.keys(layers).map(Number).sort((a, b) => a - b);
  const colW = 294;
  const rowH = 132;
  const nodeW = 242;
  const nodeH = 92;
  const padX = 24;
  const padY = 46;

  // Map latest task run status per node_id if execution overlay is active
  const runByNode = {};
  if (execOverlay && execOverlay.task_runs) {
    execOverlay.task_runs.forEach((tr) => {
      runByNode[tr.node_id] = tr;
    });
  }

  const positions = {};
  let maxRows = 1;
  layerKeys.forEach((colIdx) => {
    const colNodes = layers[colIdx];
    maxRows = Math.max(maxRows, colNodes.length);
    const x = padX + colIdx * colW;
    const lbl = document.createElement("div");
    lbl.className = "wave-column-label";
    lbl.style.left = `${x}px`;
    lbl.textContent = `Wave ${colIdx} (${colNodes.length}並列)`;
    layerDiv.appendChild(lbl);

    colNodes.forEach((node, rowIdx) => {
      const y = padY + rowIdx * rowH;
      positions[node.id] = { x, y };
      const tr = runByNode[node.id];
      const statusCls = tr ? `status-${tr.status}` : "";
      const card = document.createElement("div");
      card.className = `dag-node ${statusCls} ${state.selectedNodeId === node.id ? "selected" : ""}`;
      card.style.left = `${x}px`;
      card.style.top = `${y}px`;
      card.dataset.nodeId = node.id;
      card.innerHTML = `
        <div class="dag-node-header">
          <span class="dag-node-role">${esc(node.agent_role)}</span>
          ${tr ? statusBadge(tr.status) : `<span class="badge badge-neutral">${esc(node.harness_id)}</span>`}
        </div>
        <div class="dag-node-title">${esc(node.name)}</div>
        <div class="dag-node-meta" title="${esc(node.model_id)}">${esc(node.model_id)}</div>
      `;
      card.addEventListener("click", () => {
        state.selectedNodeId = node.id;
        layerDiv.querySelectorAll(".dag-node").forEach((n) => n.classList.toggle("selected", n.dataset.nodeId === node.id));
        renderNodeInspector(node, tr);
      });
      layerDiv.appendChild(card);
    });
  });

  const canvasW = Math.max(700, padX * 2 + layerKeys.length * colW);
  const canvasH = Math.max(410, padY + maxRows * rowH + 30);
  layerDiv.style.width = `${canvasW}px`;
  layerDiv.style.height = `${canvasH}px`;
  svg.setAttribute("width", String(canvasW));
  svg.setAttribute("height", String(canvasH));

  let paths = `
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8"></path>
      </marker>
    </defs>`;
  (graph.edges || []).forEach((edge) => {
    const p1 = positions[edge.source];
    const p2 = positions[edge.target];
    if (!p1 || !p2) return;
    const x1 = p1.x + nodeW;
    const y1 = p1.y + nodeH / 2;
    const x2 = p2.x;
    const y2 = p2.y + nodeH / 2;
    const midX = (x1 + x2) / 2;
    paths += `<path d="M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}" fill="none" stroke="#94a3b8" stroke-width="1.8" marker-end="url(#arrow)" />`;
  });
  svg.innerHTML = paths;

  // Auto-inspect selected or first node
  const initialNode = (graph.nodes || []).find((n) => n.id === state.selectedNodeId) || graph.nodes[0];
  if (initialNode) {
    state.selectedNodeId = initialNode.id;
    renderNodeInspector(initialNode, runByNode[initialNode.id]);
  }
}

function renderNodeInspector(node, taskRun) {
  const body = document.getElementById("node-inspector-body");
  body.innerHTML = `
    <div class="kv-list">
      <div class="kv-item"><div class="kv-key">ノード ID / タスク名</div><div class="kv-val"><strong>${esc(node.name)}</strong> <span class="mono">(${esc(node.id)})</span></div></div>
      <div class="kv-item"><div class="kv-key">担当エージェント</div><div class="kv-val">${esc(node.agent_role)}</div></div>
      <div class="kv-item"><div class="kv-key">使用モデル</div><div class="kv-val mono">${esc(node.model_id)}</div></div>
      <div class="kv-item"><div class="kv-key">実行ハーネス</div><div class="kv-val mono">${esc(node.harness_id)}</div></div>
      <div class="kv-item"><div class="kv-key">タスク内容</div><div class="kv-val">${esc(node.description)}</div></div>
      <div class="kv-item"><div class="kv-key">依存ノード</div><div class="kv-val mono">${node.dependencies.length ? esc(node.dependencies.join(", ")) : "なし（先頭Wave）"}</div></div>
      <div class="kv-item"><div class="kv-key">必要権限</div><div class="kv-val">${(node.required_capabilities || []).map((c) => `<span class="tag">${esc(c)}</span>`).join(" ")}</div></div>
      <div class="kv-item"><div class="kv-key">完了条件</div><div class="kv-val">${esc(node.completion_condition || "-")}</div></div>
      ${
        taskRun
          ? `
        <div class="kv-item"><div class="kv-key">実行状態 / 時間 / 費用</div><div class="kv-val">${statusBadge(taskRun.status)} ${taskRun.duration_ms}ms / $${Number(taskRun.cost_usd).toFixed(5)}</div></div>
        ${taskRun.error_message ? `<div class="kv-item"><div class="kv-key">エラー内容</div><div class="kv-val" style="color:var(--danger)">${esc(taskRun.error_message)}</div></div>` : ""}
        ${taskRun.output?.summary ? `<div class="kv-item"><div class="kv-key">出力サマリー</div><div class="kv-val">${esc(taskRun.output.summary)}</div></div>` : ""}
        `
          : `<div class="kv-item"><div class="kv-key">実行状態</div><div class="kv-val muted-note">実行オーバーレイ未選択</div></div>`
      }
    </div>
  `;
}

function renderMutationFormControls(graph) {
  const targetSel = document.getElementById("mut-target-node");
  targetSel.innerHTML = graph.nodes
    .map((n) => `<option value="${esc(n.id)}">${esc(n.name)} (${esc(n.id)})</option>`)
    .join("");
  updateMutationDynamicFields();
}

function updateMutationDynamicFields() {
  const mutType = document.getElementById("mut-type").value;
  const wrap = document.getElementById("mut-dynamic-fields");
  if (mutType === "add_node") {
    wrap.innerHTML = `
      <div class="field-row">
        <div class="field"><label for="mut-new-id">新規ノード ID</label><input id="mut-new-id" class="text-input" value="n_review_${Date.now().toString().slice(-4)}" required /></div>
        <div class="field"><label for="mut-new-name">タスク名</label><input id="mut-new-name" class="text-input" value="追加レビュー・品質監査タスク" required /></div>
      </div>
      <div class="field-row">
        <div class="field"><label for="mut-new-role">担当エージェント</label><input id="mut-new-role" class="text-input" value="AuditSpecialistAgent" required /></div>
        <div class="field"><label for="mut-new-cap">必要権限</label>
          <select id="mut-new-cap" class="select-input">
            <option value="local_compute">local_compute（通常変更・即時適用）</option>
            <option value="external_http">external_http（重大変更・人間承認必須）</option>
            <option value="send_email">send_email（重大変更・人間承認必須）</option>
          </select>
        </div>
      </div>`;
  } else if (mutType === "swap_model") {
    wrap.innerHTML = `
      <div class="field"><label for="mut-new-model">変更先モデル</label>
        <select id="mut-new-model" class="select-input">
          ${state.models.map((m) => `<option value="${esc(m.model_id)}">${esc(m.display_name)} (${m.available ? "利用可能" : "未設定"})</option>`).join("")}
        </select>
      </div>`;
  } else if (mutType === "swap_harness") {
    wrap.innerHTML = `
      <div class="field"><label for="mut-new-harness">変更先ハーネス</label>
        <select id="mut-new-harness" class="select-input">
          ${state.harnesses.map((h) => `<option value="${esc(h.harness_id)}">${esc(h.display_name)}</option>`).join("")}
        </select>
      </div>`;
  } else if (mutType === "split_node") {
    wrap.innerHTML = `<div class="muted-note">対象ノードを2つの並列サブタスクに分割し、下流依存関係を自動再配線します。</div>`;
  } else {
    wrap.innerHTML = `<div class="muted-note">対象ノードを削除し、上流・下流の依存関係を自動接続します。</div>`;
  }
}

function renderSolutionVersions(sol) {
  const list = document.getElementById("graph-versions-list");
  const versions = sol.versions || [];
  list.innerHTML = versions
    .map(
      (v) => `
      <div class="list-row">
        <div class="list-row-main">
          <div class="list-row-title">
            Version v${v.version_number}
            ${v.version_number === sol.current_version ? `<span class="badge badge-info">現行</span>` : ""}
            ${statusBadge(v.approval_status)}
            <span class="badge ${v.change_severity === "major" ? "badge-warning" : "badge-neutral"}">${esc(v.change_severity)}</span>
          </div>
          <div style="margin-top:4px;font-size:12.5px"><strong>理由:</strong> ${esc(v.change_reason)}</div>
          <div class="muted-note"><strong>期待効果:</strong> ${esc(v.expected_effect)}</div>
          <div class="list-row-meta">変更者: ${esc(v.changed_by)} / ノード数: ${v.graph.nodes.length} / ${fmtDate(v.created_at)}</div>
        </div>
        <div class="toolbar-group">
          ${
            v.approval_status === "pending_approval"
              ? `<button class="btn btn-primary btn-sm" data-approve-ver="${v.version_number}">承認して適用</button>
                 <button class="btn btn-danger btn-sm" data-reject-ver="${v.version_number}">却下</button>`
              : v.version_number !== sol.current_version && v.approval_status === "applied"
              ? `<button class="btn btn-secondary btn-sm" data-rollback-ver="${v.version_number}">v${v.version_number}へ戻す</button>`
              : ""
          }
        </div>
      </div>`
    )
    .join("");

  list.querySelectorAll("[data-approve-ver]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/solutions/${sol.id}/versions/${btn.dataset.approveVer}/review`, {
        method: "POST",
        body: JSON.stringify({ approve: true, reviewer_note: "UIより人間が承認" }),
      });
      toast(`v${btn.dataset.approveVer} を承認・適用しました`, "success");
      await loadAll();
    });
  });
  list.querySelectorAll("[data-reject-ver]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/solutions/${sol.id}/versions/${btn.dataset.rejectVer}/review`, {
        method: "POST",
        body: JSON.stringify({ approve: false, reviewer_note: "UIより人間が却下" }),
      });
      toast(`v${btn.dataset.rejectVer} を却下しました`);
      await loadAll();
    });
  });
  list.querySelectorAll("[data-rollback-ver]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/solutions/${sol.id}/rollback`, {
        method: "POST",
        body: JSON.stringify({ target_version: Number(btn.dataset.rollbackVer), reason: "UIからのロールバック実行" }),
      });
      toast(`v${btn.dataset.rollbackVer} のグラフ状態へロールバックしました`, "success");
      await loadAll();
    });
  });
}

// ---------------------------------------------------------------------------
// 6. Execution & Independent Verification View
// ---------------------------------------------------------------------------

async function renderExecutionView() {
  const sel = document.getElementById("exec-select");
  sel.innerHTML = state.executions.length
    ? state.executions
        .map(
          (e) =>
            `<option value="${esc(e.id)}" ${e.id === state.selectedExecutionId ? "selected" : ""}>${esc(e.id)} — ${esc(e.problem_title || e.problem_id)} [${esc(e.status)}]</option>`
        )
        .join("")
    : `<option value="">実行履歴なし</option>`;

  const body = document.getElementById("execution-detail-body");
  if (!state.selectedExecutionId) {
    body.innerHTML = `<p class="muted-note">まだ実行がありません。「問題入力・分析」から自律解決を実行してください。</p>`;
    return;
  }

  const ex = await api(`/api/executions/${state.selectedExecutionId}`);
  state.selectedExecutionDetail = ex;

  const verifsHtml = (ex.verification_reports || [])
    .map(
      (v) => `
      <div class="spec-block" style="margin-bottom:10px">
        <div class="panel-header" style="margin-bottom:8px">
          <strong>試行 ${v.attempt_number} — 独立検証レポート (${esc(v.verifier_agent)} / ${esc(v.verifier_model_id)})</strong>
          <span>${v.passed ? `<span class="badge badge-success">合格 (${(v.score * 100).toFixed(0)}%)</span>` : `<span class="badge badge-danger">不合格 (${esc(v.failure_category)})</span>`}</span>
        </div>
        <table class="data-table">
          <thead><tr><th>基準 ID</th><th>不変の成功判定基準</th><th>判定</th><th>証跡</th></tr></thead>
          <tbody>
            ${v.criteria_results
              .map(
                (c) => `<tr>
                  <td class="mono">${esc(c.criterion_id)}</td>
                  <td>${esc(c.description)}</td>
                  <td>${c.passed ? `<span class="badge badge-success">PASS</span>` : `<span class="badge badge-danger">FAIL</span>`}</td>
                  <td>${esc(c.evidence)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
        ${
          v.retry_plan?.summary
            ? `<div class="muted-note" style="margin-top:8px"><strong>改善・対処方針:</strong> ${esc(v.retry_plan.summary)}</div>`
            : ""
        }
      </div>`
    )
    .join("");

  const improveHtml = (ex.improvement_history || []).length
    ? ex.improvement_history
        .map(
          (imp) => `
        <div class="list-row">
          <div class="list-row-main">
            <div class="list-row-title">試行 ${imp.from_attempt} → 試行 ${imp.to_attempt} 自動グラフ修正 (v${imp.new_solution_version})</div>
            <div>原因分類: <strong>${esc(imp.failure_category)}</strong> / 追加ノード: <span class="mono">${esc(imp.added_node_id)}</span></div>
            <div class="muted-note">理由: ${esc(imp.reason)}</div>
            <div class="muted-note">期待効果: ${esc(imp.expected_effect)}</div>
          </div>
        </div>`
        )
        .join("")
    : `<p class="muted-note">自動改善ループによる修正は発生していません（初回合格または権限/モデル停止）。</p>`;

  body.innerHTML = `
    <div class="kpi-strip" style="margin-bottom:16px">
      <div class="kpi-card"><div class="kpi-label">ステータス</div><div style="margin-top:8px">${statusBadge(ex.status)}</div><div class="kpi-foot">${esc(ex.final_output?.selection_mode || "")}</div></div>
      <div class="kpi-card"><div class="kpi-label">解決策 / Ver</div><div class="kpi-value" style="font-size:16px">v${ex.solution_version}</div><div class="kpi-foot">${esc(ex.solution_name)}</div></div>
      <div class="kpi-card"><div class="kpi-label">試行回数</div><div class="kpi-value">${ex.attempt_count} / ${ex.max_retries + 1}</div><div class="kpi-foot">最大再試行 ${ex.max_retries}</div></div>
      <div class="kpi-card"><div class="kpi-label">所要時間</div><div class="kpi-value">${ex.total_duration_ms}ms</div><div class="kpi-foot">${fmtDate(ex.started_at)}</div></div>
      <div class="kpi-card"><div class="kpi-label">実行費用</div><div class="kpi-value">$${Number(ex.total_cost_usd).toFixed(5)}</div><div class="kpi-foot">上限 $${Number(ex.budget_limit_usd).toFixed(2)}</div></div>
    </div>

    ${ex.error_summary ? `<div class="spec-block" style="border-color:#fca5a5;background:#fef2f2;margin-bottom:16px"><strong>エラー / 停止理由:</strong> ${esc(ex.error_summary)}</div>` : ""}

    <h3 class="sub-title">タスク実行明細（並列 Wave・担当エージェント・モデル・エラー）</h3>
    <div class="table-wrap" style="margin-bottom:18px">
      <table class="data-table">
        <thead><tr><th>試行</th><th>Wave</th><th>タスク</th><th>エージェント</th><th>モデル (種別)</th><th>ハーネス</th><th>状態</th><th>時間</th><th>出力 / エラー</th></tr></thead>
        <tbody>
          ${(ex.task_runs || [])
            .map(
              (t) => `<tr>
                <td>#${t.attempt_number}</td>
                <td>Wave ${t.wave_index}</td>
                <td><strong>${esc(t.task_name)}</strong><div class="mono">${esc(t.node_id)}</div></td>
                <td>${esc(t.agent_role)}</td>
                <td class="mono">${esc(t.model_id)}<div><span class="badge badge-neutral">${esc(t.provider_kind)}</span></div></td>
                <td class="mono">${esc(t.harness_id)}</td>
                <td>${statusBadge(t.status)}</td>
                <td class="mono">${t.duration_ms}ms</td>
                <td>${t.error_message ? `<span style="color:var(--danger)">${esc(t.error_message)}</span>` : esc(t.output?.summary || "-")}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>

    <h3 class="sub-title">独立検証レポート</h3>
    ${verifsHtml || `<p class="muted-note">検証レポートなし</p>`}

    <h3 class="sub-title" style="margin-top:18px">自動改善・修正履歴</h3>
    <div class="list-stack" style="margin-bottom:18px">${improveHtml}</div>

    <div class="two-col-grid">
      <div>
        <h3 class="sub-title">最終統合成果物 ${ex.final_output?.artifact_path ? `<span class="mono">(${esc(ex.final_output.artifact_path)})</span>` : ""}</h3>
        <div class="markdown-preview">${esc(ex.final_output?.integrated_markdown || ex.final_output?.text || "成果物なし")}</div>
      </div>
      <div>
        <h3 class="sub-title">オーケストレーター実行ログ</h3>
        <div class="code-box">${(ex.logs || [])
          .map((l) => `[${fmtDate(l.timestamp)}] [${l.level.toUpperCase()}] [${l.stage}] ${l.message}`)
          .join("\n")}</div>
      </div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// 7. History & Analytics View
// ---------------------------------------------------------------------------

function renderHistoryView() {
  const an = state.analytics;
  if (!an) return;

  document.querySelector("#analytics-model-table tbody").innerHTML = (an.by_model || []).length
    ? an.by_model
        .map(
          (m) => `<tr>
            <td class="mono">${esc(m.model_id)}</td>
            <td><span class="badge badge-neutral">${esc(m.provider_kind)}</span></td>
            <td>${m.runs}</td>
            <td>${(m.success_rate * 100).toFixed(1)}%</td>
            <td class="mono">${m.avg_duration_ms}ms</td>
            <td class="mono">$${Number(m.total_cost_usd).toFixed(5)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="muted-note">データ蓄積待ち</td></tr>`;

  document.querySelector("#analytics-harness-table tbody").innerHTML = (an.by_harness || []).length
    ? an.by_harness
        .map(
          (h) => `<tr>
            <td class="mono">${esc(h.harness_id)}</td>
            <td>${h.runs}</td>
            <td>${(h.success_rate * 100).toFixed(1)}%</td>
            <td class="mono">${h.avg_duration_ms}ms</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="muted-note">データ蓄積待ち</td></tr>`;

  const failEl = document.getElementById("analytics-failure-list");
  failEl.innerHTML = (an.failure_categories || []).length
    ? an.failure_categories.map((f) => `<span class="badge badge-warning">${esc(f.failure_category)}: ${f.count}件</span>`).join("")
    : `<span class="muted-note">失敗分類データなし</span>`;

  const histBody = document.querySelector("#history-executions-table tbody");
  histBody.innerHTML = state.executions.length
    ? state.executions
        .map(
          (e) => `<tr>
            <td class="mono">${esc(e.id)}</td>
            <td>${esc(e.problem_title || e.problem_id)}</td>
            <td>${esc(e.solution_name || e.solution_id)} (v${e.solution_version})</td>
            <td>${statusBadge(e.status)}</td>
            <td>${e.attempt_count}</td>
            <td class="mono">${e.total_duration_ms}ms</td>
            <td class="mono">$${Number(e.total_cost_usd).toFixed(5)}</td>
            <td>${(e.improvement_history || []).length}回</td>
            <td><button class="btn btn-secondary btn-sm" data-hist-open="${esc(e.id)}">開く</button></td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="9" class="muted-note">まだ実行履歴がありません</td></tr>`;

  histBody.querySelectorAll("[data-hist-open]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.selectedExecutionId = btn.dataset.histOpen;
      await switchView("execution");
    });
  });
}

// ---------------------------------------------------------------------------
// 8. Permissions & Provider Governance View
// ---------------------------------------------------------------------------

function renderPermissionsView() {
  const user = activeUser();
  if (!user) return;
  const tbody = document.querySelector("#permissions-table tbody");
  tbody.innerHTML = (user.permissions || [])
    .map(
      (p) => `
      <tr>
        <td class="mono"><strong>${esc(p.capability)}</strong></td>
        <td>${esc(p.description)}</td>
        <td><input type="checkbox" data-perm-allow="${esc(p.capability)}" ${p.allowed ? "checked" : ""} /></td>
        <td><input type="number" step="0.1" min="0" class="text-input" style="width:85px" data-perm-budget="${esc(p.capability)}" value="${p.max_budget_usd}" /></td>
        <td><button class="btn btn-secondary btn-sm" data-perm-save="${esc(p.capability)}">保存</button></td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll("[data-perm-save]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cap = btn.dataset.permSave;
      const allowed = tbody.querySelector(`[data-perm-allow="${cap}"]`).checked;
      const budget = Number(tbody.querySelector(`[data-perm-budget="${cap}"]`).value || 0);
      await api(`/api/users/${user.id}/permissions/${cap}`, {
        method: "PUT",
        body: JSON.stringify({ allowed, requires_approval: !allowed, max_budget_usd: budget }),
      });
      toast(`権限 '${cap}' を更新しました (${allowed ? "許可" : "禁止"})`, "success");
      await loadAll();
    });
  });

  const auditBody = document.querySelector("#audit-logs-table tbody");
  auditBody.innerHTML = state.auditLogs.length
    ? state.auditLogs
        .slice(0, 40)
        .map(
          (a) => `<tr>
            <td class="mono">${fmtDate(a.created_at)}</td>
            <td>${statusBadge(a.decision)}</td>
            <td class="mono">${esc(a.capability)}</td>
            <td>${esc(a.action_detail)} <span class="mono">(${esc(a.node_id || "-")})</span></td>
            <td>${esc(a.reason)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="muted-note">権限監査ログはまだありません</td></tr>`;
}

// ---------------------------------------------------------------------------
// Actions & Event Listeners
// ---------------------------------------------------------------------------

async function runExistingProblem(problemId) {
  try {
    toast("自律問題解決パイプラインを実行中…");
    const exec = await api(`/api/problems/${problemId}/execute`, {
      method: "POST",
      body: JSON.stringify({ auto_generate_if_no_match: true }),
    });
    state.selectedExecutionId = exec.id;
    state.selectedSolutionId = exec.solution_id;
    toast(`実行完了: ${exec.status}`, exec.status === "succeeded" ? "success" : "error");
    await loadAll();
    await switchView("execution");
  } catch (err) {
    toast(err.message, "error");
  }
}

function wireEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("global-user-select").addEventListener("change", async (e) => {
    state.activeUserId = e.target.value;
    state.lastAnalysis = null;
    await renderCurrentView();
    toast(`ユーザーを切り替えました`);
  });

  document.getElementById("btn-refresh-all").addEventListener("click", async () => {
    await loadAll();
    toast("最新状態に同期しました");
  });

  document.getElementById("dash-goto-problem").addEventListener("click", () => switchView("problem"));
  document.getElementById("dash-goto-history").addEventListener("click", () => switchView("history"));

  // Add User Context
  document.getElementById("form-add-context").addEventListener("submit", async (e) => {
    e.preventDefault();
    const user = activeUser();
    if (!user) return;
    const source = document.getElementById("ctx-source").value;
    await api(`/api/users/${user.id}/context`, {
      method: "POST",
      body: JSON.stringify({
        category: document.getElementById("ctx-category").value,
        key: document.getElementById("ctx-key").value.trim(),
        value: document.getElementById("ctx-value").value.trim(),
        source,
        confidence: Number(document.getElementById("ctx-confidence").value),
      }),
    });
    document.getElementById("ctx-key").value = "";
    document.getElementById("ctx-value").value = "";
    toast(
      source === "ai_suggested"
        ? "AI推測として承認待ちキューへ登録しました（承認まで事実扱いされません）"
        : "パーソナルコンテキストを登録しました",
      "success"
    );
    await loadAll();
  });

  // Create User
  document.getElementById("form-create-user").addEventListener("submit", async (e) => {
    e.preventDefault();
    const created = await api("/api/users", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("new-user-name").value.trim(),
        role: document.getElementById("new-user-role").value.trim(),
      }),
    });
    state.activeUserId = created.id;
    document.getElementById("new-user-name").value = "";
    document.getElementById("new-user-role").value = "";
    toast(`ユーザー「${created.name}」を作成しました`, "success");
    await loadAll();
  });

  // Problem presets
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("problem-raw-input").value = PRESETS[btn.dataset.preset] || "";
    });
  });

  // Analyze problem
  document.getElementById("form-analyze-problem").addEventListener("submit", async (e) => {
    e.preventDefault();
    const user = activeUser();
    if (!user) return;
    const clarifications = {};
    const dl = document.getElementById("clarify-deadline").value.trim();
    const cn = document.getElementById("clarify-constraint").value.trim();
    if (dl) clarifications["期限"] = dl;
    if (cn) clarifications["制約条件"] = cn;

    try {
      const res = await api("/api/problems/analyze", {
        method: "POST",
        body: JSON.stringify({
          user_id: user.id,
          raw_input: document.getElementById("problem-raw-input").value.trim(),
          model_id: document.getElementById("analyze-model-select").value,
          clarifications,
        }),
      });
      state.lastAnalysis = res;
      renderProblemView();
      toast("問題の構造化と解決策マッチングが完了しました", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  async function saveAnalyzedProblem() {
    const user = activeUser();
    const a = state.lastAnalysis.analysis;
    const created = await api("/api/problems", {
      method: "POST",
      body: JSON.stringify({
        user_id: user.id,
        title: a.title,
        raw_input: a.raw_input,
        definition: a.definition,
        objective: a.objective,
        priority: a.priority,
        deadline: a.deadline,
        constraints: a.constraints,
        success_criteria: a.success_criteria,
        required_work: a.required_work,
        missing_info: a.missing_info,
        clarifications: a.clarifications,
        budget_limit_usd: a.budget_limit_usd,
        max_retries: a.max_retries,
      }),
    });
    return created.problem;
  }

  document.getElementById("btn-save-problem-only").addEventListener("click", async () => {
    if (!state.lastAnalysis) return;
    await saveAnalyzedProblem();
    toast("問題を登録しました", "success");
    await loadAll();
  });

  document.getElementById("btn-save-and-execute").addEventListener("click", async () => {
    if (!state.lastAnalysis) return;
    try {
      const prob = await saveAnalyzedProblem();
      const forceNew = document.getElementById("opt-force-new").checked;
      const injectDefect = document.getElementById("opt-inject-defect").checked;
      toast("タスクグラフを並列実行・独立検証中…");
      const exec = await api(`/api/problems/${prob.id}/execute`, {
        method: "POST",
        body: JSON.stringify({
          auto_generate_if_no_match: true,
          force_generate_new: forceNew,
          inject_initial_defect: injectDefect,
        }),
      });
      state.selectedExecutionId = exec.id;
      state.selectedSolutionId = exec.solution_id;
      toast(
        exec.status === "succeeded"
          ? `検証合格！試行 ${exec.attempt_count}回で解決しました`
          : `実行終了 (${exec.status}): ${exec.error_summary}`,
        exec.status === "succeeded" ? "success" : "error"
      );
      await loadAll();
      await switchView("execution");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Graph View selectors & Mutation form
  document.getElementById("graph-solution-select").addEventListener("change", async (e) => {
    state.selectedSolutionId = e.target.value;
    state.selectedNodeId = null;
    await renderGraphView();
  });
  document.getElementById("graph-execution-overlay").addEventListener("change", async () => {
    await renderGraphView();
  });
  document.getElementById("mut-type").addEventListener("change", updateMutationDynamicFields);

  document.getElementById("form-mutate-graph").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedSolutionId) return;
    const mutType = document.getElementById("mut-type").value;
    const targetNode = document.getElementById("mut-target-node").value;
    let payload = {};
    if (mutType === "add_node") {
      payload = {
        id: document.getElementById("mut-new-id").value.trim(),
        name: document.getElementById("mut-new-name").value.trim(),
        agent_role: document.getElementById("mut-new-role").value.trim(),
        dependencies: targetNode ? [targetNode] : [],
        required_capabilities: [document.getElementById("mut-new-cap").value],
      };
    } else if (mutType === "swap_model") {
      payload = { node_id: targetNode, model_id: document.getElementById("mut-new-model").value };
    } else if (mutType === "swap_harness") {
      payload = { node_id: targetNode, harness_id: document.getElementById("mut-new-harness").value };
    } else {
      payload = { node_id: targetNode, parallel: true };
    }

    try {
      const res = await api(`/api/solutions/${state.selectedSolutionId}/mutate`, {
        method: "POST",
        body: JSON.stringify({
          mutation_type: mutType,
          reason: document.getElementById("mut-reason").value.trim(),
          expected_effect: document.getElementById("mut-effect").value.trim(),
          changed_by: "user",
          payload,
          force_major: document.getElementById("mut-force-major").checked,
        }),
      });
      toast(
        res.requires_human_approval
          ? `重大変更 v${res.version.version_number} を承認待ちキューに登録しました`
          : `グラフ変更 v${res.version.version_number} を適用・保存しました`,
        "success"
      );
      document.getElementById("mut-reason").value = "";
      document.getElementById("mut-effect").value = "";
      await loadAll();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Execution View selectors
  document.getElementById("exec-select").addEventListener("change", async (e) => {
    state.selectedExecutionId = e.target.value;
    await renderExecutionView();
  });
  document.getElementById("btn-open-exec-in-graph").addEventListener("click", async () => {
    if (!state.selectedExecutionDetail) return;
    state.selectedSolutionId = state.selectedExecutionDetail.solution_id;
    await switchView("graph");
  });

  // Provider runtime config
  document.getElementById("prov-select").addEventListener("change", (e) => {
    const isOllama = e.target.value === "ollama";
    document.getElementById("prov-key-field").classList.toggle("hidden", isOllama);
    document.getElementById("prov-url-field").classList.toggle("hidden", !isOllama);
  });
  document.getElementById("form-provider-config").addEventListener("submit", async (e) => {
    e.preventDefault();
    const provider = document.getElementById("prov-select").value;
    const isOllama = provider === "ollama";
    await api("/api/providers/configure", {
      method: "POST",
      body: JSON.stringify({
        provider,
        api_key: isOllama ? null : document.getElementById("prov-api-key").value,
        base_url: isOllama ? document.getElementById("prov-base-url").value : null,
      }),
    });
    document.getElementById("prov-api-key").value = "";
    toast(`プロバイダ '${provider}' のメモリ設定を更新しました`, "success");
    await loadAll();
  });
}

wireEvents();
loadAll().catch((err) => toast(`初期化エラー: ${err.message}`, "error"));
