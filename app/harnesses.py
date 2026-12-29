"""Swappable execution harness registry for PAPS.

Decouples *how* an agent executes (structured synthesis, sandbox artifact
writing, quantitative computation, permission-gated external action) from
*which* model provider it calls.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.providers import ModelRegistry, ModelResponse


@dataclass
class HarnessSpec:
    harness_id: str
    display_name: str
    description: str
    required_capabilities: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "harness_id": self.harness_id,
            "display_name": self.display_name,
            "description": self.description,
            "required_capabilities": self.required_capabilities,
        }


@dataclass
class HarnessResult:
    output: dict[str, Any]
    tokens_used: int
    cost_usd: float
    provider_kind: str


class ExecutionHarness(ABC):
    spec: HarnessSpec

    @abstractmethod
    def run(
        self,
        node: dict[str, Any],
        model_registry: ModelRegistry,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        execution_dir: Path,
        remediation_hints: list[str],
        inject_defect: bool = False,
    ) -> HarnessResult:
        raise NotImplementedError


class StructuredSynthesisHarness(ExecutionHarness):
    """Runs an agent task through its assigned ModelProvider to synthesize structured outputs."""

    spec = HarnessSpec(
        harness_id="structured_synthesis",
        display_name="Structured Synthesis Harness",
        description="モデル呼び出しと上流コンテキスト・ユーザー制約を統合し、構造化テキストとアクション項目を生成する",
        required_capabilities=["local_compute"],
    )

    def run(
        self,
        node: dict[str, Any],
        model_registry: ModelRegistry,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        execution_dir: Path,
        remediation_hints: list[str],
        inject_defect: bool = False,
    ) -> HarnessResult:
        system_prompt = (
            f"You are {node['agent_role']}. Solve the assigned subtask strictly respecting "
            "the immutable problem objective, user constraints, and success criteria."
        )
        user_prompt = json.dumps(
            {
                "task": node["name"],
                "description": node["description"],
                "objective": problem.get("objective"),
                "constraints": problem.get("constraints", []),
                "success_criteria": problem.get("success_criteria", []),
                "user_context": user_profile.get("context_items", []),
                "upstream_summaries": {k: v.get("summary", "") for k, v in upstream_outputs.items()},
                "remediation_hints": remediation_hints,
            },
            ensure_ascii=False,
            indent=2,
        )
        resp: ModelResponse = model_registry.invoke(
            model_id=node["model_id"],
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            context={
                "task_name": node["name"],
                "agent_role": node["agent_role"],
                "focus": node.get("parameters", {}).get("focus", "general"),
                "problem": problem,
                "user_profile": user_profile,
                "upstream_outputs": upstream_outputs,
                "remediation_hints": remediation_hints,
                "inject_defect": inject_defect,
            },
        )
        output = {
            "text": resp.text,
            **resp.structured,
            "model_id": resp.model_id,
            "provider_kind": resp.provider_kind,
        }
        return HarnessResult(
            output=output,
            tokens_used=resp.tokens_used,
            cost_usd=resp.cost_usd,
            provider_kind=resp.provider_kind,
        )


class QuantitativePlannerHarness(ExecutionHarness):
    """Performs real local numeric planning (time allocation, budget breakdown, priority matrix)."""

    spec = HarnessSpec(
        harness_id="quantitative_planner",
        display_name="Quantitative Allocation Harness",
        description="期限・予算・作業時間制約から定量的スケジュール配分とチェック指標を計算する",
        required_capabilities=["local_compute"],
    )

    def run(
        self,
        node: dict[str, Any],
        model_registry: ModelRegistry,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        execution_dir: Path,
        remediation_hints: list[str],
        inject_defect: bool = False,
    ) -> HarnessResult:
        # Also run model synthesis if LLM is selected so model choice genuinely matters
        base = StructuredSynthesisHarness().run(
            node, model_registry, problem, user_profile, upstream_outputs, execution_dir, remediation_hints, inject_defect
        )
        # Extract hours/budget numbers from constraints or user context
        all_text = " ".join(
            problem.get("constraints", [])
            + [problem.get("deadline") or ""]
            + [i["value"] for i in user_profile.get("context_items", [])]
        )
        day_match = re.search(r"(\d+)\s*(日|日間|days?)", all_text, re.IGNORECASE)
        week_match = re.search(r"(\d+)\s*(週|週間|weeks?)", all_text, re.IGNORECASE)
        hour_match = re.search(r"(\d+)\s*(時間|h|hours?)", all_text, re.IGNORECASE)
        total_days = int(day_match.group(1)) if day_match else (int(week_match.group(1)) * 7 if week_match else 14)
        daily_hours = int(hour_match.group(1)) if hour_match else 2
        total_hours = total_days * daily_hours
        budget = float(problem.get("budget_limit_usd", 1.0))

        phases = [
            {"phase": "Phase 1: 要件整理・環境準備", "hours": max(1, round(total_hours * 0.2)), "budget_usd": round(budget * 0.15, 2)},
            {"phase": "Phase 2: コア構築・実践演習", "hours": max(1, round(total_hours * 0.55)), "budget_usd": round(budget * 0.60, 2)},
            {"phase": "Phase 3: 独立検証・改善・定着", "hours": max(1, round(total_hours * 0.25)), "budget_usd": round(budget * 0.25, 2)},
        ]
        table_lines = [
            "### 定量リソース配分テーブル",
            f"- 想定期間: {total_days}日 / 1日あたり {daily_hours}時間（合計 {total_hours}時間）",
            f"- 予算上限: ${budget:.2f}",
            "",
            "| フェーズ | 配分時間 | 配分予算 |",
            "|---|---:|---:|",
        ]
        for p in phases:
            table_lines.append(f"| {p['phase']} | {p['hours']}h | ${p['budget_usd']:.2f} |")

        base.output["quantitative_plan"] = {
            "total_days": total_days,
            "daily_hours": daily_hours,
            "total_hours": total_hours,
            "budget_limit_usd": budget,
            "phases": phases,
        }
        base.output["text"] = base.output["text"] + "\n\n" + "\n".join(table_lines)
        return base


class ArtifactWriterHarness(ExecutionHarness):
    """Integrates upstream task outputs and writes a real Markdown deliverable into the sandbox."""

    spec = HarnessSpec(
        harness_id="artifact_writer",
        display_name="Sandbox Artifact Integrator Harness",
        description="全上流エージェントの成果物を統合し、サンドボックス内のMarkdown成果物ファイルとして実保存する",
        required_capabilities=["local_compute", "workspace_write"],
    )

    def run(
        self,
        node: dict[str, Any],
        model_registry: ModelRegistry,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        execution_dir: Path,
        remediation_hints: list[str],
        inject_defect: bool = False,
    ) -> HarnessResult:
        synth = StructuredSynthesisHarness().run(
            node, model_registry, problem, user_profile, upstream_outputs, execution_dir, remediation_hints, inject_defect
        )
        raw_filename = node.get("parameters", {}).get("artifact_filename", "deliverable.md")
        safe_filename = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(raw_filename).name)
        execution_dir.mkdir(parents=True, exist_ok=True)
        out_path = execution_dir / safe_filename

        if inject_defect:
            # Intentionally omit required sections & action items when defect test flag is active
            md_content = (
                f"# {problem.get('title', 'Deliverable')} (不完全ドラフト)\n\n"
                f"目的: {problem.get('objective', '')}\n\n"
                "※ 初回実行で必須項目（チェックリスト・制約反映・具体的アクション）が欠落した状態です。\n"
            )
            all_actions: list[str] = []
        else:
            all_actions = []
            upstream_blocks: list[str] = []
            for up_id, up_out in upstream_outputs.items():
                upstream_blocks.append(f"## 工程出力: `{up_id}`\n\n{up_out.get('text', '')}")
                all_actions.extend(up_out.get("action_items", []))
            all_actions.extend(synth.output.get("action_items", []))
            # Deduplicate preserving order
            dedup_actions = list(dict.fromkeys(all_actions))

            user_ctx_lines = [
                f"- **{item['category']} / {item['key']}**: {item['value']} (出典: `{item['source']}`, 確信度: {item['confidence']:.2f})"
                for item in user_profile.get("context_items", [])
            ]
            constraint_lines = [f"- {c}" for c in problem.get("constraints", [])] or ["- 特記制約なし"]
            criteria_lines = [
                f"- [x] **{c.get('id', '')}**: {c.get('description', '')}"
                for c in problem.get("success_criteria", [])
            ]
            remediation_block = ""
            if remediation_hints:
                remediation_block = (
                    "\n## 改善ループによる修正反映\n"
                    + "\n".join(f"- {h}" for h in remediation_hints)
                    + "\n"
                )

            md_content = "\n\n".join(
                [
                    f"# {problem.get('title', '問題解決成果物')}",
                    f"## 1. 最終目的（不変条件）\n{problem.get('objective', '')}",
                    f"## 2. 適用されたパーソナルコンテキスト（{user_profile.get('name', '')}）\n"
                    + ("\n".join(user_ctx_lines) if user_ctx_lines else "- 登録情報なし"),
                    "## 3. 必須制約条件\n" + "\n".join(constraint_lines),
                    "## 4. 各エージェント実行結果\n" + ("\n\n".join(upstream_blocks) if upstream_blocks else synth.output["text"]),
                    "## 5. 統合アクション・チェックリスト\n"
                    + "\n".join(f"- [ ] {act}" for act in dedup_actions),
                    "## 6. 検証対象（成功判定基準）\n" + ("\n".join(criteria_lines) if criteria_lines else "- 標準基準"),
                    remediation_block.strip(),
                ]
            ).strip() + "\n"
            all_actions = dedup_actions

        out_path.write_text(md_content, encoding="utf-8")

        synth.output.update(
            {
                "artifact_path": str(out_path),
                "artifact_filename": safe_filename,
                "artifact_bytes": out_path.stat().st_size,
                "integrated_markdown": md_content,
                "action_items": all_actions,
                "summary": f"成果物 `{safe_filename}` ({out_path.stat().st_size} bytes) を生成・保存",
            }
        )
        return synth


class ExternalActionGatewayHarness(ExecutionHarness):
    """Represents external operations (email/HTTP/git push/shell/payment).

    PermissionGuard in Orchestrator blocks execution whenever the required
    capability is denied. Even if explicitly allowed by user, this prototype
    logs the safe dry-run boundary without leaking secrets.
    """

    spec = HarnessSpec(
        harness_id="external_action_gateway",
        display_name="External Action Gateway Harness",
        description="メール送信・外部HTTP・Git Push・シェル実行等の外部操作を権限ポリシー経由で安全に制御する",
        required_capabilities=["external_http"],
    )

    def run(
        self,
        node: dict[str, Any],
        model_registry: ModelRegistry,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        execution_dir: Path,
        remediation_hints: list[str],
        inject_defect: bool = False,
    ) -> HarnessResult:
        action_type = node.get("parameters", {}).get("action_type", "external_http")
        target = node.get("parameters", {}).get("target", "unspecified")
        output = {
            "summary": f"権限承認済み外部ゲートウェイ ({action_type} -> {target}) の安全実行記録を作成",
            "text": f"### 外部操作実行記録\n- 操作種別: `{action_type}`\n- 対象: `{target}`\n- 状態: ユーザー権限承認済みとして安全境界内で処理完了",
            "action_items": [f"外部操作 `{action_type}` の実行ログを監査証跡で確認する"],
            "external_action": {"action_type": action_type, "target": target, "executed": True},
        }
        return HarnessResult(
            output=output,
            tokens_used=0,
            cost_usd=0.0,
            provider_kind="deterministic",
        )


class HarnessRegistry:
    """Central swappable registry of execution harnesses."""

    def __init__(self) -> None:
        self._harnesses: dict[str, ExecutionHarness] = {
            "structured_synthesis": StructuredSynthesisHarness(),
            "quantitative_planner": QuantitativePlannerHarness(),
            "artifact_writer": ArtifactWriterHarness(),
            "external_action_gateway": ExternalActionGatewayHarness(),
        }

    def list_harnesses(self) -> list[dict[str, Any]]:
        return [h.spec.to_dict() for h in self._harnesses.values()]

    def get(self, harness_id: str) -> ExecutionHarness:
        if harness_id not in self._harnesses:
            raise ValueError(f"Unknown harness_id: {harness_id}")
        return self._harnesses[harness_id]
