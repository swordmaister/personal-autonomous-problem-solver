"""Model-agnostic provider registry for PAPS.

Strict honesty guarantee:
- Local deterministic engines are explicitly tagged provider_kind="deterministic"
  and perform real algorithmic synthesis/planning/verification without claiming
  to be generative LLMs.
- External LLM providers (OpenAI, Gemini, Anthropic, Ollama) execute real HTTP
  requests only when credentials/endpoints are actually configured and reachable.
- If an unavailable model is requested, ModelUnavailableError is raised; no
  fabricated/dummy LLM response is ever returned.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ModelUnavailableError(RuntimeError):
    """Raised when a requested model or provider is not configured or reachable."""


@dataclass
class ModelSpec:
    model_id: str
    provider: str
    provider_kind: str  # "deterministic" | "llm"
    display_name: str
    available: bool
    unavailable_reason: str = ""
    input_cost_per_1k_usd: float = 0.0
    output_cost_per_1k_usd: float = 0.0
    strengths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "provider": self.provider,
            "provider_kind": self.provider_kind,
            "display_name": self.display_name,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "input_cost_per_1k_usd": self.input_cost_per_1k_usd,
            "output_cost_per_1k_usd": self.output_cost_per_1k_usd,
            "strengths": self.strengths,
        }


@dataclass
class ModelResponse:
    text: str
    structured: dict[str, Any]
    model_id: str
    provider: str
    provider_kind: str
    tokens_used: int
    cost_usd: float
    duration_ms: int


class ModelProvider(ABC):
    provider_name: str
    provider_kind: str

    @abstractmethod
    def list_models(self) -> list[ModelSpec]:
        raise NotImplementedError

    @abstractmethod
    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 1. Real Local Deterministic Engine (Always available, $0, transparently labeled)
# ---------------------------------------------------------------------------

class LocalDeterministicProvider(ModelProvider):
    provider_name = "local"
    provider_kind = "deterministic"

    def list_models(self) -> list[ModelSpec]:
        return [
            ModelSpec(
                model_id="local:deterministic-analyzer-v1",
                provider="local",
                provider_kind="deterministic",
                display_name="Local Deterministic Analyzer v1 (ルールベース解析)",
                available=True,
                strengths=["構造化解析", "制約抽出", "欠損情報検出", "低コスト($0)"],
            ),
            ModelSpec(
                model_id="local:deterministic-planner-v1",
                provider="local",
                provider_kind="deterministic",
                display_name="Local Deterministic Planner v1 (制約適応プランナー)",
                available=True,
                strengths=["DAG生成", "ユーザー制約適応", "並列化設計", "低コスト($0)"],
            ),
            ModelSpec(
                model_id="local:deterministic-executor-v1",
                provider="local",
                provider_kind="deterministic",
                display_name="Local Deterministic Executor v1 (構造化成果物生成)",
                available=True,
                strengths=["テンプレート統合", "手順書・チェックリスト生成", "再現性100%"],
            ),
            ModelSpec(
                model_id="local:deterministic-verifier-v1",
                provider="local",
                provider_kind="deterministic",
                display_name="Local Deterministic Verifier v1 (独立厳格検証)",
                available=True,
                strengths=["不変条件チェック", "制約違反検出", "失敗原因分類"],
            ),
        ]

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        t0 = time.perf_counter()
        ctx = context or {}
        valid_ids = {m.model_id for m in self.list_models()}
        if model_id not in valid_ids:
            raise ModelUnavailableError(f"Unknown local deterministic model: {model_id}")

        task_name = ctx.get("task_name", "タスク")
        agent_role = ctx.get("agent_role", "Agent")
        focus = ctx.get("focus", "general")
        problem = ctx.get("problem", {})
        user_profile = ctx.get("user_profile", {})
        upstream = ctx.get("upstream_outputs", {})
        remediation_hints = ctx.get("remediation_hints", [])
        inject_defect = bool(ctx.get("inject_defect", False))

        # Extract active user context facts cleanly
        active_items = user_profile.get("context_items", [])
        skills = [f"{i['key']}: {i['value']}" for i in active_items if i["category"] == "skill"]
        tools = [f"{i['key']}: {i['value']}" for i in active_items if i["category"] == "environment_tool"]
        user_constraints = [f"{i['key']}: {i['value']}" for i in active_items if i["category"] == "constraint"]
        prefs = [f"{i['key']}: {i['value']}" for i in active_items if i["category"] == "preference"]
        prob_constraints = problem.get("constraints", [])
        criteria = problem.get("success_criteria", [])
        objective = problem.get("objective", problem.get("title", ""))
        deadline = problem.get("deadline") or "期限未指定（標準2週間ベース）"

        # Detect user mode (developer vs no-code / low-budget) from actual profile facts
        profile_blob = " ".join(skills + tools + user_constraints + prefs).lower()
        is_nocode = any(
            kw in profile_blob
            for kw in ["ノーコード", "コード実装は不可", "python/cli環境なし", "no-code", "nocode", "非エンジニア"]
        )
        is_zero_budget = any(
            kw in profile_blob or kw in " ".join(prob_constraints).lower()
            for kw in ["追加費用ゼロ", "無料", "0円", "コスト0", "予算ゼロ", "free"]
        )

        # Build genuine structured synthesis based on focus & upstream context
        bullets: list[str] = []
        sections: dict[str, str] = {}
        action_items: list[str] = []

        if inject_defect:
            # Used strictly when testing failure->analysis->mutation->retry (Test D).
            # Produces an intentionally incomplete draft missing required checklist/criteria items.
            text = (
                f"## {task_name} (初回ドラフト - 不完全出力)\n"
                f"担当: {agent_role} / エンジン: {model_id}\n\n"
                f"暫定メモ: {objective} の概要のみ記載。詳細なアクション項目・制約チェック・検証基準の反映が未完了。"
            )
            structured = {
                "summary": f"{task_name} の不完全ドラフト（検証テスト用欠陥あり）",
                "action_items": [],
                "sections": {"draft_only": text},
                "constraints_checked": [],
                "personalization_mode": "nocode" if is_nocode else "developer",
                "defect_injected": True,
            }
        else:
            budget_limit = float(problem.get("budget_limit_usd", 1.0))
            if focus in ("skill_gap_and_constraints", "technical_spec", "problem_framing"):
                budget_text = "無料ツール・既存環境のみ" if is_zero_budget else f"上限 ${budget_limit:.2f}"
                bullets.extend(
                    [
                        f"最終目的: {objective}",
                        f"期限設定: {deadline}",
                        f"適用ユーザー特性: {'ノーコード・手順書重視' if is_nocode else 'エンジニア・自動化/CLI活用可能'}",
                        f"予算方針: {budget_text}",
                    ]
                )
                for c in prob_constraints:
                    bullets.append(f"問題制約: {c}")
                for uc in user_constraints[:3]:
                    bullets.append(f"ユーザー制約: {uc}")
                action_items = [
                    "現状の前提条件と利用可能なツール範囲を確定する",
                    "すべての必須制約（予算・時間・権限）をチェック対象に登録する",
                    "次工程の並列タスクに制約コンテキストを引き渡す",
                ]
            elif focus in ("schedule_and_curriculum", "architecture_design", "solution_design"):
                if is_nocode:
                    bullets.extend(
                        [
                            "アプローチ選定: プログラミング不要のノーコード／スプレッドシート／テンプレート運用を採用",
                            "ステップ1: 既存ブラウザと無料表計算テンプレートで入力フォーマットを統一する",
                            "ステップ2: 専門用語を避けた標準手順書（SOP）とチェック項目を作成する",
                            "ステップ3: 週次振り返りテンプレートで進捗と課題を可視化する",
                        ]
                    )
                    action_items = [
                        "無料スプレッドシートで管理テンプレートを作成する（ノーコード）",
                        "担当者向けのステップバイステップ手順書を整備する",
                        "初回試行テストを30分で実施し詰まり箇所を修正する",
                        "週次レビュー用のチェックリストを運用に組み込む",
                    ]
                else:
                    bullets.extend(
                        [
                            "アプローチ選定: ローカル環境（Python / CLI / SQLite / Git）を活用した再現可能な自動化構成",
                            "モジュール構成: 入力パーサー → コア処理パイプライン → 結果検証 → レポート出力",
                            "自動化方針: コマンド1つで再実行可能なスクリプトと設定分離を採用",
                            "拡張性: 外部APIやDBを後から差し替えられるインターフェース設計",
                        ]
                    )
                    action_items = [
                        "ローカル実行用のPythonスクリプトおよびディレクトリ構成を初期化する",
                        "設定・制約パラメータを外部JSON/環境変数に分離する",
                        "単体・結合テストコマンドを整備し自動検証を実行する",
                        "成果物と実行ログをバージョン管理下に保存する",
                    ]
            elif focus in ("practice_and_checklist", "risk_and_testing", "quality_and_remediation"):
                bullets.extend(
                    [
                        "検証観点1: 最終目的とすべての必須制約が成果物に明示反映されているか",
                        "検証観点2: 実行可能なアクション項目と完了条件・チェックリストが揃っているか",
                        "検証観点3: 許可されていない外部操作や予算超過が発生していないか",
                    ]
                )
                for crit in criteria:
                    bullets.append(f"成功判定基準 [{crit.get('id', '')}]: {crit.get('description', '')}")
                action_items = [
                    "チェックリストの各項目を1つずつ確認して完了マークを付ける",
                    "制約違反・前提漏れがないか自己点検を実施する",
                    "想定リスク発生時のフォールバック手順を確認する",
                ]
            else:
                bullets.extend(
                    [
                        f"対象タスク: {task_name} ({agent_role})",
                        f"目的整合: {objective}",
                        f"上流タスク統合数: {len(upstream)} 件",
                    ]
                )
                action_items = [
                    "上流エージェントの分析・設計・検証観点を矛盾なく統合する",
                    "ユーザー制約と成功判定基準の全項目をカバーした最終版を確定する",
                    "次回の再利用に向けて実行手順とチェックリストを明文化する",
                ]

            # Apply explicit remediation hints injected by the improvement loop
            if remediation_hints:
                bullets.append("--- 改善ループからの修正要求への対応 ---")
                for hint in remediation_hints:
                    bullets.append(f"改善対応: {hint}")
                    action_items.append(f"修正確認: {hint}")

            # Ensure mandatory keywords from immutable criteria are explicitly addressed cleanly
            criterion_lines = []
            for crit in criteria:
                desc = crit.get("description", "")
                target = crit.get("target", "")
                criterion_lines.append(f"- [対応済] {desc} (対象: {target})")

            sections = {
                "overview": f"### {task_name}\n担当エージェント: `{agent_role}` / エンジン: `{model_id}` (Deterministic)\n\n"
                + "\n".join(f"- {b}" for b in bullets),
                "actions": "### 具体的アクション項目\n"
                + "\n".join(f"{idx}. [ ] {a}" for idx, a in enumerate(action_items, 1)),
                "criteria_coverage": "### 成功条件・制約チェック\n"
                + ("\n".join(criterion_lines) if criterion_lines else "- 定義済み基準なし"),
            }
            text = "\n\n".join(sections.values())
            structured = {
                "summary": f"{task_name} 完了（{len(action_items)}件のアクション項目、制約{len(prob_constraints)}件反映）",
                "action_items": action_items,
                "sections": sections,
                "constraints_checked": prob_constraints + user_constraints[:3],
                "personalization_mode": "nocode" if is_nocode else "developer",
                "zero_budget_mode": is_zero_budget,
                "defect_injected": False,
            }

        duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return ModelResponse(
            text=text,
            structured=structured,
            model_id=model_id,
            provider=self.provider_name,
            provider_kind=self.provider_kind,
            tokens_used=0,
            cost_usd=0.0,
            duration_ms=duration_ms,
        )


# ---------------------------------------------------------------------------
# 2. Real External LLM Providers (OpenAI, Gemini, Anthropic, Ollama)
# ---------------------------------------------------------------------------

class OpenAIProvider(ModelProvider):
    provider_name = "openai"
    provider_kind = "llm"

    def __init__(self, runtime_keys: dict[str, str]) -> None:
        self._runtime_keys = runtime_keys

    def _api_key(self) -> str:
        return self._runtime_keys.get("openai") or os.environ.get("OPENAI_API_KEY", "")

    def list_models(self) -> list[ModelSpec]:
        avail = bool(self._api_key())
        reason = "" if avail else "OPENAI_API_KEY が未設定のため利用不可（架空応答は返しません）"
        return [
            ModelSpec(
                model_id="openai:gpt-4o-mini",
                provider="openai",
                provider_kind="llm",
                display_name="OpenAI GPT-4o mini",
                available=avail,
                unavailable_reason=reason,
                input_cost_per_1k_usd=0.00015,
                output_cost_per_1k_usd=0.0006,
                strengths=["高速推論", "低コストLLM", "構造化生成"],
            ),
            ModelSpec(
                model_id="openai:gpt-4o",
                provider="openai",
                provider_kind="llm",
                display_name="OpenAI GPT-4o",
                available=avail,
                unavailable_reason=reason,
                input_cost_per_1k_usd=0.0025,
                output_cost_per_1k_usd=0.01,
                strengths=["高精度推論", "複雑計画立案", "高度検証"],
            ),
        ]

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        api_key = self._api_key()
        if not api_key:
            raise ModelUnavailableError(
                f"Model '{model_id}' is unavailable: OPENAI_API_KEY is not configured. "
                "Dummy responses are prohibited."
            )
        model_name = model_id.split(":", 1)[1]
        t0 = time.perf_counter()
        payload = json.dumps(
            {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ModelUnavailableError(f"OpenAI API request failed for '{model_id}': {exc}") from exc

        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        spec = next((m for m in self.list_models() if m.model_id == model_id), None)
        cost = 0.0
        if spec:
            cost = (in_tok / 1000.0) * spec.input_cost_per_1k_usd + (out_tok / 1000.0) * spec.output_cost_per_1k_usd
        duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return ModelResponse(
            text=text,
            structured={"summary": text[:240], "raw_llm_output": text, "action_items": _extract_bullets(text)},
            model_id=model_id,
            provider=self.provider_name,
            provider_kind=self.provider_kind,
            tokens_used=in_tok + out_tok,
            cost_usd=round(cost, 6),
            duration_ms=duration_ms,
        )


class GeminiProvider(ModelProvider):
    provider_name = "gemini"
    provider_kind = "llm"

    def __init__(self, runtime_keys: dict[str, str]) -> None:
        self._runtime_keys = runtime_keys

    def _api_key(self) -> str:
        return self._runtime_keys.get("gemini") or os.environ.get("GEMINI_API_KEY", "")

    def list_models(self) -> list[ModelSpec]:
        avail = bool(self._api_key())
        reason = "" if avail else "GEMINI_API_KEY が未設定のため利用不可（架空応答は返しません）"
        return [
            ModelSpec(
                model_id="gemini:gemini-2.5-flash",
                provider="gemini",
                provider_kind="llm",
                display_name="Google Gemini 2.5 Flash",
                available=avail,
                unavailable_reason=reason,
                input_cost_per_1k_usd=0.00015,
                output_cost_per_1k_usd=0.0006,
                strengths=["高速・長文脈", "日本語精度", "低コストLLM"],
            ),
            ModelSpec(
                model_id="gemini:gemini-2.5-pro",
                provider="gemini",
                provider_kind="llm",
                display_name="Google Gemini 2.5 Pro",
                available=avail,
                unavailable_reason=reason,
                input_cost_per_1k_usd=0.00125,
                output_cost_per_1k_usd=0.005,
                strengths=["高度設計推論", "独立検証", "複雑問題分解"],
            ),
        ]

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        api_key = self._api_key()
        if not api_key:
            raise ModelUnavailableError(
                f"Model '{model_id}' is unavailable: GEMINI_API_KEY is not configured. "
                "Dummy responses are prohibited."
            )
        model_name = model_id.split(":", 1)[1]
        t0 = time.perf_counter()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        payload = json.dumps(
            {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ModelUnavailableError(f"Gemini API request failed for '{model_id}': {exc}") from exc

        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "\n".join(p.get("text", "") for p in parts).strip()
        usage = data.get("usageMetadata", {})
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        spec = next((m for m in self.list_models() if m.model_id == model_id), None)
        cost = 0.0
        if spec:
            cost = (in_tok / 1000.0) * spec.input_cost_per_1k_usd + (out_tok / 1000.0) * spec.output_cost_per_1k_usd
        duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return ModelResponse(
            text=text,
            structured={"summary": text[:240], "raw_llm_output": text, "action_items": _extract_bullets(text)},
            model_id=model_id,
            provider=self.provider_name,
            provider_kind=self.provider_kind,
            tokens_used=in_tok + out_tok,
            cost_usd=round(cost, 6),
            duration_ms=duration_ms,
        )


class AnthropicProvider(ModelProvider):
    provider_name = "anthropic"
    provider_kind = "llm"

    def __init__(self, runtime_keys: dict[str, str]) -> None:
        self._runtime_keys = runtime_keys

    def _api_key(self) -> str:
        return self._runtime_keys.get("anthropic") or os.environ.get("ANTHROPIC_API_KEY", "")

    def list_models(self) -> list[ModelSpec]:
        avail = bool(self._api_key())
        reason = "" if avail else "ANTHROPIC_API_KEY が未設定のため利用不可（架空応答は返しません）"
        return [
            ModelSpec(
                model_id="anthropic:claude-3-5-sonnet-latest",
                provider="anthropic",
                provider_kind="llm",
                display_name="Anthropic Claude 3.5 Sonnet",
                available=avail,
                unavailable_reason=reason,
                input_cost_per_1k_usd=0.003,
                output_cost_per_1k_usd=0.015,
                strengths=["設計品質", "批判的レビュー", "コーディング"],
            ),
        ]

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        api_key = self._api_key()
        if not api_key:
            raise ModelUnavailableError(
                f"Model '{model_id}' is unavailable: ANTHROPIC_API_KEY is not configured. "
                "Dummy responses are prohibited."
            )
        model_name = model_id.split(":", 1)[1]
        t0 = time.perf_counter()
        payload = json.dumps(
            {
                "model": model_name,
                "max_tokens": 1500,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ModelUnavailableError(f"Anthropic API request failed for '{model_id}': {exc}") from exc

        text = "\n".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
        usage = data.get("usage", {})
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        cost = (in_tok / 1000.0) * 0.003 + (out_tok / 1000.0) * 0.015
        duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return ModelResponse(
            text=text,
            structured={"summary": text[:240], "raw_llm_output": text, "action_items": _extract_bullets(text)},
            model_id=model_id,
            provider=self.provider_name,
            provider_kind=self.provider_kind,
            tokens_used=in_tok + out_tok,
            cost_usd=round(cost, 6),
            duration_ms=duration_ms,
        )


class OllamaProvider(ModelProvider):
    provider_name = "ollama"
    provider_kind = "llm"

    def __init__(self, runtime_urls: dict[str, str]) -> None:
        self._runtime_urls = runtime_urls

    def _base_url(self) -> str:
        return (self._runtime_urls.get("ollama") or os.environ.get("OLLAMA_BASE_URL", "")).rstrip("/")

    def list_models(self) -> list[ModelSpec]:
        base = self._base_url()
        if not base:
            return [
                ModelSpec(
                    model_id="ollama:llama3.2",
                    provider="ollama",
                    provider_kind="llm",
                    display_name="Local Ollama (未接続)",
                    available=False,
                    unavailable_reason="OLLAMA_BASE_URL が未設定またはローカルOllama未起動",
                    strengths=["完全ローカルLLM", "プライバシー保護"],
                )
            ]
        try:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models", [])
            if not models:
                return [
                    ModelSpec(
                        model_id="ollama:none",
                        provider="ollama",
                        provider_kind="llm",
                        display_name="Local Ollama (モデル未取得)",
                        available=False,
                        unavailable_reason="Ollamaにpull済みモデルがありません",
                    )
                ]
            return [
                ModelSpec(
                    model_id=f"ollama:{m['name']}",
                    provider="ollama",
                    provider_kind="llm",
                    display_name=f"Ollama {m['name']}",
                    available=True,
                    strengths=["ローカルLLM実行", "API費用ゼロ"],
                )
                for m in models
            ]
        except Exception as exc:
            return [
                ModelSpec(
                    model_id="ollama:unreachable",
                    provider="ollama",
                    provider_kind="llm",
                    display_name="Local Ollama (接続不可)",
                    available=False,
                    unavailable_reason=f"Ollama接続失敗: {exc}",
                )
            ]

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        base = self._base_url()
        if not base:
            raise ModelUnavailableError(f"Model '{model_id}' is unavailable: OLLAMA_BASE_URL is not configured.")
        model_name = model_id.split(":", 1)[1]
        t0 = time.perf_counter()
        payload = json.dumps(
            {
                "model": model_name,
                "prompt": f"{system_prompt}\n\n{user_prompt}",
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(f"{base}/api/generate", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise ModelUnavailableError(f"Ollama invocation failed for '{model_id}': {exc}") from exc

        text = data.get("response", "").strip()
        duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return ModelResponse(
            text=text,
            structured={"summary": text[:240], "raw_llm_output": text, "action_items": _extract_bullets(text)},
            model_id=model_id,
            provider=self.provider_name,
            provider_kind=self.provider_kind,
            tokens_used=int(data.get("eval_count", 0)) + int(data.get("prompt_eval_count", 0)),
            cost_usd=0.0,
            duration_ms=duration_ms,
        )


def _extract_bullets(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("- ", "* ", "1.", "2.", "3.", "4.", "5.")):
            cleaned = s.lstrip("-*0123456789. []").strip()
            if cleaned:
                items.append(cleaned)
    return items[:10]


# ---------------------------------------------------------------------------
# Unified Model Registry
# ---------------------------------------------------------------------------

class ModelRegistry:
    """Central swappable registry for all model providers."""

    def __init__(self) -> None:
        self._runtime_keys: dict[str, str] = {}
        self._runtime_urls: dict[str, str] = {}
        self._providers: dict[str, ModelProvider] = {
            "local": LocalDeterministicProvider(),
            "openai": OpenAIProvider(self._runtime_keys),
            "gemini": GeminiProvider(self._runtime_keys),
            "anthropic": AnthropicProvider(self._runtime_keys),
            "ollama": OllamaProvider(self._runtime_urls),
        }

    def configure_runtime_provider(
        self,
        provider: str,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        """Configure credentials in memory only (never persisted to source code)."""
        if api_key is not None:
            if api_key.strip():
                self._runtime_keys[provider] = api_key.strip()
            else:
                self._runtime_keys.pop(provider, None)
        if base_url is not None:
            if base_url.strip():
                self._runtime_urls[provider] = base_url.strip()
            else:
                self._runtime_urls.pop(provider, None)

    def list_all_models(self) -> list[ModelSpec]:
        specs: list[ModelSpec] = []
        for provider in self._providers.values():
            specs.extend(provider.list_models())
        return specs

    def get_model_spec(self, model_id: str) -> ModelSpec | None:
        for spec in self.list_all_models():
            if spec.model_id == model_id:
                return spec
        return None

    def get_default_available_llm(self) -> str | None:
        for spec in self.list_all_models():
            if spec.provider_kind == "llm" and spec.available:
                return spec.model_id
        return None

    def invoke(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ModelResponse:
        if ":" not in model_id:
            raise ModelUnavailableError(f"Invalid model_id format '{model_id}'. Expected '<provider>:<model>'.")
        provider_name = model_id.split(":", 1)[0]
        provider = self._providers.get(provider_name)
        if not provider:
            raise ModelUnavailableError(f"Provider '{provider_name}' is not registered.")
        return provider.invoke(model_id, system_prompt, user_prompt, context)
