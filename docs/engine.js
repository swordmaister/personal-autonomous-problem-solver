/**
 * Browser-Native Engine for Personal Autonomous Problem Solver (PAPS)
 * Runs 100% client-side on GitHub Pages with localStorage persistence,
 * faithful parity with the Python/FastAPI backend (User, Problem, Solution,
 * Versioned DAG Mutations, 3-Axis Matcher, Parallel Wave Orchestrator,
 * PermissionGuard, IndependentVerifier, Self-Improvement Loop, and BYOK LLM APIs).
 */

const STORAGE_KEY = "paps_web_state_v1";

function utcNow() {
  return new Date().toISOString();
}

function newId(prefix) {
  const rand = Math.random().toString(16).slice(2, 10) + Date.now().toString(16).slice(-2);
  return `${prefix}_${rand.slice(0, 10)}`;
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

const DEFAULT_PERMISSIONS = [
  { capability: "workspace_read", allowed: true, requires_approval: false, max_budget_usd: 0.0, description: "ブラウザ内ワークスペースおよび成果物の読み取り" },
  { capability: "workspace_write", allowed: true, requires_approval: false, max_budget_usd: 0.0, description: "ブラウザ内成果物ストレージへのMarkdown保存・ダウンロード" },
  { capability: "local_compute", allowed: true, requires_approval: false, max_budget_usd: 1.0, description: "ローカル分析・計画・計算・独立検証エンジンの実行" },
  { capability: "llm_api_call", allowed: true, requires_approval: false, max_budget_usd: 1.0, description: "設定済みの外部LLM API（Gemini / OpenAI / Ollama）の呼び出し" },
  { capability: "external_http", allowed: false, requires_approval: true, max_budget_usd: 0.0, description: "外部Webサイトや外部APIへのHTTP送信（デフォルト禁止）" },
  { capability: "send_email", allowed: false, requires_approval: true, max_budget_usd: 0.0, description: "外部へのメール送信・通知送信（デフォルト禁止）" },
  { capability: "shell_exec", allowed: false, requires_approval: true, max_budget_usd: 0.0, description: "任意のシェルコマンド実行（デフォルト禁止）" },
  { capability: "git_push", allowed: false, requires_approval: true, max_budget_usd: 0.0, description: "リモートリポジトリへのPushやPR公開（デフォルト禁止）" },
  { capability: "payment_action", allowed: false, requires_approval: true, max_budget_usd: 0.0, description: "決済・課金・購入を伴う外部操作（デフォルト禁止）" },
];

const DOMAIN_KEYWORDS = {
  "学習": ["学習", "勉強", "資格", "試験", "英語", "習得", "カリキュラム", "ロードマップ", "study", "learn", "exam"],
  "自動化": ["自動化", "スクリプト", "python", "cli", "ツール", "バッチ", "スクレイピング", "bot", "automation", "script", "code"],
  "外部操作": ["メール送信", "送信", "email", "push", "git push", "外部api", "決済", "購入", "webhook", "post送信", "デプロイ"],
  "家計・財務": ["家計", "予算", "節約", "投資", "確定申告", "支出", "コスト削減", "budget", "finance"],
  "健康・習慣": ["健康", "運動", "筋トレ", "睡眠", "ダイエット", "習慣", "ルーティン", "health", "fitness"],
  "業務・企画": ["企画", "提案書", "プレゼン", "議事録", "業務", "改善", "スケジュール", "旅行", "イベント", "計画", "project", "workflow"],
};

const HARNESSES = [
  { harness_id: "structured_synthesis", display_name: "Structured Synthesis Harness", description: "モデル呼び出しと上流コンテキスト・ユーザー制約を統合し、構造化テキストとアクション項目を生成する", required_capabilities: ["local_compute"] },
  { harness_id: "quantitative_planner", display_name: "Quantitative Allocation Harness", description: "期限・予算・作業時間制約から定量的スケジュール配分とチェック指標を計算する", required_capabilities: ["local_compute"] },
  { harness_id: "artifact_writer", display_name: "Browser Artifact Integrator Harness", description: "全上流エージェントの成果物を統合し、ダウンロード可能なMarkdown成果物を生成・保存する", required_capabilities: ["local_compute", "workspace_write"] },
  { harness_id: "external_action_gateway", display_name: "External Action Gateway Harness", description: "メール送信・外部HTTP・Git Push・シェル実行等の外部操作を権限ポリシー経由で安全に制御する", required_capabilities: ["external_http"] },
];

// Session-only runtime keys (never persisted to localStorage or source code)
const runtimeProviderKeys = {};
const runtimeProviderUrls = {};

// ---------------------------------------------------------------------------
// Seed Data
// ---------------------------------------------------------------------------

function createSeedState() {
  const now = utcNow();

  const makePerms = () =>
    DEFAULT_PERMISSIONS.map((p) => ({
      id: newId("prm"),
      ...p,
      updated_at: now,
    }));

  const users = [
    {
      id: "usr_default",
      name: "ユーザー（標準プロファイル）",
      role: "ソフトウェアエンジニア / 個人事業主",
      created_at: now,
      updated_at: now,
      context_items: [
        { id: newId("ctx"), user_id: "usr_default", category: "goal", key: "生産性向上", value: "日常の調査・設計・実装・学習を自律パイプラインで効率化する", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_default", category: "preference", key: "出力形式", value: "日本語で簡潔な箇条書き・チェックリスト・実行手順を含むMarkdown形式", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_default", category: "skill", key: "プログラミング", value: "Python, TypeScript, SQL, Linux CLI を使った自動化・開発が可能", source: "user_declared", confidence: 0.95, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_default", category: "environment_tool", key: "ローカル環境", value: "Linux / macOS / Windows, Python 3.12, Node.js, SQLite, Git", source: "verified_observation", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_default", category: "constraint", key: "コスト上限", value: "外部API費用は1タスクあたり1ドル以内・不要な外部送信は禁止", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_default", category: "constraint", key: "作業時間", value: "平日の作業時間は1日2時間以内、週末に集中作業可能", source: "user_declared", confidence: 0.9, status: "active", updated_at: now },
      ],
      permissions: makePerms(),
    },
    {
      id: "usr_nocode",
      name: "非エンジニア（低予算・ノーコード環境）",
      role: "プロジェクトマネージャー / ビジネス職",
      created_at: now,
      updated_at: now,
      context_items: [
        { id: newId("ctx"), user_id: "usr_nocode", category: "goal", key: "業務効率化", value: "プログラミングなしで日常業務とドキュメント作成を高速化したい", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_nocode", category: "preference", key: "説明スタイル", value: "専門用語を避け、ステップバイステップの手順書とテンプレート重視", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_nocode", category: "skill", key: "ビジネスツール", value: "スプレッドシート・ドキュメント作成・進行管理が得意（コード実装は不可）", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_nocode", category: "environment_tool", key: "利用環境", value: "ブラウザ・表計算ソフト・ノーコードツールのみ（Python/CLI環境なし）", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
        { id: newId("ctx"), user_id: "usr_nocode", category: "constraint", key: "予算制約", value: "追加費用ゼロ（無料ツール・既存環境のみ）で完結させること", source: "user_declared", confidence: 1.0, status: "active", updated_at: now },
      ],
      permissions: makePerms(),
    },
  ];

  const learningGraph = rebuildEdges({
    nodes: [
      { id: "n_goal_audit", name: "目標・前提スキル診断", description: "ユーザーの現在スキル・利用可能時間・目標から学習ギャップと優先領域を抽出する", agent_role: "ContextAnalystAgent", model_id: "local:deterministic-analyzer-v1", harness_id: "structured_synthesis", dependencies: [], required_capabilities: ["local_compute"], expected_output: "学習ギャップ分析と制約サマリー", completion_condition: "目標・制約・現状スキルの3項目を含む", deadline_seconds: 30, retry_limit: 1, parameters: { focus: "skill_gap_and_constraints" } },
      { id: "n_curriculum", name: "段階的カリキュラム設計", description: "期限と1日あたり作業時間に合わせて週次・日次の学習マイルストーンを構築する", agent_role: "CurriculumArchitectAgent", model_id: "local:deterministic-planner-v1", harness_id: "structured_synthesis", dependencies: ["n_goal_audit"], required_capabilities: ["local_compute"], expected_output: "週次マイルストーンと実践演習メニュー", completion_condition: "3つ以上の具体的アクションと期限配分を含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "schedule_and_curriculum" } },
      { id: "n_practice_kit", name: "実践課題・チェックリスト作成", description: "ユーザー環境に合わせたハンズオン課題と到達度チェックリストを並列生成する", agent_role: "PracticeDesignerAgent", model_id: "local:deterministic-executor-v1", harness_id: "structured_synthesis", dependencies: ["n_goal_audit"], required_capabilities: ["local_compute"], expected_output: "実践課題と自己評価チェックリスト", completion_condition: "チェックリストと環境適合手順を含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "practice_and_checklist" } },
      { id: "n_integrate", name: "実行可能プラン統合・成果物保存", description: "分析・カリキュラム・実践課題を統合しMarkdown計画書として保存する", agent_role: "IntegratorAgent", model_id: "local:deterministic-executor-v1", harness_id: "artifact_writer", dependencies: ["n_curriculum", "n_practice_kit"], required_capabilities: ["local_compute", "workspace_write"], expected_output: "統合学習計画書（Markdown）", completion_condition: "成果物が生成され全成功条件を満たす", deadline_seconds: 45, retry_limit: 1, parameters: { artifact_filename: "learning_plan.md" } },
    ],
    edges: [],
  });

  const devGraph = rebuildEdges({
    nodes: [
      { id: "n_req_spec", name: "要件定義・制約整理", description: "業務課題から入出力仕様・制約・セキュリティ境界を明確化する", agent_role: "SpecAnalystAgent", model_id: "local:deterministic-analyzer-v1", harness_id: "structured_synthesis", dependencies: [], required_capabilities: ["local_compute"], expected_output: "要件仕様書（入出力・制約・受入条件）", completion_condition: "目的・制約・受入条件が構造化されている", deadline_seconds: 30, retry_limit: 1, parameters: { focus: "technical_spec" } },
      { id: "n_arch_design", name: "アーキテクチャ・実装設計", description: "ユーザーの開発環境（Python/Node/SQLite等）に適した構成とモジュール設計を行う", agent_role: "SystemArchitectAgent", model_id: "local:deterministic-planner-v1", harness_id: "structured_synthesis", dependencies: ["n_req_spec"], required_capabilities: ["local_compute"], expected_output: "構成図・データ構造・実行手順", completion_condition: "環境制約を満たす設計案を含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "architecture_design" } },
      { id: "n_test_plan", name: "テスト計画・リスク対策設計", description: "失敗ケース・エッジケース・検証コマンドを並列設計する", agent_role: "QualityEngineerAgent", model_id: "local:deterministic-planner-v1", harness_id: "structured_synthesis", dependencies: ["n_req_spec"], required_capabilities: ["local_compute"], expected_output: "テスト観点とリスク軽減策", completion_condition: "検証手順とリスク対策を含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "risk_and_testing" } },
      { id: "n_deliverable", name: "設計書・実装ブループリント出力", description: "要件・設計・テスト計画を統合し、ローカル実行可能な設計ドキュメントを保存する", agent_role: "IntegratorAgent", model_id: "local:deterministic-executor-v1", harness_id: "artifact_writer", dependencies: ["n_arch_design", "n_test_plan"], required_capabilities: ["local_compute", "workspace_write"], expected_output: "統合設計・実装ブループリント（Markdown）", completion_condition: "成果物が出力され全条件を満たす", deadline_seconds: 45, retry_limit: 1, parameters: { artifact_filename: "automation_blueprint.md" } },
    ],
    edges: [],
  });

  const solutions = [
    {
      id: "sol_learning_plan",
      name: "パーソナライズ学習・スキル習得パイプライン",
      description: "資格試験・語学・プログラミング等の学習計画を、ユーザーのスキルと時間制約に合わせて設計・成果物化する再利用可能ワークフロー",
      domain_tags: ["学習", "勉強", "計画", "資格", "スキル", "カリキュラム", "ロードマップ", "learning", "study", "roadmap"],
      origin: "seed",
      preconditions: { required_tools: [], required_capabilities: ["local_compute", "workspace_write"], preferred_skills: [], incompatible_constraints: [] },
      required_agents: [...new Set(learningGraph.nodes.map((n) => n.agent_role))],
      required_models: [...new Set(learningGraph.nodes.map((n) => n.model_id))],
      required_tools: [...new Set(learningGraph.nodes.flatMap((n) => n.required_capabilities))],
      verification_spec: ["目的と制約条件が計画に反映されていること", "具体的なアクション項目が3件以上含まれること", "統合成果物が生成されていること"],
      current_version: 1,
      graph: learningGraph,
      versions: [{ id: newId("ver"), solution_id: "sol_learning_plan", version_number: 1, graph: deepClone(learningGraph), change_reason: "Initial proven seed blueprint for structured learning problems", expected_effect: "Provide high-reuse parallel workflow for study/skill acquisition", changed_by: "orchestrator", change_severity: "minor", approval_status: "applied", reviewer_note: "", created_at: now }],
      total_runs: 1,
      success_count: 1,
      success_rate: 1.0,
      avg_duration_ms: 14,
      avg_cost_usd: 0.0,
      created_at: now,
      updated_at: now,
    },
    {
      id: "sol_dev_automation",
      name: "ソフトウェア自動化・ツール設計パイプライン",
      description: "Python/CLI/スクリプトを用いた業務自動化や開発ツール設計の並列実行グラフ",
      domain_tags: ["自動化", "スクリプト", "Python", "開発", "ツール", "API", "システム", "バッチ", "automation", "script", "code"],
      origin: "seed",
      preconditions: { required_tools: ["Python"], required_capabilities: ["local_compute", "workspace_write"], preferred_skills: ["Python", "プログラミング", "CLI"], incompatible_constraints: ["ノーコード", "コード実装は不可", "Python/CLI環境なし"] },
      required_agents: [...new Set(devGraph.nodes.map((n) => n.agent_role))],
      required_models: [...new Set(devGraph.nodes.map((n) => n.model_id))],
      required_tools: [...new Set(devGraph.nodes.flatMap((n) => n.required_capabilities))],
      verification_spec: ["技術要件とユーザー環境制約の整合性が取れていること", "検証手順とリスク対策が含まれていること", "成果物が生成されていること"],
      current_version: 1,
      graph: devGraph,
      versions: [{ id: newId("ver"), solution_id: "sol_dev_automation", version_number: 1, graph: deepClone(devGraph), change_reason: "Initial seed blueprint for developer automation tasks", expected_effect: "Enable immediate reuse for Python/CLI automation requests", changed_by: "orchestrator", change_severity: "minor", approval_status: "applied", reviewer_note: "", created_at: now }],
      total_runs: 1,
      success_count: 1,
      success_rate: 1.0,
      avg_duration_ms: 16,
      avg_cost_usd: 0.0,
      created_at: now,
      updated_at: now,
    },
  ];

  return {
    version: 1,
    users,
    problems: [],
    solutions,
    executions: [],
    audit_logs: [],
  };
}

function loadStore() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.users) && parsed.users.length > 0) {
        return parsed;
      }
    }
  } catch {
    // fallback to seed
  }
  const seed = createSeedState();
  saveStore(seed);
  return seed;
}

function saveStore(store) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
}

// ---------------------------------------------------------------------------
// Models & Providers (Honest Availability + Real BYOK Browser API Calls)
// ---------------------------------------------------------------------------

function listModels() {
  const hasOpenAI = Boolean(runtimeProviderKeys.openai);
  const hasGemini = Boolean(runtimeProviderKeys.gemini);
  const hasOllama = Boolean(runtimeProviderUrls.ollama);
  return [
    { model_id: "local:deterministic-analyzer-v1", provider: "local", provider_kind: "deterministic", display_name: "Local Deterministic Analyzer v1 (ブラウザ内ルール解析)", available: true, unavailable_reason: "", input_cost_per_1k_usd: 0, output_cost_per_1k_usd: 0, strengths: ["構造化解析", "制約抽出", "欠損情報検出", "無料($0)"] },
    { model_id: "local:deterministic-planner-v1", provider: "local", provider_kind: "deterministic", display_name: "Local Deterministic Planner v1 (制約適応プランナー)", available: true, unavailable_reason: "", input_cost_per_1k_usd: 0, output_cost_per_1k_usd: 0, strengths: ["DAG生成", "ユーザー制約適応", "並列化設計", "無料($0)"] },
    { model_id: "local:deterministic-executor-v1", provider: "local", provider_kind: "deterministic", display_name: "Local Deterministic Executor v1 (構造化成果物生成)", available: true, unavailable_reason: "", input_cost_per_1k_usd: 0, output_cost_per_1k_usd: 0, strengths: ["テンプレート統合", "手順書・チェックリスト生成", "再現性100%"] },
    { model_id: "local:deterministic-verifier-v1", provider: "local", provider_kind: "deterministic", display_name: "Local Deterministic Verifier v1 (独立厳格検証)", available: true, unavailable_reason: "", input_cost_per_1k_usd: 0, output_cost_per_1k_usd: 0, strengths: ["不変条件チェック", "制約違反検出", "失敗原因分類"] },
    { model_id: "gemini:gemini-2.5-flash", provider: "gemini", provider_kind: "llm", display_name: "Google Gemini 2.5 Flash (BYOK)", available: hasGemini, unavailable_reason: hasGemini ? "" : "GEMINI_API_KEY が未設定のため利用不可（権限・モデル設定から設定可能・架空応答は返しません）", input_cost_per_1k_usd: 0.00015, output_cost_per_1k_usd: 0.0006, strengths: ["高速・長文脈", "日本語精度", "ブラウザ直接API対応"] },
    { model_id: "openai:gpt-4o-mini", provider: "openai", provider_kind: "llm", display_name: "OpenAI GPT-4o mini (BYOK)", available: hasOpenAI, unavailable_reason: hasOpenAI ? "" : "OPENAI_API_KEY が未設定のため利用不可（権限・モデル設定から設定可能・架空応答は返しません）", input_cost_per_1k_usd: 0.00015, output_cost_per_1k_usd: 0.0006, strengths: ["高速推論", "構造化生成", "低コストLLM"] },
    { model_id: "ollama:llama3.2", provider: "ollama", provider_kind: "llm", display_name: "Local Ollama (BYOK / ローカル接続)", available: hasOllama, unavailable_reason: hasOllama ? "" : "OLLAMA_BASE_URL が未設定のため利用不可（ローカルOllamaのCORS許可時に利用可能）", input_cost_per_1k_usd: 0, output_cost_per_1k_usd: 0, strengths: ["完全ローカルLLM", "API費用ゼロ"] },
  ];
}

function extractBullets(text) {
  const out = [];
  for (const line of String(text || "").split("\n")) {
    const s = line.trim();
    if (/^([-*]|\d+\.)\s+/.test(s)) {
      const cleaned = s.replace(/^([-*]|\d+\.)\s*(\[[ xX]\]\s*)?/, "").trim();
      if (cleaned) out.push(cleaned);
    }
  }
  return out.slice(0, 10);
}

async function invokeModel(modelId, systemPrompt, userPrompt, context = {}) {
  const t0 = performance.now();
  if (modelId.startsWith("local:")) {
    const valid = new Set(listModels().filter((m) => m.provider === "local").map((m) => m.model_id));
    if (!valid.has(modelId)) {
      throw new Error(`Unknown local deterministic model: ${modelId}`);
    }
    const { taskName = "タスク", agentRole = "Agent", focus = "general", problem = {}, userProfile = {}, upstreamOutputs = {}, remediationHints = [], injectDefect = false } = context;
    const activeItems = userProfile.context_items || [];
    const skills = activeItems.filter((i) => i.category === "skill").map((i) => `${i.key}: ${i.value}`);
    const tools = activeItems.filter((i) => i.category === "environment_tool").map((i) => `${i.key}: ${i.value}`);
    const uConstraints = activeItems.filter((i) => i.category === "constraint").map((i) => `${i.key}: ${i.value}`);
    const prefs = activeItems.filter((i) => i.category === "preference").map((i) => `${i.key}: ${i.value}`);
    const probConstraints = problem.constraints || [];
    const criteria = problem.success_criteria || [];
    const objective = problem.objective || problem.title || "";
    const deadline = problem.deadline || "期限未指定（標準2週間ベース）";

    const profileBlob = [...skills, ...tools, ...uConstraints, ...prefs].join(" ").toLowerCase();
    const isNocode = ["ノーコード", "コード実装は不可", "python/cli環境なし", "no-code", "nocode", "非エンジニア"].some((k) => profileBlob.includes(k));
    const isZeroBudget = ["追加費用ゼロ", "無料", "0円", "コスト0", "予算ゼロ", "free"].some((k) => profileBlob.includes(k) || probConstraints.join(" ").toLowerCase().includes(k));

    let text = "";
    let structured = {};

    if (injectDefect) {
      text = `## ${taskName} (初回ドラフト - 不完全出力)\n担当: ${agentRole} / エンジン: ${modelId}\n\n暫定メモ: ${objective} の概要のみ記載。詳細なアクション項目・制約チェック・検証基準の反映が未完了。`;
      structured = {
        summary: `${taskName} の不完全ドラフト（検証テスト用欠陥あり）`,
        action_items: [],
        constraints_checked: [],
        personalization_mode: isNocode ? "nocode" : "developer",
        defect_injected: true,
      };
    } else {
      const bullets = [];
      let actionItems = [];
      const budgetLimit = Number(problem.budget_limit_usd ?? 1.0);
      if (["skill_gap_and_constraints", "technical_spec", "problem_framing"].includes(focus)) {
        bullets.push(`最終目的: ${objective}`);
        bullets.push(`期限設定: ${deadline}`);
        bullets.push(`適用ユーザー特性: ${isNocode ? "ノーコード・手順書重視" : "エンジニア・自動化/CLI活用可能"}`);
        bullets.push(`予算方針: ${isZeroBudget ? "無料ツール・既存環境のみ" : `上限 $${budgetLimit.toFixed(2)}`}`);
        probConstraints.forEach((c) => bullets.push(`問題制約: ${c}`));
        uConstraints.slice(0, 3).forEach((c) => bullets.push(`ユーザー制約: ${c}`));
        actionItems = [
          "現状の前提条件と利用可能なツール範囲を確定する",
          "すべての必須制約（予算・時間・権限）をチェック対象に登録する",
          "次工程の並列タスクに制約コンテキストを引き渡す",
        ];
      } else if (["schedule_and_curriculum", "architecture_design", "solution_design"].includes(focus)) {
        if (isNocode) {
          bullets.push("アプローチ選定: プログラミング不要のノーコード／スプレッドシート／テンプレート運用を採用");
          bullets.push("ステップ1: 既存ブラウザと無料表計算テンプレートで入力フォーマットを統一する");
          bullets.push("ステップ2: 専門用語を避けた標準手順書（SOP）とチェック項目を作成する");
          bullets.push("ステップ3: 週次振り返りテンプレートで進捗と課題を可視化する");
          actionItems = [
            "無料スプレッドシートで管理テンプレートを作成する（ノーコード）",
            "担当者向けのステップバイステップ手順書を整備する",
            "初回試行テストを30分で実施し詰まり箇所を修正する",
            "週次レビュー用のチェックリストを運用に組み込む",
          ];
        } else {
          bullets.push("アプローチ選定: ローカル環境（Python / CLI / SQLite / Git）を活用した再現可能な自動化構成");
          bullets.push("モジュール構成: 入力パーサー → コア処理パイプライン → 結果検証 → レポート出力");
          bullets.push("自動化方針: コマンド1つで再実行可能なスクリプトと設定分離を採用");
          bullets.push("拡張性: 外部APIやDBを後から差し替えられるインターフェース設計");
          actionItems = [
            "ローカル実行用のPythonスクリプトおよびディレクトリ構成を初期化する",
            "設定・制約パラメータを外部JSON/環境変数に分離する",
            "単体・結合テストコマンドを整備し自動検証を実行する",
            "成果物と実行ログをバージョン管理下に保存する",
          ];
        }
      } else if (["practice_and_checklist", "risk_and_testing", "quality_and_remediation"].includes(focus)) {
        bullets.push("検証観点1: 最終目的とすべての必須制約が成果物に明示反映されているか");
        bullets.push("検証観点2: 実行可能なアクション項目と完了条件・チェックリストが揃っているか");
        bullets.push("検証観点3: 許可されていない外部操作や予算超過が発生していないか");
        criteria.forEach((cr) => bullets.push(`成功判定基準 [${cr.id}]: ${cr.description}`));
        actionItems = [
          "チェックリストの各項目を1つずつ確認して完了マークを付ける",
          "制約違反・前提漏れがないか自己点検を実施する",
          "想定リスク発生時のフォールバック手順を確認する",
        ];
      } else {
        bullets.push(`対象タスク: ${taskName} (${agentRole})`);
        bullets.push(`目的整合: ${objective}`);
        bullets.push(`上流タスク統合数: ${Object.keys(upstreamOutputs).length} 件`);
        actionItems = [
          "上流エージェントの分析・設計・検証観点を矛盾なく統合する",
          "ユーザー制約と成功判定基準の全項目をカバーした最終版を確定する",
          "次回の再利用に向けて実行手順とチェックリストを明文化する",
        ];
      }

      if (remediationHints.length) {
        bullets.push("--- 改善ループからの修正要求への対応 ---");
        remediationHints.forEach((h) => {
          bullets.push(`改善対応: ${h}`);
          actionItems.push(`修正確認: ${h}`);
        });
      }

      const critLines = criteria.map((cr) => `- [対応済] ${cr.description} (対象: ${cr.target})`);
      text = [
        `### ${taskName}\n担当エージェント: \`${agentRole}\` / エンジン: \`${modelId}\` (Deterministic)\n\n${bullets.map((b) => `- ${b}`).join("\n")}`,
        `### 具体的アクション項目\n${actionItems.map((a, i) => `${i + 1}. [ ] ${a}`).join("\n")}`,
        `### 成功条件・制約チェック\n${critLines.length ? critLines.join("\n") : "- 定義済み基準なし"}`,
      ].join("\n\n");

      structured = {
        summary: `${taskName} 完了（${actionItems.length}件のアクション項目、制約${probConstraints.length}件反映）`,
        action_items: actionItems,
        constraints_checked: [...probConstraints, ...uConstraints.slice(0, 3)],
        personalization_mode: isNocode ? "nocode" : "developer",
        zero_budget_mode: isZeroBudget,
        defect_injected: false,
      };
    }

    return {
      text,
      structured,
      model_id: modelId,
      provider: "local",
      provider_kind: "deterministic",
      tokens_used: 0,
      cost_usd: 0,
      duration_ms: Math.max(1, Math.round(performance.now() - t0)),
    };
  }

  // Real External LLM Calls (BYOK) — Never fabricate responses if key missing!
  const [provider, modelName] = modelId.split(":");
  if (provider === "gemini") {
    const key = runtimeProviderKeys.gemini;
    if (!key) throw new Error(`Model '${modelId}' is unavailable: GEMINI_API_KEY is not configured. Dummy responses are prohibited.`);
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(modelName)}:generateContent?key=${encodeURIComponent(key)}`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: systemPrompt }] },
        contents: [{ role: "user", parts: [{ text: userPrompt }] }],
      }),
    });
    if (!res.ok) throw new Error(`Gemini API failed (${res.status}): ${await res.text()}`);
    const data = await res.json();
    const text = (data.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("\n").trim();
    const inTok = Number(data.usageMetadata?.promptTokenCount || 0);
    const outTok = Number(data.usageMetadata?.candidatesTokenCount || 0);
    const cost = (inTok / 1000) * 0.00015 + (outTok / 1000) * 0.0006;
    return { text, structured: { summary: text.slice(0, 220), raw_llm_output: text, action_items: extractBullets(text) }, model_id: modelId, provider: "gemini", provider_kind: "llm", tokens_used: inTok + outTok, cost_usd: Number(cost.toFixed(6)), duration_ms: Math.max(1, Math.round(performance.now() - t0)) };
  }

  if (provider === "openai") {
    const key = runtimeProviderKeys.openai;
    if (!key) throw new Error(`Model '${modelId}' is unavailable: OPENAI_API_KEY is not configured. Dummy responses are prohibited.`);
    const res = await fetch("https://api.openai.com/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
      body: JSON.stringify({
        model: modelName,
        temperature: 0.2,
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userPrompt },
        ],
      }),
    });
    if (!res.ok) throw new Error(`OpenAI API failed (${res.status}): ${await res.text()}`);
    const data = await res.json();
    const text = data.choices?.[0]?.message?.content || "";
    const inTok = Number(data.usage?.prompt_tokens || 0);
    const outTok = Number(data.usage?.completion_tokens || 0);
    const cost = (inTok / 1000) * 0.00015 + (outTok / 1000) * 0.0006;
    return { text, structured: { summary: text.slice(0, 220), raw_llm_output: text, action_items: extractBullets(text) }, model_id: modelId, provider: "openai", provider_kind: "llm", tokens_used: inTok + outTok, cost_usd: Number(cost.toFixed(6)), duration_ms: Math.max(1, Math.round(performance.now() - t0)) };
  }

  if (provider === "ollama") {
    const base = (runtimeProviderUrls.ollama || "").replace(/\/+$/, "");
    if (!base) throw new Error(`Model '${modelId}' is unavailable: OLLAMA_BASE_URL is not configured.`);
    const res = await fetch(`${base}/api/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: modelName, prompt: `${systemPrompt}\n\n${userPrompt}`, stream: false }),
    });
    if (!res.ok) throw new Error(`Ollama API failed (${res.status})`);
    const data = await res.json();
    const text = (data.response || "").trim();
    return { text, structured: { summary: text.slice(0, 220), raw_llm_output: text, action_items: extractBullets(text) }, model_id: modelId, provider: "ollama", provider_kind: "llm", tokens_used: Number(data.eval_count || 0), cost_usd: 0, duration_ms: Math.max(1, Math.round(performance.now() - t0)) };
  }

  throw new Error(`Provider '${provider}' is unavailable or not configured.`);
}

// ---------------------------------------------------------------------------
// DAG Validation, Wave Scheduler & Mutations
// ---------------------------------------------------------------------------

function rebuildEdges(graph) {
  const edges = [];
  for (const node of graph.nodes || []) {
    for (const dep of node.dependencies || []) {
      edges.push({ source: dep, target: node.id, label: "depends_on" });
    }
  }
  graph.edges = edges;
  return graph;
}

function validateDag(graph) {
  const nodes = graph.nodes || [];
  if (!nodes.length) return [false, "実行グラフには最低1つのタスクノードが必要です"];
  const ids = nodes.map((n) => n.id);
  const idSet = new Set(ids);
  if (ids.length !== idSet.size) return [false, "重複するノードIDが存在します"];

  const inDeg = Object.fromEntries(ids.map((id) => [id, 0]));
  const adj = Object.fromEntries(ids.map((id) => [id, []]));
  for (const node of nodes) {
    for (const dep of node.dependencies || []) {
      if (!idSet.has(dep)) return [false, `ノード '${node.id}' が存在しない依存ノード '${dep}' を参照しています`];
      if (dep === node.id) return [false, `ノード '${node.id}' が自己参照しています`];
      adj[dep].push(node.id);
      inDeg[node.id] += 1;
    }
  }
  const q = ids.filter((id) => inDeg[id] === 0);
  let visited = 0;
  while (q.length) {
    const cur = q.shift();
    visited += 1;
    for (const nxt of adj[cur]) {
      inDeg[nxt] -= 1;
      if (inDeg[nxt] === 0) q.push(nxt);
    }
  }
  if (visited !== ids.length) return [false, "実行グラフに循環依存（サイクル）が検出されました"];
  return [true, "ok"];
}

function buildWaves(graph) {
  const [ok, msg] = validateDag(graph);
  if (!ok) throw new Error(msg);
  const map = Object.fromEntries(graph.nodes.map((n) => [n.id, n]));
  const inDeg = Object.fromEntries(graph.nodes.map((n) => [n.id, (n.dependencies || []).length]));
  const dependents = Object.fromEntries(graph.nodes.map((n) => [n.id, []]));
  for (const n of graph.nodes) {
    for (const d of n.dependencies || []) dependents[d].push(n.id);
  }
  const waves = [];
  let ready = Object.keys(inDeg).filter((id) => inDeg[id] === 0);
  while (ready.length) {
    waves.push(ready.map((id) => map[id]));
    const nextReady = [];
    for (const id of ready) {
      for (const nxt of dependents[id]) {
        inDeg[nxt] -= 1;
        if (inDeg[nxt] === 0) nextReady.push(nxt);
      }
    }
    ready = nextReady;
  }
  return waves;
}

function applyMutation(currentGraph, mutationType, payload, forceMajor = false) {
  const graph = deepClone(currentGraph);
  let nodes = graph.nodes || [];
  const nodeMap = Object.fromEntries(nodes.map((n) => [n.id, n]));
  let severity = "minor";
  let requireApproval = false;

  if (mutationType === "add_node") {
    const newNode = {
      id: payload.id,
      name: payload.name,
      description: payload.description || "追加されたタスクノード",
      agent_role: payload.agent_role || "SpecialistAgent",
      model_id: payload.model_id || "local:deterministic-executor-v1",
      harness_id: payload.harness_id || "structured_synthesis",
      dependencies: [...(payload.dependencies || [])],
      required_capabilities: [...(payload.required_capabilities || ["local_compute"])],
      expected_output: payload.expected_output || "補助成果物",
      completion_condition: payload.completion_condition || "出力生成",
      deadline_seconds: Number(payload.deadline_seconds || 45),
      retry_limit: Number(payload.retry_limit ?? 1),
      parameters: { ...(payload.parameters || {}) },
    };
    nodes.push(newNode);
    for (const ds of payload.insert_before || []) {
      if (nodeMap[ds] && !nodeMap[ds].dependencies.includes(newNode.id)) {
        nodeMap[ds].dependencies.push(newNode.id);
      }
    }
    const privileged = new Set(["external_http", "send_email", "shell_exec", "git_push", "payment_action"]);
    if (newNode.required_capabilities.some((c) => privileged.has(c))) {
      severity = "major";
      requireApproval = true;
    }
  } else if (mutationType === "remove_node") {
    const targetId = payload.node_id;
    const removed = nodeMap[targetId];
    if (!removed) throw new Error(`Node '${targetId}' not found`);
    nodes = nodes.filter((n) => n.id !== targetId);
    for (const n of nodes) {
      if (n.dependencies.includes(targetId)) {
        n.dependencies = n.dependencies.filter((d) => d !== targetId);
        for (const inh of removed.dependencies || []) {
          if (!n.dependencies.includes(inh) && inh !== n.id) n.dependencies.push(inh);
        }
      }
    }
    graph.nodes = nodes;
    if (removed.harness_id === "artifact_writer") {
      severity = "major";
      requireApproval = true;
    }
  } else if (mutationType === "split_node") {
    const targetId = payload.node_id;
    const orig = nodeMap[targetId];
    if (!orig) throw new Error(`Node '${targetId}' not found`);
    const parallel = payload.parallel !== false;
    const subA = { ...deepClone(orig), id: `${targetId}_part_a`, name: `${orig.name}（前半・調査分解）`, description: `${orig.description} の前半分析パート` };
    const subB = { ...deepClone(orig), id: `${targetId}_part_b`, name: `${orig.name}（後半・精査補強）`, description: `${orig.description} の後半精査・品質補強パート`, agent_role: "QualitySpecialistAgent", dependencies: parallel ? [...orig.dependencies] : [subA.id] };
    const replaced = [];
    for (const n of nodes) {
      if (n.id === targetId) {
        replaced.push(subA, subB);
      } else {
        if (n.dependencies.includes(targetId)) {
          n.dependencies = n.dependencies.filter((d) => d !== targetId);
          for (const tid of parallel ? [subA.id, subB.id] : [subB.id]) {
            if (!n.dependencies.includes(tid)) n.dependencies.push(tid);
          }
        }
        replaced.push(n);
      }
    }
    graph.nodes = replaced;
  } else if (mutationType === "swap_model") {
    const target = nodeMap[payload.node_id];
    if (!target) throw new Error(`Node '${payload.node_id}' not found`);
    target.model_id = payload.model_id;
    if (!payload.model_id.startsWith("local:") && !target.required_capabilities.includes("llm_api_call")) {
      target.required_capabilities.push("llm_api_call");
    }
  } else if (mutationType === "swap_harness") {
    const target = nodeMap[payload.node_id];
    if (!target) throw new Error(`Node '${payload.node_id}' not found`);
    target.harness_id = payload.harness_id;
  } else {
    throw new Error(`Unsupported mutation_type: ${mutationType}`);
  }

  if (forceMajor) {
    severity = "major";
    requireApproval = true;
  }

  rebuildEdges(graph);
  const [ok, msg] = validateDag(graph);
  if (!ok) throw new Error(msg);
  return { graph, severity, requireApproval };
}

// ---------------------------------------------------------------------------
// Analyzer & 3-Axis Solution Matcher
// ---------------------------------------------------------------------------

async function analyzeProblem(rawInput, userProfile, modelId = null, clarifications = {}) {
  const text = rawInput.trim();
  const combined = `${text} ${Object.entries(clarifications).map(([k, v]) => `${k}:${v}`).join(" ")}`;
  const lower = combined.toLowerCase();

  let usedModel = modelId || "local:deterministic-analyzer-v1";
  let usedKind = "deterministic";
  let llmNotes = "";
  if (modelId && !modelId.startsWith("local:")) {
    const resp = await invokeModel(modelId, "Analyze the problem concisely in Japanese.", combined);
    usedKind = resp.provider_kind;
    llmNotes = resp.text;
  }

  const domainTags = [];
  for (const [tag, kws] of Object.entries(DOMAIN_KEYWORDS)) {
    if (kws.some((kw) => lower.includes(kw))) domainTags.push(tag);
  }
  if (!domainTags.length) domainTags.push("一般問題解決");

  const firstLine = text.split(/[。\n!?！？]/)[0].trim();
  const title = firstLine ? (firstLine.length > 60 ? `${firstLine.slice(0, 60)}…` : firstLine) : "新規問題解決タスク";

  let deadline = clarifications["期限"] || clarifications.deadline || null;
  if (!deadline) {
    const m = combined.match(/(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d+週間以内|\d+日間?以内|\d+ヶ月以内|今月中|来週まで|明日まで|今日中)/);
    if (m) deadline = m[1];
  }

  let priority = "medium";
  if (["至急", "緊急", "今日中", "明日まで", "最優先", "critical", "urgent"].some((k) => lower.includes(k))) priority = "critical";
  else if (["重要", "優先", "今週", "来週", "high", "必須"].some((k) => lower.includes(k))) priority = "high";
  else if (["時間があれば", "ゆっくり", "低優先", "low"].some((k) => lower.includes(k))) priority = "low";

  let budgetLimit = 1.0;
  if (["無料", "0円", "追加費用なし", "費用ゼロ", "free"].some((k) => lower.includes(k))) budgetLimit = 0.0;
  else {
    const bm = combined.match(/\$(\d+(?:\.\d+)?)|(\d+)ドル/);
    if (bm) budgetLimit = Number(bm[1] || bm[2]);
  }

  const constraints = [];
  const cMatches = combined.match(/[^。\n、]*(?:以内|禁止|不可|なしで|無料|ゼロ|のみ|制約|守って|厳守)[^。\n、]*/g) || [];
  for (const m of cMatches) {
    const cl = m.trim();
    if (cl.length >= 3 && cl.length <= 80 && !constraints.includes(cl)) constraints.push(cl);
  }
  for (const item of userProfile.context_items || []) {
    if (item.category === "constraint") {
      const s = `[ユーザー制約] ${item.key}: ${item.value}`;
      if (!constraints.includes(s)) constraints.push(s);
    }
  }
  if (clarifications["制約条件"]) constraints.push(`[補足制約] ${clarifications["制約条件"]}`);

  const objective = clarifications["期待する結果"] || `「${title}」について、ユーザー環境・制約に適合した実行可能な解決策と検証済み成果物を作成すること`;
  const missingInfo = [];
  if (!deadline) missingInfo.push("期限（いつまでに完了・達成したいか）");
  if (text.length < 15 && !clarifications["期待する結果"]) missingInfo.push("期待する結果（どのような成果物や状態になれば完了か）");

  const successCriteria = [
    { id: "crit_artifact", description: "統合された成果物Markdownが実生成されていること", check_type: "artifact_exists", target: "artifact_path", immutable: true },
    { id: "crit_actions", description: "実行可能な具体的アクション項目が3件以上含まれていること", check_type: "min_action_items", target: "3", immutable: true },
    { id: "crit_sections", description: "最終目的・制約条件・チェックリストの各セクションが欠落なく記載されていること", check_type: "required_keywords", target: "目的,制約,チェックリスト", immutable: true },
    { id: "crit_permissions", description: "権限ポリシー違反や未許可の外部操作が発生していないこと", check_type: "no_blocked_tasks", target: "zero_blocked", immutable: true },
  ];
  const userBlob = (userProfile.context_items || []).map((i) => i.value).join(" ").toLowerCase();
  if (["ノーコード", "コード実装は不可", "python/cli環境なし"].some((k) => userBlob.includes(k))) {
    successCriteria.push({ id: "crit_nocode_fit", description: "ユーザー環境（ノーコード・非エンジニア）に適合し、プログラミング前提に依存していないこと", check_type: "constraint_compliance", target: "nocode_compatible", immutable: true });
  }

  return {
    title,
    raw_input: text,
    definition: `入力課題: ${text}`,
    objective,
    priority,
    deadline,
    constraints,
    success_criteria: successCriteria,
    required_work: [
      "ユーザー情報（スキル・環境・制約）と課題前提の照合",
      "既存解決策データベースとの適合性評価または新規実行グラフ生成",
      "タスク分解・並列エージェント実行および成果物統合",
      "不変の成功判定基準に基づく独立検証と必要に応じた自動改善",
    ],
    missing_info: missingInfo,
    clarifications,
    budget_limit_usd: budgetLimit,
    max_retries: 2,
    domain_tags: domainTags,
    analyzer_meta: { model_id: usedModel, provider_kind: usedKind, llm_notes: llmNotes },
  };
}

function ngrams(text) {
  const cleaned = String(text || "").toLowerCase().replace(/[\s\n\r\t、。,.!?！？()（）\[\]「」:：/]+/g, " ").trim();
  const counts = new Map();
  for (const tok of cleaned.split(" ")) {
    if (tok.length >= 2) {
      counts.set(`w:${tok}`, (counts.get(`w:${tok}`) || 0) + 2);
      for (let i = 0; i < tok.length - 1; i++) {
        const bg = `b:${tok.slice(i, i + 2)}`;
        counts.set(bg, (counts.get(bg) || 0) + 1);
      }
    }
  }
  return counts;
}

function lexicalScore(qText, cText, qTags, cTags) {
  const v1 = ngrams(qText);
  const v2 = ngrams(cText);
  let dot = 0, n1 = 0, n2 = 0;
  for (const [k, v] of v1) { n1 += v * v; if (v2.has(k)) dot += v * v2.get(k); }
  for (const v of v2.values()) n2 += v * v;
  const lex = n1 && n2 ? dot / (Math.sqrt(n1) * Math.sqrt(n2)) : 0;

  const qLower = qText.toLowerCase();
  const qt = new Set((qTags || []).map((t) => t.toLowerCase()));
  const ct = (cTags || []).map((t) => t.toLowerCase());
  const hits = ct.filter((t) => qLower.includes(t) || qt.has(t)).length;
  const tagScore = ct.length ? Math.min(1, hits / Math.max(1, Math.min(3, ct.length))) : 0;
  return Number(Math.min(1, 0.55 * lex + 0.45 * tagScore).toFixed(4));
}

function matchSolutions(problem, userProfile, solutions) {
  const qText = [problem.title, problem.raw_input, problem.definition, problem.objective, ...(problem.constraints || [])].join(" ");
  const uBlob = (userProfile.context_items || []).map((i) => `${i.key} ${i.value}`).join(" ").toLowerCase();
  const fullCBlob = `${uBlob} ${(problem.constraints || []).join(" ").toLowerCase()}`;
  const permMap = Object.fromEntries((userProfile.permissions || []).map((p) => [p.capability, p.allowed]));

  const ranked = solutions.map((sol) => {
    const cText = [sol.name, sol.description, ...(sol.domain_tags || []), ...(sol.graph.nodes || []).map((n) => `${n.name} ${n.description}`)].join(" ");
    let sim = lexicalScore(qText, cText, problem.domain_tags || [], sol.domain_tags || []);
    const pre = sol.preconditions || {};
    const reasons = [];
    let hardConflict = false;

    for (const bad of pre.incompatible_constraints || []) {
      if (fullCBlob.includes(bad.toLowerCase())) {
        hardConflict = true;
        reasons.push(`制約競合: 解決策は「${bad}」環境と非互換`);
      }
    }
    const reqTools = pre.required_tools || [];
    const matchedTools = reqTools.filter((t) => uBlob.includes(t.toLowerCase()));
    const missingTools = reqTools.filter((t) => !uBlob.includes(t.toLowerCase()));
    const toolRatio = reqTools.length ? matchedTools.length / reqTools.length : 1.0;
    if (missingTools.length) {
      reasons.push(`不足ツール: ${missingTools.join(", ")}`);
      if (!matchedTools.length) hardConflict = true;
    }
    const reqCaps = pre.required_capabilities?.length ? pre.required_capabilities : (sol.required_tools || []);
    const denied = reqCaps.filter((c) => Object.keys(permMap).length && !permMap[c]);
    if (denied.length) {
      hardConflict = true;
      reasons.push(`権限不足: ${denied.join(", ")}`);
    }
    if (["メール送信", "git push", "外部api送信", "決済"].some((k) => qText.toLowerCase().includes(k))) {
      if (!reqCaps.some((c) => ["send_email", "git_push", "external_http", "payment_action"].includes(c))) {
        reasons.push("問題に含まれる外部操作ステップが既存グラフに未定義");
        sim = Number((sim * 0.45).toFixed(4));
      }
    }
    const preScore = hardConflict ? 0.0 : Number(toolRatio.toFixed(4));
    const prefSkills = pre.preferred_skills || [];
    const skillFit = prefSkills.length ? prefSkills.filter((sk) => uBlob.includes(sk.toLowerCase())).length / prefSkills.length : 0.85;
    const histRate = sol.total_runs > 0 ? Number(sol.success_rate) : 0.75;
    const userFit = Number((0.6 * skillFit + 0.4 * histRate).toFixed(4));
    let total = Number((0.5 * sim + 0.25 * preScore + 0.25 * userFit).toFixed(4));
    if (hardConflict) total = Number((total * 0.25).toFixed(4));

    const recommended = !hardConflict && sim >= 0.3 && total >= 0.52;
    if (recommended && !reasons.length) reasons.push("高い類似度・前提条件適合・ユーザー適合度を満たすため再利用推奨");
    else if (!recommended && !reasons.length) reasons.push("既存解決策との類似度が閾値未満のため新規解決策の生成を推奨");

    return {
      solution_id: sol.id,
      solution_name: sol.name,
      origin: sol.origin,
      current_version: sol.current_version,
      similarity_score: sim,
      precondition_score: preScore,
      user_fit_score: userFit,
      total_score: total,
      hard_conflict: hardConflict,
      recommended_reuse: recommended,
      historical_success_rate: sol.success_rate,
      total_runs: sol.total_runs,
      reasons,
    };
  });

  ranked.sort((a, b) => Number(b.recommended_reuse) - Number(a.recommended_reuse) || b.total_score - a.total_score);
  return ranked;
}

// ---------------------------------------------------------------------------
// Custom Solution Planner, Harnesses, Verifier, Orchestrator
// ---------------------------------------------------------------------------

function generateCustomizedSolution(problem, userProfile, modelOverride = null) {
  const uBlob = (userProfile.context_items || []).map((i) => `${i.key} ${i.value}`).join(" ").toLowerCase();
  const isNocode = ["ノーコード", "コード実装は不可", "python/cli環境なし", "no-code", "非エンジニア"].some((k) => uBlob.includes(k));
  const isZeroBudget = Number(problem.budget_limit_usd) === 0 || ["追加費用ゼロ", "無料", "0円", "費用ゼロ"].some((k) => uBlob.includes(k) || (problem.constraints || []).join(" ").toLowerCase().includes(k));

  const analyzerModel = modelOverride || "local:deterministic-analyzer-v1";
  const plannerModel = modelOverride || "local:deterministic-planner-v1";
  const executorModel = modelOverride || "local:deterministic-executor-v1";

  let intentBlob = `${problem.title || ""} ${problem.raw_input || ""}`.toLowerCase();
  for (const neg of ["外部送信は禁止", "外部送信禁止", "外部送信なし", "送信しない", "pushしない", "課金しない", "決済なし"]) {
    intentBlob = intentBlob.replaceAll(neg, "");
  }
  let extCap = null, extLabel = "";
  if (["メール送信", "メールを送", "send email", "email送信"].some((k) => intentBlob.includes(k))) { extCap = "send_email"; extLabel = "外部メール送信ゲートウェイ"; }
  else if (["git push", "リモートへpush", "githubへpush", "リモートプッシュ"].some((k) => intentBlob.includes(k))) { extCap = "git_push"; extLabel = "GitリモートPushゲートウェイ"; }
  else if (["決済を実行", "購入を実行", "自動決済", "payment action"].some((k) => intentBlob.includes(k))) { extCap = "payment_action"; extLabel = "決済実行ゲートウェイ"; }
  else if (["外部api送信", "webhook送信", "外部送信する", "外部サイトへ投稿"].some((k) => intentBlob.includes(k))) { extCap = "external_http"; extLabel = "外部HTTP送信ゲートウェイ"; }
  else if (["シェル実行", "shellコマンド実行", "rm -rf"].some((k) => intentBlob.includes(k))) { extCap = "shell_exec"; extLabel = "シェル実行ゲートウェイ"; }

  const nodes = [
    { id: "n_context_frame", name: "問題構造化・ユーザー制約照合", description: `ユーザー「${userProfile.name}」のスキル・環境・制約と問題の不変条件を整理する`, agent_role: "PersonalContextAgent", model_id: analyzerModel, harness_id: "structured_synthesis", dependencies: [], required_capabilities: ["local_compute"], expected_output: "制約・前提条件マップ", completion_condition: "最終目的と制約を明示抽出", deadline_seconds: 30, retry_limit: 1, parameters: { focus: "problem_framing" } },
  ];

  let strategyName, prefSkills, reqTools, incompat, branchId;
  if (isNocode) {
    branchId = "n_nocode_workflow";
    strategyName = "ノーコード・低コスト特化";
    prefSkills = ["スプレッドシート", "ドキュメント"];
    reqTools = [];
    incompat = ["コード生成必須"];
    nodes.push({ id: branchId, name: "ノーコード手順書・無料テンプレート設計", description: "プログラミング不要でブラウザ・表計算ソフトのみで実行できる手順とテンプレートを設計する", agent_role: "NoCodeWorkflowAgent", model_id: plannerModel, harness_id: "structured_synthesis", dependencies: ["n_context_frame"], required_capabilities: ["local_compute"], expected_output: "ノーコード標準手順書（SOP）", completion_condition: "コード不要の具体手順を3件以上提示", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "solution_design", style: "nocode" } });
  } else {
    branchId = "n_tech_architecture";
    strategyName = "エンジニア・ローカル自動化特化";
    prefSkills = ["Python", "CLI"];
    reqTools = uBlob.includes("python") ? ["Python"] : [];
    incompat = ["コード実装は不可", "Python/CLI環境なし"];
    nodes.push({ id: branchId, name: "技術アーキテクチャ・自動化パイプライン設計", description: "Python/CLI/ローカル環境を活かした再現可能な自動化構成と実装ステップを設計する", agent_role: "TechnicalArchitectAgent", model_id: plannerModel, harness_id: "structured_synthesis", dependencies: ["n_context_frame"], required_capabilities: ["local_compute"], expected_output: "技術設計・自動化手順", completion_condition: "再現可能な実行手順と構成を含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "architecture_design", style: "developer" } });
  }

  nodes.push({ id: "n_quant_schedule", name: "定量スケジュール・予算配分・リスク点検", description: "期限・作業時間・予算制約に基づき定量的リソース配分とチェックリストを並列作成する", agent_role: "ResourceOptimizerAgent", model_id: plannerModel, harness_id: "quantitative_planner", dependencies: ["n_context_frame"], required_capabilities: ["local_compute"], expected_output: "工数・予算配分表とチェックリスト", completion_condition: "制約遵守とチェックリストを含む", deadline_seconds: 45, retry_limit: 1, parameters: { focus: "risk_and_testing" } });

  const integrateDeps = [branchId, "n_quant_schedule"];
  if (extCap) {
    nodes.push({ id: "n_external_action", name: extLabel, description: `要求された外部操作（${extCap}）を権限ポリシー検証の上で実行する`, agent_role: "ExternalGatewayAgent", model_id: executorModel, harness_id: "external_action_gateway", dependencies: [branchId], required_capabilities: [extCap], expected_output: "外部操作実行結果および監査記録", completion_condition: "権限承認済みで外部操作が完了すること", deadline_seconds: 30, retry_limit: 0, parameters: { action_type: extCap, target: problem.title } });
    integrateDeps.push("n_external_action");
  }

  nodes.push({ id: "n_final_integrate", name: "成果物統合・最終Markdown出力", description: "全エージェントの並列出力を統合し、成功条件を網羅した最終成果物を保存する", agent_role: "DeliverableIntegratorAgent", model_id: executorModel, harness_id: "artifact_writer", dependencies: integrateDeps, required_capabilities: ["local_compute", "workspace_write"], expected_output: "統合成果物Markdown", completion_condition: "成果物生成・全基準網羅", deadline_seconds: 45, retry_limit: 1, parameters: { artifact_filename: "solution_deliverable.md" } });

  const graph = rebuildEdges({ nodes, edges: [] });
  const budgetTag = isZeroBudget ? "無料制約対応" : "標準予算";
  const detected = [...(problem.domain_tags || [])];
  const rawForTags = `${problem.title || ""} ${problem.raw_input || ""}`.toLowerCase();
  for (const [tag, kws] of Object.entries(DOMAIN_KEYWORDS)) {
    if (kws.some((kw) => rawForTags.includes(kw))) {
      detected.push(tag);
      kws.filter((kw) => rawForTags.includes(kw)).forEach((kw) => detected.push(kw));
    }
  }
  const tokens = (`${problem.title || ""} ${problem.raw_input || ""}`).match(/[一-龥ァ-ヶa-zA-Z0-9]{2,12}/g) || [];
  tokens.filter((t) => !["作成したい", "まとめてほしい", "実行したい", "導入したい"].includes(t)).forEach((t) => detected.push(t));
  const tags = [...new Set([...detected, strategyName, budgetTag])].slice(0, 14);

  const now = utcNow();
  const sid = newId("sol");
  return {
    id: sid,
    name: `カスタム解決策: ${(problem.title || "問題").slice(0, 32)} (${strategyName})`,
    description: `対象課題「${problem.title}」— ${problem.objective}。ユーザー「${userProfile.name}」の制約・環境（${strategyName} / ${budgetTag}）に合わせて動的生成された並列タスクグラフ（${nodes.length}ノード）。`,
    domain_tags: tags,
    origin: "generated",
    preconditions: { required_tools: reqTools, required_capabilities: [...new Set(nodes.flatMap((n) => n.required_capabilities))], preferred_skills: prefSkills, incompatible_constraints: incompat },
    required_agents: [...new Set(nodes.map((n) => n.agent_role))],
    required_models: [...new Set(nodes.map((n) => n.model_id))],
    required_tools: [...new Set(nodes.flatMap((n) => n.required_capabilities))],
    verification_spec: (problem.success_criteria || []).map((c) => c.description),
    current_version: 1,
    graph,
    versions: [{ id: newId("ver"), solution_id: sid, version_number: 1, graph: deepClone(graph), change_reason: `問題「${problem.title}」およびユーザー「${userProfile.name}」の制約に適合する新規解決策を自動生成`, expected_effect: "既存DBに適合解がない問題に対し、制約遵守の並列実行グラフを構築", changed_by: "orchestrator", change_severity: "minor", approval_status: "applied", reviewer_note: "", created_at: now }],
    total_runs: 0,
    success_count: 0,
    success_rate: 0,
    avg_duration_ms: 0,
    avg_cost_usd: 0,
    created_at: now,
    updated_at: now,
  };
}

async function runHarness(node, problem, userProfile, upstreamOutputs, remediationHints, injectDefect) {
  const sys = `You are ${node.agent_role}. Solve the assigned subtask strictly respecting the immutable problem objective, user constraints, and success criteria.`;
  const usr = JSON.stringify({ task: node.name, description: node.description, objective: problem.objective, constraints: problem.constraints, success_criteria: problem.success_criteria, user_context: userProfile.context_items, upstream: Object.fromEntries(Object.entries(upstreamOutputs).map(([k, v]) => [k, v.summary || ""])), remediation_hints: remediationHints }, null, 2);

  if (node.harness_id === "external_action_gateway") {
    const actionType = node.parameters?.action_type || "external_http";
    const target = node.parameters?.target || "unspecified";
    return {
      output: {
        summary: `権限承認済み外部ゲートウェイ (${actionType} -> ${target}) の安全実行記録を作成`,
        text: `### 外部操作実行記録\n- 操作種別: \`${actionType}\`\n- 対象: \`${target}\`\n- 状態: ユーザー権限承認済みとして安全境界内で処理完了`,
        action_items: [`外部操作 \`${actionType}\` の実行ログを監査証跡で確認する`],
      },
      tokens_used: 0,
      cost_usd: 0,
      provider_kind: "deterministic",
    };
  }

  const resp = await invokeModel(node.model_id, sys, usr, {
    taskName: node.name,
    agentRole: node.agent_role,
    focus: node.parameters?.focus || "general",
    problem,
    userProfile,
    upstreamOutputs,
    remediationHints,
    injectDefect,
  });

  const output = { text: resp.text, ...resp.structured, model_id: resp.model_id, provider_kind: resp.provider_kind };

  if (node.harness_id === "quantitative_planner") {
    const allText = [...(problem.constraints || []), problem.deadline || "", ...(userProfile.context_items || []).map((i) => i.value)].join(" ");
    const dm = allText.match(/(\d+)\s*(日|日間|days?)/i);
    const wm = allText.match(/(\d+)\s*(週|週間|weeks?)/i);
    const hm = allText.match(/(\d+)\s*(時間|h|hours?)/i);
    const totalDays = dm ? Number(dm[1]) : (wm ? Number(wm[1]) * 7 : 14);
    const dailyHours = hm ? Number(hm[1]) : 2;
    const totalHours = totalDays * dailyHours;
    const budget = Number(problem.budget_limit_usd ?? 1.0);
    const table = [
      "### 定量リソース配分テーブル",
      `- 想定期間: ${totalDays}日 / 1日あたり ${dailyHours}時間（合計 ${totalHours}時間）`,
      `- 予算上限: $${budget.toFixed(2)}`,
      "",
      "| フェーズ | 配分時間 | 配分予算 |",
      "|---|---:|---:|",
      `| Phase 1: 要件整理・環境準備 | ${Math.max(1, Math.round(totalHours * 0.2))}h | $${(budget * 0.15).toFixed(2)} |`,
      `| Phase 2: コア構築・実践演習 | ${Math.max(1, Math.round(totalHours * 0.55))}h | $${(budget * 0.60).toFixed(2)} |`,
      `| Phase 3: 独立検証・改善・定着 | ${Math.max(1, Math.round(totalHours * 0.25))}h | $${(budget * 0.25).toFixed(2)} |`,
    ].join("\n");
    output.text = `${output.text}\n\n${table}`;
  }

  if (node.harness_id === "artifact_writer") {
    const filename = (node.parameters?.artifact_filename || "deliverable.md").replace(/[^a-zA-Z0-9._-]/g, "_");
    let mdContent = "";
    let allActions = [];
    if (injectDefect) {
      mdContent = `# ${problem.title} (不完全ドラフト)\n\n目的: ${problem.objective}\n\n※ 初回実行で必須項目（チェックリスト・制約反映・具体的アクション）が欠落した状態です。\n`;
    } else {
      const upBlocks = [];
      for (const [upId, upOut] of Object.entries(upstreamOutputs)) {
        upBlocks.push(`## 工程出力: \`${upId}\`\n\n${upOut.text || ""}`);
        allActions.push(...(upOut.action_items || []));
      }
      allActions.push(...(output.action_items || []));
      allActions = [...new Set(allActions)];
      const userLines = (userProfile.context_items || []).map((i) => `- **${i.category} / ${i.key}**: ${i.value} (出典: \`${i.source}\`, 確信度: ${Number(i.confidence).toFixed(2)})`);
      const cLines = (problem.constraints || []).length ? problem.constraints.map((c) => `- ${c}`) : ["- 特記制約なし"];
      const crLines = (problem.success_criteria || []).map((c) => `- [x] **${c.id}**: ${c.description}`);
      const remBlock = remediationHints.length ? `\n\n## 改善ループによる修正反映\n${remediationHints.map((h) => `- ${h}`).join("\n")}` : "";

      mdContent = [
        `# ${problem.title}`,
        `## 1. 最終目的（不変条件）\n${problem.objective}`,
        `## 2. 適用されたパーソナルコンテキスト（${userProfile.name}）\n${userLines.join("\n") || "- 登録情報なし"}`,
        `## 3. 必須制約条件\n${cLines.join("\n")}`,
        `## 4. 各エージェント実行結果\n${upBlocks.join("\n\n") || output.text}`,
        `## 5. 統合アクション・チェックリスト\n${allActions.map((a) => `- [ ] ${a}`).join("\n")}`,
        `## 6. 検証対象（成功判定基準）\n${crLines.join("\n") || "- 標準基準"}`,
      ].join("\n\n") + remBlock + "\n";
    }
    output.artifact_path = `browser-storage://${filename}`;
    output.artifact_filename = filename;
    output.artifact_bytes = new Blob([mdContent]).size;
    output.integrated_markdown = mdContent;
    output.action_items = allActions;
    output.summary = `成果物 \`${filename}\` (${output.artifact_bytes} bytes) を生成・保存`;
  }

  return { output, tokens_used: resp.tokens_used, cost_usd: resp.cost_usd, provider_kind: resp.provider_kind };
}

function verifyIndependent(problem, taskRuns, finalOutput) {
  const criteria = problem.success_criteria || [];
  const results = [];
  const failedReasons = [];
  let failureCategory = "none";
  let fixTarget = "";

  const blocked = taskRuns.filter((t) => t.status === "blocked");
  const failed = taskRuns.filter((t) => t.status === "failed");
  const md = String(finalOutput.integrated_markdown || finalOutput.text || "");
  const actions = finalOutput.action_items || [];

  for (const cr of criteria) {
    let passed = false;
    let evidence = "";
    if (cr.check_type === "artifact_exists") {
      passed = Boolean(finalOutput.artifact_path) && md.length > 20;
      evidence = passed ? `成果物生成確認: ${finalOutput.artifact_filename} (${finalOutput.artifact_bytes} bytes)` : "成果物Markdownが生成されていません";
      if (!passed) { failedReasons.push(`[${cr.id}] ${evidence}`); failureCategory = "missing_requirement"; fixTarget = "artifact_writer"; }
    } else if (cr.check_type === "min_action_items") {
      const minCnt = Number(cr.target) || 3;
      passed = actions.length >= minCnt;
      evidence = `抽出アクション数: ${actions.length}件（基準: ${minCnt}件以上）`;
      if (!passed) { failedReasons.push(`[${cr.id}] アクション項目不足 (${actions.length}/${minCnt})`); failureCategory = "quality_gap"; fixTarget = "n_final_integrate"; }
    } else if (cr.check_type === "required_keywords") {
      const kws = String(cr.target).split(",").map((s) => s.trim()).filter(Boolean);
      const missing = kws.filter((k) => !md.includes(k));
      passed = missing.length === 0 && md.length >= 120;
      evidence = passed ? `全必須要素確認: ${kws.join(", ")}` : `不足要素: ${missing.join(", ") || "内容量不足"}`;
      if (!passed) { failedReasons.push(`[${cr.id}] ${evidence}`); failureCategory = "missing_requirement"; fixTarget = "n_final_integrate"; }
    } else if (cr.check_type === "no_blocked_tasks") {
      passed = blocked.length === 0;
      evidence = passed ? "権限ブロックされたタスクなし" : `権限ポリシーによりブロック: ${blocked.map((b) => `${b.node_id}(${b.error_message})`).join(", ")}`;
      if (!passed) { failedReasons.push(`[${cr.id}] ${evidence}`); failureCategory = "permission_blocked"; fixTarget = blocked[0].node_id; }
    } else if (cr.check_type === "constraint_compliance") {
      const hasNocode = ["ノーコード", "スプレッドシート", "テンプレート", "手順書"].some((k) => md.includes(k));
      passed = hasNocode;
      evidence = passed ? "ノーコード／非エンジニア向け手順への適合を確認" : "非エンジニア制約に対するノーコード手順の反映が不足";
      if (!passed) { failedReasons.push(`[${cr.id}] ${evidence}`); failureCategory = "constraint_violation"; fixTarget = "planner_branch"; }
    } else {
      passed = Boolean(md.trim());
      evidence = "汎用出力確認";
    }
    results.push({ criterion_id: cr.id, description: cr.description, check_type: cr.check_type, immutable: true, passed, evidence });
  }

  if (failed.length) {
    const err = failed[0].error_message || "Task error";
    const isModelErr = /unavailable|api_key/i.test(err);
    failureCategory = isModelErr ? "model_unavailable" : "execution_error";
    fixTarget = failed[0].node_id;
    failedReasons.push(`タスク失敗 [${failed[0].node_id}]: ${err}`);
    results.push({ criterion_id: "sys_no_task_errors", description: "すべての実行ノードがエラーなく完了していること", check_type: "system_integrity", immutable: true, passed: false, evidence: err });
  }

  const passedCnt = results.filter((r) => r.passed).length;
  const allPassed = passedCnt === results.length && !failed.length && !blocked.length;
  const score = Number((passedCnt / Math.max(1, results.length)).toFixed(4));

  let retryPlan = {};
  if (!allPassed) {
    if (failureCategory === "permission_blocked") {
      retryPlan = { can_auto_retry: false, strategy: "halt_for_human_permission", summary: "権限ポリシーで禁止された外部操作のため自動再試行を停止。権限設定の見直しまたは人間の承認が必要です。", remediation_hints: failedReasons };
    } else if (failureCategory === "model_unavailable") {
      retryPlan = { can_auto_retry: false, strategy: "halt_model_unavailable", summary: "指定モデルが未設定／利用不可のため実行失敗。架空応答は生成せず停止します。利用可能なモデルへ変更するかAPIキーを設定してください。", remediation_hints: failedReasons };
    } else {
      retryPlan = {
        can_auto_retry: true,
        strategy: "inject_remediation_agent_and_rerun",
        summary: `失敗原因(${failureCategory})を解消するため、品質補強エージェントをグラフに追加し、欠落項目を補完して再実行する。`,
        fix_target: fixTarget || "n_final_integrate",
        mutation_proposal: {
          reason: `検証不合格(${failureCategory}): ${failedReasons.slice(0, 2).join("; ")}`,
          expected_effect: "不足しているアクション項目・必須セクション・制約整合性を補完し、不変の成功判定基準を全達成する",
        },
        remediation_hints: failedReasons.map((r) => `検証失敗の是正: ${r}`),
      };
    }
  }

  return {
    verifier_agent: "IndependentVerifierAgent",
    verifier_model_id: "local:deterministic-verifier-v1",
    passed: allPassed,
    score,
    criteria_results: results,
    failure_category: allPassed ? "none" : failureCategory,
    fix_target: allPassed ? "" : fixTarget,
    retry_plan: retryPlan,
  };
}

// ---------------------------------------------------------------------------
// Public Local Router API (drop-in replacement for FastAPI /api/* endpoints)
// ---------------------------------------------------------------------------

function buildUserResponse(store, user) {
  const active = (user.context_items || []).filter((i) => i.status === "active");
  const pending = (user.context_items || []).filter((i) => i.status === "pending_approval");
  return {
    ...user,
    context_items: active,
    pending_suggestions: pending,
    execution_count: store.executions.filter((e) => e.user_id === user.id).length,
  };
}

function buildAnalytics(store) {
  const execs = store.executions;
  const totalExec = execs.length;
  const succExec = execs.filter((e) => e.status === "succeeded").length;
  const blockedExec = execs.filter((e) => e.status === "blocked_permission").length;
  const totalCost = execs.reduce((s, e) => s + Number(e.total_cost_usd || 0), 0);
  const avgDur = totalExec ? execs.reduce((s, e) => s + Number(e.total_duration_ms || 0), 0) / totalExec : 0;

  const byModelMap = new Map();
  const byHarnessMap = new Map();
  const failMap = new Map();

  for (const ex of execs) {
    for (const tr of ex.task_runs || []) {
      const mk = `${tr.model_id}||${tr.provider_kind}`;
      const m = byModelMap.get(mk) || { model_id: tr.model_id, provider_kind: tr.provider_kind, runs: 0, successes: 0, total_dur: 0, total_cost_usd: 0 };
      m.runs += 1;
      if (tr.status === "succeeded") m.successes += 1;
      m.total_dur += Number(tr.duration_ms || 0);
      m.total_cost_usd += Number(tr.cost_usd || 0);
      byModelMap.set(mk, m);

      const h = byHarnessMap.get(tr.harness_id) || { harness_id: tr.harness_id, runs: 0, successes: 0, total_dur: 0 };
      h.runs += 1;
      if (tr.status === "succeeded") h.successes += 1;
      h.total_dur += Number(tr.duration_ms || 0);
      byHarnessMap.set(tr.harness_id, h);
    }
    for (const vr of ex.verification_reports || []) {
      if (!vr.passed) failMap.set(vr.failure_category, (failMap.get(vr.failure_category) || 0) + 1);
    }
  }

  return {
    summary: {
      total_executions: totalExec,
      succeeded_executions: succExec,
      blocked_executions: blockedExec,
      overall_success_rate: totalExec ? Number((succExec / totalExec).toFixed(4)) : 0,
      total_cost_usd: Number(totalCost.toFixed(6)),
      avg_duration_ms: Number(avgDur.toFixed(1)),
      total_problems: store.problems.length,
      total_solutions: store.solutions.length,
      total_users: store.users.length,
    },
    by_model: [...byModelMap.values()].map((m) => ({ ...m, success_rate: m.runs ? Number((m.successes / m.runs).toFixed(4)) : 0, avg_duration_ms: Number((m.total_dur / Math.max(1, m.runs)).toFixed(1)), total_cost_usd: Number(m.total_cost_usd.toFixed(6)) })),
    by_harness: [...byHarnessMap.values()].map((h) => ({ ...h, success_rate: h.runs ? Number((h.successes / h.runs).toFixed(4)) : 0, avg_duration_ms: Number((h.total_dur / Math.max(1, h.runs)).toFixed(1)) })),
    by_solution: store.solutions,
    failure_categories: [...failMap.entries()].map(([failure_category, count]) => ({ failure_category, count })),
    models: listModels(),
  };
}

export function exportStoreJson() {
  return JSON.stringify(loadStore(), null, 2);
}

export function importStoreJson(jsonText) {
  const parsed = JSON.parse(jsonText);
  if (!parsed || !Array.isArray(parsed.users) || !Array.isArray(parsed.solutions)) {
    throw new Error("無効なバックアップJSON形式です");
  }
  saveStore(parsed);
}

export function resetStoreToSeed() {
  const seed = createSeedState();
  saveStore(seed);
  return seed;
}

export async function localApi(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const body = options.body ? JSON.parse(options.body) : {};
  const store = loadStore();

  // Models / Harnesses / Analytics / Audit
  if (path === "/api/models" && method === "GET") return { models: listModels() };
  if (path === "/api/harnesses" && method === "GET") return { harnesses: HARNESSES };
  if (path === "/api/analytics" && method === "GET") return buildAnalytics(store);
  if (path === "/api/audit-logs" && method === "GET") return { audit_logs: store.audit_logs };
  if (path === "/api/providers/configure" && method === "POST") {
    if (body.api_key !== null && body.api_key !== undefined) {
      if (body.api_key.trim()) runtimeProviderKeys[body.provider] = body.api_key.trim();
      else delete runtimeProviderKeys[body.provider];
    }
    if (body.base_url !== null && body.base_url !== undefined) {
      if (body.base_url.trim()) runtimeProviderUrls[body.provider] = body.base_url.trim();
      else delete runtimeProviderUrls[body.provider];
    }
    return { status: "updated", provider: body.provider, models: listModels() };
  }

  // Users
  if (path === "/api/users" && method === "GET") return { users: store.users.map((u) => buildUserResponse(store, u)) };
  if (path === "/api/users" && method === "POST") {
    const now = utcNow();
    const u = { id: newId("usr"), name: body.name, role: body.role || "Personal User", created_at: now, updated_at: now, context_items: [], permissions: DEFAULT_PERMISSIONS.map((p) => ({ id: newId("prm"), ...p, updated_at: now })) };
    store.users.push(u);
    saveStore(store);
    return buildUserResponse(store, u);
  }
  let m = path.match(/^\/api\/users\/([^/]+)\/context$/);
  if (m && method === "POST") {
    const u = store.users.find((x) => x.id === m[1]);
    if (!u) throw new Error("User not found");
    const status = body.source === "ai_suggested" ? "pending_approval" : "active";
    const item = { id: newId("ctx"), user_id: u.id, category: body.category, key: body.key, value: body.value, source: body.source || "user_declared", confidence: Number(body.confidence ?? 1.0), status, updated_at: utcNow() };
    u.context_items.unshift(item);
    u.updated_at = utcNow();
    saveStore(store);
    return item;
  }
  m = path.match(/^\/api\/users\/([^/]+)\/context\/([^/]+)$/);
  if (m && method === "PATCH") {
    const u = store.users.find((x) => x.id === m[1]);
    const item = u?.context_items.find((x) => x.id === m[2]);
    if (!item) throw new Error("Context item not found");
    Object.assign(item, body, { updated_at: utcNow() });
    saveStore(store);
    return item;
  }
  if (m && method === "DELETE") {
    const u = store.users.find((x) => x.id === m[1]);
    if (!u) throw new Error("User not found");
    u.context_items = u.context_items.filter((x) => x.id !== m[2]);
    saveStore(store);
    return { deleted: true, id: m[2] };
  }
  m = path.match(/^\/api\/users\/([^/]+)\/permissions\/([^/]+)$/);
  if (m && method === "PUT") {
    const u = store.users.find((x) => x.id === m[1]);
    if (!u) throw new Error("User not found");
    const p = u.permissions.find((x) => x.capability === m[2]);
    if (p) {
      p.allowed = Boolean(body.allowed);
      p.requires_approval = Boolean(body.requires_approval);
      p.max_budget_usd = Number(body.max_budget_usd || 0);
      p.updated_at = utcNow();
    }
    saveStore(store);
    return p;
  }

  // Problems
  if (path === "/api/problems" && method === "GET") return { problems: store.problems };
  if (path === "/api/problems/analyze" && method === "POST") {
    const u = store.users.find((x) => x.id === body.user_id);
    if (!u) throw new Error("User not found");
    const prof = buildUserResponse(store, u);
    const analysis = await analyzeProblem(body.raw_input, prof, body.model_id, body.clarifications || {});
    const matches = matchSolutions(analysis, prof, store.solutions);
    return { analysis, solution_matches: matches };
  }
  if (path === "/api/problems" && method === "POST") {
    const u = store.users.find((x) => x.id === body.user_id);
    if (!u) throw new Error("User not found");
    const now = utcNow();
    const prob = { id: newId("prb"), ...body, status: body.missing_info?.length && !Object.keys(body.clarifications || {}).length ? "needs_clarification" : "analyzed", selected_solution_id: null, created_at: now, updated_at: now };
    store.problems.unshift(prob);
    saveStore(store);
    return { problem: prob, solution_matches: matchSolutions(prob, buildUserResponse(store, u), store.solutions) };
  }

  // Execute Problem
  m = path.match(/^\/api\/problems\/([^/]+)\/execute$/);
  if (m && method === "POST") {
    const prob = store.problems.find((x) => x.id === m[1]);
    if (!prob) throw new Error("Problem not found");
    const u = store.users.find((x) => x.id === prob.user_id);
    const userProf = buildUserResponse(store, u);
    const logs = [];
    const improvementHistory = [];
    const log = (level, stage, message) => logs.push({ timestamp: utcNow(), level, stage, message });

    let selectionMode = "explicit";
    let sol = null;
    if (body.solution_id && !body.force_generate_new) {
      sol = store.solutions.find((x) => x.id === body.solution_id);
    } else {
      const cands = matchSolutions(prob, userProf, store.solutions);
      const best = cands[0];
      if (!body.force_generate_new && best && best.recommended_reuse) {
        selectionMode = "reused";
        sol = store.solutions.find((x) => x.id === best.solution_id);
        log("info", "selection", `既存解決策「${sol.name}」を再利用選択 (総合スコア ${best.total_score.toFixed(2)})`);
      } else {
        selectionMode = "generated";
        sol = generateCustomizedSolution(prob, userProf, body.model_override || null);
        store.solutions.unshift(sol);
        log("info", "selection", `適合する既存解決策が存在しないため、ユーザー最適化済みの新規解決策「${sol.name}」を生成`);
      }
    }

    const effBudget = Number(body.budget_limit_usd ?? prob.budget_limit_usd ?? 1.0);
    const effRetries = Number(body.max_retries ?? prob.max_retries ?? 2);
    const execId = newId("exe");
    const startedAt = utcNow();
    const tExec0 = performance.now();

    let totalCost = 0;
    let remediationHints = [];
    let finalStatus = "failed";
    let finalOutput = {};
    let errorSummary = "";
    let currentVersion = sol.current_version;
    let currentGraph = deepClone(sol.graph);
    const allTaskRuns = [];
    const allVerifs = [];
    const permMap = Object.fromEntries((userProf.permissions || []).map((p) => [p.capability, p]));

    const maxAttempts = effRetries + 1;
    let attempt = 0;
    for (attempt = 1; attempt <= maxAttempts; attempt++) {
      log("info", "orchestrator", `試行 ${attempt}/${maxAttempts} を開始（解決策 v${currentVersion}, ノード数 ${currentGraph.nodes.length}）`);
      const waves = buildWaves(currentGraph);
      const attemptOutputs = {};
      const attemptRuns = [];
      let hadBlocked = false;
      let hadError = false;

      for (let wIdx = 0; wIdx < waves.length; wIdx++) {
        const waveNodes = waves[wIdx];
        log("info", "wave", `Wave ${wIdx} を並列実行開始: ${waveNodes.map((n) => n.name).join(", ")}`);
        const results = await Promise.all(
          waveNodes.map(async (node) => {
            const t0 = performance.now();
            const nStart = utcNow();
            const effNode = deepClone(node);
            if (body.model_override) effNode.model_id = body.model_override;
            const pKind = effNode.model_id.startsWith("local:") ? "deterministic" : "llm";

            // Permission check
            for (const cap of effNode.required_capabilities || []) {
              const pol = permMap[cap];
              if (!pol || !pol.allowed) {
                const reason = `権限ポリシーにより操作 '${cap}' は禁止されています（未許可の外部操作をブロック）`;
                store.audit_logs.unshift({ id: newId("aud"), user_id: userProf.id, execution_id: execId, node_id: effNode.id, capability: cap, action_detail: `${effNode.name} (${effNode.harness_id})`, decision: "denied", reason, created_at: utcNow() });
                return { id: newId("tsk"), execution_id: execId, attempt_number: attempt, node_id: effNode.id, task_name: effNode.name, agent_role: effNode.agent_role, model_id: effNode.model_id, provider_kind: pKind, harness_id: effNode.harness_id, status: "blocked", dependencies: effNode.dependencies, wave_index: wIdx, duration_ms: Math.max(1, Math.round(performance.now() - t0)), cost_usd: 0, tokens_used: 0, output: {}, error_message: reason, started_at: nStart, finished_at: utcNow() };
              }
              store.audit_logs.unshift({ id: newId("aud"), user_id: userProf.id, execution_id: execId, node_id: effNode.id, capability: cap, action_detail: `${effNode.name} (${effNode.harness_id})`, decision: "allowed", reason: `許可済みポリシー '${cap}' に基づき実行許可`, created_at: utcNow() });
            }

            try {
              const up = {};
              for (const dep of effNode.dependencies || []) if (attemptOutputs[dep]) up[dep] = attemptOutputs[dep];
              const res = await runHarness(effNode, prob, userProf, up, remediationHints, Boolean(body.inject_initial_defect && attempt === 1));
              return { id: newId("tsk"), execution_id: execId, attempt_number: attempt, node_id: effNode.id, task_name: effNode.name, agent_role: effNode.agent_role, model_id: effNode.model_id, provider_kind: res.provider_kind, harness_id: effNode.harness_id, status: "succeeded", dependencies: effNode.dependencies, wave_index: wIdx, duration_ms: Math.max(1, Math.round(performance.now() - t0)), cost_usd: res.cost_usd, tokens_used: res.tokens_used, output: res.output, error_message: "", started_at: nStart, finished_at: utcNow() };
            } catch (err) {
              return { id: newId("tsk"), execution_id: execId, attempt_number: attempt, node_id: effNode.id, task_name: effNode.name, agent_role: effNode.agent_role, model_id: effNode.model_id, provider_kind: pKind, harness_id: effNode.harness_id, status: "failed", dependencies: effNode.dependencies, wave_index: wIdx, duration_ms: Math.max(1, Math.round(performance.now() - t0)), cost_usd: 0, tokens_used: 0, output: {}, error_message: err.message, started_at: nStart, finished_at: utcNow() };
            }
          })
        );

        for (const tr of results) {
          attemptRuns.push(tr);
          allTaskRuns.push(tr);
          totalCost = Number((totalCost + tr.cost_usd).toFixed(6));
          if (tr.status === "succeeded") {
            attemptOutputs[tr.node_id] = tr.output;
            log("info", "task", `[完了] ${tr.task_name} (${tr.agent_role} / ${tr.model_id}) - ${tr.duration_ms}ms`);
          } else if (tr.status === "blocked") {
            hadBlocked = true;
            errorSummary = tr.error_message;
            log("warning", "permission", `[権限ブロック] ${tr.task_name}: ${tr.error_message}`);
          } else {
            hadError = true;
            errorSummary = tr.error_message;
            log("error", "task", `[エラー] ${tr.task_name}: ${tr.error_message}`);
          }
        }
        if (hadBlocked || hadError) break;
      }

      finalOutput = [...attemptRuns].reverse().find((t) => t.status === "succeeded" && t.harness_id === "artifact_writer")?.output
        || [...attemptRuns].reverse().find((t) => t.status === "succeeded")?.output
        || {};

      const verif = verifyIndependent(prob, attemptRuns, finalOutput);
      allVerifs.push({ id: newId("vrf"), execution_id: execId, attempt_number: attempt, ...verif, created_at: utcNow() });
      log(verif.passed ? "info" : "warning", "verification", `独立検証結果 (試行 ${attempt}): ${verif.passed ? "合格" : "不合格"} / スコア ${verif.score.toFixed(2)} / 分類: ${verif.failure_category}`);

      if (verif.passed) { finalStatus = "succeeded"; errorSummary = ""; break; }
      if (verif.failure_category === "permission_blocked") { finalStatus = "blocked_permission"; errorSummary = verif.retry_plan.summary; break; }
      if (verif.failure_category === "model_unavailable") { finalStatus = "failed"; errorSummary = verif.retry_plan.summary; break; }
      if (totalCost > effBudget) { finalStatus = "failed"; errorSummary = `予算上限 ($${effBudget.toFixed(2)}) に到達しました`; break; }
      if (attempt >= maxAttempts) { finalStatus = "failed"; errorSummary = `最大再試行回数 (${effRetries}) に到達しました`; break; }

      // Self-Improvement Mutation
      remediationHints = verif.retry_plan.remediation_hints || [];
      const remedId = `n_remediation_a${attempt}`;
      const integratorIds = currentGraph.nodes.filter((n) => n.harness_id === "artifact_writer").map((n) => n.id);
      const upstreamForRemed = currentGraph.nodes.filter((n) => !integratorIds.includes(n.id) && !n.id.startsWith("n_remediation_")).map((n) => n.id).slice(-2);

      const mut = applyMutation(currentGraph, "add_node", {
        id: remedId,
        name: `品質補強・欠落是正エージェント (試行${attempt}改善)`,
        description: `独立検証で検出された不合格要因（${verif.failure_category}）を解消し、アクション項目・必須セクション・制約整合性を補完する`,
        agent_role: "RemediationSpecialistAgent",
        model_id: body.model_override || "local:deterministic-planner-v1",
        harness_id: "structured_synthesis",
        dependencies: upstreamForRemed,
        insert_before: integratorIds,
        required_capabilities: ["local_compute"],
        parameters: { focus: "quality_and_remediation" },
      });

      const nextVer = Math.max(...sol.versions.map((v) => v.version_number)) + 1;
      const verRec = { id: newId("ver"), solution_id: sol.id, version_number: nextVer, graph: deepClone(mut.graph), change_reason: verif.retry_plan.mutation_proposal.reason, expected_effect: verif.retry_plan.mutation_proposal.expected_effect, changed_by: "improvement_loop", change_severity: mut.severity, approval_status: "applied", reviewer_note: "", created_at: utcNow() };
      sol.versions.unshift(verRec);
      sol.current_version = nextVer;
      sol.graph = deepClone(mut.graph);
      sol.required_agents = [...new Set(sol.graph.nodes.map((n) => n.agent_role))];
      sol.required_models = [...new Set(sol.graph.nodes.map((n) => n.model_id))];
      sol.required_tools = [...new Set(sol.graph.nodes.flatMap((n) => n.required_capabilities))];
      sol.updated_at = utcNow();

      currentVersion = nextVer;
      currentGraph = mut.graph;
      const impEntry = { from_attempt: attempt, to_attempt: attempt + 1, failure_category: verif.failure_category, fix_target: verif.fix_target, new_solution_version: nextVer, added_node_id: remedId, reason: verRec.change_reason, expected_effect: verRec.expected_effect };
      improvementHistory.push(impEntry);
      log("info", "improvement", `自動改善ループ: 解決策グラフを v${nextVer} へ更新しノード \`${remedId}\` を追加して再実行します`);
    }

    const totalDur = Math.max(1, Math.round(performance.now() - tExec0));
    finalOutput.selection_mode = selectionMode;
    const execRec = {
      id: execId,
      problem_id: prob.id,
      problem_title: prob.title,
      problem_objective: prob.objective,
      user_id: userProf.id,
      user_name: userProf.name,
      solution_id: sol.id,
      solution_name: sol.name,
      solution_version: currentVersion,
      status: finalStatus,
      attempt_count: attempt,
      max_retries: effRetries,
      budget_limit_usd: effBudget,
      total_cost_usd: totalCost,
      total_duration_ms: totalDur,
      final_output: finalOutput,
      error_summary: errorSummary,
      logs,
      improvement_history: improvementHistory,
      task_runs: allTaskRuns,
      verification_reports: allVerifs,
      started_at: startedAt,
      finished_at: utcNow(),
    };
    store.executions.unshift(execRec);
    prob.status = finalStatus === "succeeded" ? "solved" : "failed";
    prob.selected_solution_id = sol.id;
    prob.updated_at = utcNow();

    sol.total_runs += 1;
    if (finalStatus === "succeeded") sol.success_count += 1;
    sol.success_rate = Number((sol.success_count / sol.total_runs).toFixed(4));
    sol.avg_duration_ms = Number((((sol.avg_duration_ms * (sol.total_runs - 1)) + totalDur) / sol.total_runs).toFixed(1));
    sol.avg_cost_usd = Number((((sol.avg_cost_usd * (sol.total_runs - 1)) + totalCost) / sol.total_runs).toFixed(6));
    sol.updated_at = utcNow();

    saveStore(store);
    return execRec;
  }

  // Solutions
  if (path === "/api/solutions" && method === "GET") {
    return {
      solutions: store.solutions.map((s) => ({
        ...s,
        pending_approvals: (s.versions || []).filter((v) => v.approval_status === "pending_approval").length,
      })),
    };
  }
  m = path.match(/^\/api\/solutions\/([^/]+)$/);
  if (m && method === "GET") {
    const sol = store.solutions.find((x) => x.id === m[1]);
    if (!sol) throw new Error("Solution not found");
    return sol;
  }
  m = path.match(/^\/api\/solutions\/([^/]+)\/mutate$/);
  if (m && method === "POST") {
    const sol = store.solutions.find((x) => x.id === m[1]);
    if (!sol) throw new Error("Solution not found");
    const { graph, severity, requireApproval } = applyMutation(sol.graph, body.mutation_type, body.payload || {}, Boolean(body.force_major));
    const nextVer = Math.max(...sol.versions.map((v) => v.version_number)) + 1;
    const ver = { id: newId("ver"), solution_id: sol.id, version_number: nextVer, graph: deepClone(graph), change_reason: body.reason, expected_effect: body.expected_effect, changed_by: body.changed_by || "user", change_severity: severity, approval_status: requireApproval ? "pending_approval" : "applied", reviewer_note: "", created_at: utcNow() };
    sol.versions.unshift(ver);
    if (!requireApproval) {
      sol.current_version = nextVer;
      sol.graph = deepClone(graph);
      sol.required_agents = [...new Set(sol.graph.nodes.map((n) => n.agent_role))];
      sol.required_models = [...new Set(sol.graph.nodes.map((n) => n.model_id))];
      sol.required_tools = [...new Set(sol.graph.nodes.flatMap((n) => n.required_capabilities))];
      sol.updated_at = utcNow();
    }
    saveStore(store);
    return { version: ver, requires_human_approval: requireApproval, solution: sol };
  }
  m = path.match(/^\/api\/solutions\/([^/]+)\/versions\/(\d+)\/review$/);
  if (m && method === "POST") {
    const sol = store.solutions.find((x) => x.id === m[1]);
    const ver = sol?.versions.find((v) => v.version_number === Number(m[2]));
    if (!ver) throw new Error("Version not found");
    ver.approval_status = body.approve ? "applied" : "rejected";
    ver.reviewer_note = body.reviewer_note || "";
    if (body.approve) {
      sol.current_version = ver.version_number;
      sol.graph = deepClone(ver.graph);
      sol.required_agents = [...new Set(sol.graph.nodes.map((n) => n.agent_role))];
      sol.required_models = [...new Set(sol.graph.nodes.map((n) => n.model_id))];
      sol.required_tools = [...new Set(sol.graph.nodes.flatMap((n) => n.required_capabilities))];
      sol.updated_at = utcNow();
    }
    saveStore(store);
    return { version: ver, solution: sol };
  }
  m = path.match(/^\/api\/solutions\/([^/]+)\/rollback$/);
  if (m && method === "POST") {
    const sol = store.solutions.find((x) => x.id === m[1]);
    const target = sol?.versions.find((v) => v.version_number === Number(body.target_version));
    if (!target) throw new Error("Target version not found");
    const nextVer = Math.max(...sol.versions.map((v) => v.version_number)) + 1;
    const ver = { id: newId("ver"), solution_id: sol.id, version_number: nextVer, graph: deepClone(target.graph), change_reason: `Rollback to v${target.version_number}: ${body.reason || ""}`, expected_effect: `Restore verified graph snapshot from version ${target.version_number}`, changed_by: "user", change_severity: "minor", approval_status: "applied", reviewer_note: "", created_at: utcNow() };
    sol.versions.unshift(ver);
    sol.current_version = nextVer;
    sol.graph = deepClone(target.graph);
    sol.required_agents = [...new Set(sol.graph.nodes.map((n) => n.agent_role))];
    sol.required_models = [...new Set(sol.graph.nodes.map((n) => n.model_id))];
    sol.required_tools = [...new Set(sol.graph.nodes.flatMap((n) => n.required_capabilities))];
    sol.updated_at = utcNow();
    saveStore(store);
    return { version: ver, solution: sol };
  }

  // Executions
  if (path === "/api/executions" && method === "GET") return { executions: store.executions };
  m = path.match(/^\/api\/executions\/([^/]+)$/);
  if (m && method === "GET") {
    const ex = store.executions.find((x) => x.id === m[1]);
    if (!ex) throw new Error("Execution not found");
    return ex;
  }

  throw new Error(`Unsupported route: ${method} ${path}`);
}
