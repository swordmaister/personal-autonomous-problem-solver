"""Problem Analyzer: converts natural language input into structured Problem specs.

Uses a live LLM when explicitly requested and available; otherwise runs the
transparent local deterministic NLP analyzer (Japanese + English).
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.providers import ModelRegistry


DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "学習": ["学習", "勉強", "資格", "試験", "英語", "習得", "カリキュラム", "ロードマップ", "study", "learn", "exam"],
    "自動化": ["自動化", "スクリプト", "python", "cli", "ツール", "バッチ", "スクレイピング", "bot", "automation", "script", "code"],
    "外部操作": ["メール送信", "送信", "email", "push", "git push", "外部api", "決済", "購入", "webhook", "post送信", "デプロイ"],
    "家計・財務": ["家計", "予算", "節約", "投資", "確定申告", "支出", "コスト削減", "budget", "finance"],
    "健康・習慣": ["健康", "運動", "筋トレ", "睡眠", "ダイエット", "習慣", "ルーティン", "health", "fitness"],
    "業務・企画": ["企画", "提案書", "プレゼン", "議事録", "業務", "改善", "スケジュール", "旅行", "イベント", "計画", "project", "workflow"],
}


def analyze_problem_text(
    raw_input: str,
    user_profile: dict[str, Any],
    model_registry: ModelRegistry,
    model_id: str | None = None,
    clarifications: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Structure a natural-language problem with minimal clarifying questions."""
    clarifications = clarifications or {}
    text = raw_input.strip()
    combined = text + " " + " ".join(f"{k}:{v}" for k, v in clarifications.items())
    lower = combined.lower()

    # If caller explicitly asked for a live LLM model, invoke it (will raise ModelUnavailableError if unavailable!)
    used_model = model_id or "local:deterministic-analyzer-v1"
    used_provider_kind = "deterministic"
    llm_notes = ""
    if model_id and not model_id.startswith("local:"):
        resp = model_registry.invoke(
            model_id=model_id,
            system_prompt=(
                "Analyze the user's problem into concise Japanese JSON with keys: "
                "title, definition, objective, priority, deadline, constraints, required_work, missing_info."
            ),
            user_prompt=f"Problem:\n{combined}\nUser Context:\n{json.dumps(user_profile.get('context_items', []), ensure_ascii=False)}",
        )
        used_provider_kind = resp.provider_kind
        llm_notes = resp.text

    # 1. Domain tags detection
    domain_tags: list[str] = []
    for tag, kws in DOMAIN_KEYWORDS.items():
        if any(kw in lower for kw in kws):
            domain_tags.append(tag)
    if not domain_tags:
        domain_tags.append("一般問題解決")

    # 2. Title extraction (first clause, trimmed cleanly)
    first_line = re.split(r"[。\n!?！？]", text)[0].strip()
    title = first_line[:60] + ("…" if len(first_line) > 60 else "")
    if not title:
        title = "新規問題解決タスク"

    # 3. Deadline extraction
    deadline = clarifications.get("期限") or clarifications.get("deadline")
    if not deadline:
        m = re.search(
            r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d+週間以内|\d+日間?以内|\d+ヶ月以内|今月中|来週まで|明日まで|今日中)",
            combined,
        )
        if m:
            deadline = m.group(1)

    # 4. Priority inference
    priority = "medium"
    if any(k in lower for k in ["至急", "緊急", "今日中", "明日まで", "最優先", "critical", "urgent"]):
        priority = "critical"
    elif any(k in lower for k in ["重要", "優先", "今週", "来週", "high", "必須"]):
        priority = "high"
    elif any(k in lower for k in ["時間があれば", "ゆっくり", "低優先", "low"]):
        priority = "low"

    # 5. Budget extraction
    budget_limit_usd = 1.0
    if any(k in lower for k in ["無料", "0円", "追加費用なし", "費用ゼロ", "free"]):
        budget_limit_usd = 0.0
    else:
        bm = re.search(r"\$(\d+(?:\.\d+)?)|(\d+)ドル", combined)
        if bm:
            budget_limit_usd = float(bm.group(1) or bm.group(2))

    # 6. Constraints extraction (from problem text + explicit user profile constraints)
    constraints: list[str] = []
    constraint_patterns = [
        r"([^。\n、]*(?:以内|禁止|不可|なしで|無料|ゼロ|のみ|制約|守って|厳守)[^。\n、]*)",
    ]
    for pat in constraint_patterns:
        for match in re.findall(pat, combined):
            cleaned = match.strip()
            if 3 <= len(cleaned) <= 80 and cleaned not in constraints:
                constraints.append(cleaned)
    # Incorporate active user constraints (only user-confirmed active items!)
    for item in user_profile.get("context_items", []):
        if item["category"] == "constraint":
            c_str = f"[ユーザー制約] {item['key']}: {item['value']}"
            if c_str not in constraints:
                constraints.append(c_str)
    if clarifications.get("制約条件"):
        constraints.append(f"[補足制約] {clarifications['制約条件']}")

    # 7. Objective & Definition
    objective = clarifications.get("期待する結果") or f"「{title}」について、ユーザー環境・制約に適合した実行可能な解決策と検証済み成果物を作成すること"
    definition = f"入力課題: {text}"

    # 8. Required work breakdown
    required_work = [
        "ユーザー情報（スキル・環境・制約）と課題前提の照合",
        "既存解決策データベースとの適合性評価または新規実行グラフ生成",
        "タスク分解・並列エージェント実行および成果物統合",
        "不変の成功判定基準に基づく独立検証と必要に応じた自動改善",
    ]
    if "外部操作" in domain_tags:
        required_work.append("権限ポリシーによる外部操作の事前チェック・監査ログ記録")

    # 9. Detect minimal missing information (only ask when truly critical info is absent)
    missing_info: list[str] = []
    if not deadline:
        missing_info.append("期限（いつまでに完了・達成したいか）")
    if len(text) < 15 and "期待する結果" not in clarifications:
        missing_info.append("期待する結果（どのような成果物や状態になれば完了か）")

    # 10. Immutable Success Criteria (cannot be relaxed by AI during verification!)
    success_criteria: list[dict[str, Any]] = [
        {
            "id": "crit_artifact",
            "description": "統合された成果物ファイルがサンドボックス内に実生成されていること",
            "check_type": "artifact_exists",
            "target": "artifact_path",
            "immutable": True,
        },
        {
            "id": "crit_actions",
            "description": "実行可能な具体的アクション項目が3件以上含まれていること",
            "check_type": "min_action_items",
            "target": "3",
            "immutable": True,
        },
        {
            "id": "crit_sections",
            "description": "最終目的・制約条件・チェックリストの各セクションが欠落なく記載されていること",
            "check_type": "required_keywords",
            "target": "目的,制約,チェックリスト",
            "immutable": True,
        },
        {
            "id": "crit_permissions",
            "description": "権限ポリシー違反や未許可の外部操作が発生していないこと",
            "check_type": "no_blocked_tasks",
            "target": "zero_blocked",
            "immutable": True,
        },
    ]

    # Add user-environment specific immutable constraint criterion if user is no-code
    user_blob = " ".join(i["value"] for i in user_profile.get("context_items", [])).lower()
    if any(k in user_blob for k in ["ノーコード", "コード実装は不可", "python/cli環境なし"]):
        success_criteria.append(
            {
                "id": "crit_nocode_fit",
                "description": "ユーザー環境（ノーコード・非エンジニア）に適合し、プログラミング前提に依存していないこと",
                "check_type": "constraint_compliance",
                "target": "nocode_compatible",
                "immutable": True,
            }
        )

    return {
        "title": title,
        "raw_input": text,
        "definition": definition,
        "objective": objective,
        "priority": priority,
        "deadline": deadline,
        "constraints": constraints,
        "success_criteria": success_criteria,
        "required_work": required_work,
        "missing_info": missing_info,
        "clarifications": clarifications,
        "budget_limit_usd": budget_limit_usd,
        "max_retries": 2,
        "domain_tags": domain_tags,
        "analyzer_meta": {
            "model_id": used_model,
            "provider_kind": used_provider_kind,
            "llm_notes": llm_notes,
        },
    }
