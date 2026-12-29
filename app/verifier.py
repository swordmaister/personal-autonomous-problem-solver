"""Independent Verification & Failure Diagnosis Engine for PAPS.

Strict governance guarantees:
1. Separated from execution agents (IndependentVerifierAgent).
2. Evaluates strictly against the Problem's immutable success_criteria.
3. NEVER relaxes or edits acceptance criteria to force a pass.
4. On failure, classifies root cause, identifies fix_target, and constructs a
   concrete remediation/graph-mutation retry plan.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class IndependentVerifier:
    verifier_agent = "IndependentVerifierAgent"
    verifier_model_id = "local:deterministic-verifier-v1"

    def verify(
        self,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        task_runs: list[dict[str, Any]],
        final_output: dict[str, Any],
    ) -> dict[str, Any]:
        criteria = problem.get("success_criteria", [])
        criteria_results: list[dict[str, Any]] = []
        failed_reasons: list[str] = []
        failure_category = "none"
        fix_target = ""

        # Check for blocked or failed task runs first (never hide errors!)
        blocked_tasks = [t for t in task_runs if t["status"] == "blocked"]
        failed_tasks = [t for t in task_runs if t["status"] == "failed"]

        integrated_text = str(final_output.get("integrated_markdown") or final_output.get("text") or "")
        action_items = final_output.get("action_items", [])
        artifact_path = final_output.get("artifact_path", "")

        for crit in criteria:
            cid = crit.get("id", "crit")
            ctype = crit.get("check_type", "required_keywords")
            target = str(crit.get("target", ""))
            desc = crit.get("description", "")
            passed = False
            evidence = ""

            if ctype == "artifact_exists":
                if artifact_path and Path(artifact_path).is_file() and Path(artifact_path).stat().st_size > 20:
                    passed = True
                    evidence = f"ファイル実在確認: {artifact_path} ({Path(artifact_path).stat().st_size} bytes)"
                else:
                    passed = False
                    evidence = "成果物ファイルが生成されていないか空です"
                    failed_reasons.append(f"[{cid}] {evidence}")
                    failure_category = "missing_requirement"
                    fix_target = "artifact_writer"

            elif ctype == "min_action_items":
                min_cnt = int(target) if target.isdigit() else 3
                actual = len(action_items)
                passed = actual >= min_cnt
                evidence = f"抽出アクション数: {actual}件（基準: {min_cnt}件以上）"
                if not passed:
                    failed_reasons.append(f"[{cid}] アクション項目不足 ({actual}/{min_cnt})")
                    failure_category = "quality_gap"
                    fix_target = "n_final_integrate"

            elif ctype == "required_keywords":
                kws = [k.strip() for k in target.split(",") if k.strip()]
                missing_kws = [k for k in kws if k not in integrated_text]
                passed = len(missing_kws) == 0 and len(integrated_text) >= 120
                if passed:
                    evidence = f"全必須要素確認: {', '.join(kws)}"
                else:
                    evidence = f"不足要素: {', '.join(missing_kws) or '内容量不足'}"
                    failed_reasons.append(f"[{cid}] {evidence}")
                    failure_category = "missing_requirement"
                    fix_target = "n_final_integrate"

            elif ctype == "no_blocked_tasks":
                passed = len(blocked_tasks) == 0
                if passed:
                    evidence = "権限ブロックされたタスクなし"
                else:
                    names = ", ".join(f"{t['node_id']}({t['error_message']})" for t in blocked_tasks)
                    evidence = f"権限ポリシーによりブロック: {names}"
                    failed_reasons.append(f"[{cid}] {evidence}")
                    failure_category = "permission_blocked"
                    fix_target = blocked_tasks[0]["node_id"]

            elif ctype == "constraint_compliance":
                if target == "nocode_compatible":
                    # Must include no-code guidance and must not force coding
                    has_nocode = any(k in integrated_text for k in ["ノーコード", "スプレッドシート", "テンプレート", "手順書"])
                    forces_code = "Pythonスクリプト" in integrated_text and not has_nocode
                    passed = has_nocode and not forces_code
                    evidence = (
                        "ノーコード／非エンジニア向け手順への適合を確認"
                        if passed
                        else "非エンジニア制約に対するノーコード手順の反映が不足"
                    )
                    if not passed:
                        failed_reasons.append(f"[{cid}] {evidence}")
                        failure_category = "constraint_violation"
                        fix_target = "planner_branch"
                else:
                    passed = target in integrated_text
                    evidence = f"制約 '{target}' の記載確認: {'OK' if passed else '不足'}"
                    if not passed:
                        failed_reasons.append(f"[{cid}] {evidence}")
                        failure_category = "constraint_violation"
                        fix_target = "n_final_integrate"
            else:
                passed = bool(integrated_text.strip())
                evidence = "汎用出力確認"

            criteria_results.append(
                {
                    "criterion_id": cid,
                    "description": desc,
                    "check_type": ctype,
                    "immutable": True,
                    "passed": passed,
                    "evidence": evidence,
                }
            )

        # Also fail hard if any task had an execution or model error (never hide errors!)
        if failed_tasks:
            first_err = failed_tasks[0]
            err_msg = first_err.get("error_message", "Unknown task error")
            is_model_err = "unavailable" in err_msg.lower() or "api_key" in err_msg.lower()
            failure_category = "model_unavailable" if is_model_err else "execution_error"
            fix_target = first_err["node_id"]
            failed_reasons.append(f"タスク失敗 [{first_err['node_id']}]: {err_msg}")
            criteria_results.append(
                {
                    "criterion_id": "sys_no_task_errors",
                    "description": "すべての実行ノードがエラーなく完了していること",
                    "check_type": "system_integrity",
                    "immutable": True,
                    "passed": False,
                    "evidence": err_msg,
                }
            )

        total_checks = max(1, len(criteria_results))
        passed_checks = sum(1 for c in criteria_results if c["passed"])
        all_passed = (passed_checks == len(criteria_results)) and not failed_tasks and not blocked_tasks
        score = round(passed_checks / total_checks, 4)

        retry_plan: dict[str, Any] = {}
        if not all_passed:
            if failure_category == "permission_blocked":
                retry_plan = {
                    "can_auto_retry": False,
                    "strategy": "halt_for_human_permission",
                    "summary": "権限ポリシーで禁止された外部操作のため自動再試行を停止。権限設定の見直しまたは人間の承認が必要です。",
                    "remediation_hints": failed_reasons,
                }
            elif failure_category == "model_unavailable":
                retry_plan = {
                    "can_auto_retry": False,
                    "strategy": "halt_model_unavailable",
                    "summary": "指定モデルが未設定／利用不可のため実行失敗。架空応答は生成せず停止します。利用可能なモデルへ変更するかAPIキーを設定してください。",
                    "remediation_hints": failed_reasons,
                }
            else:
                retry_plan = {
                    "can_auto_retry": True,
                    "strategy": "inject_remediation_agent_and_rerun",
                    "summary": f"失敗原因({failure_category})を解消するため、品質補強エージェントをグラフに追加し、欠落項目を補完して再実行する。",
                    "fix_target": fix_target or "n_final_integrate",
                    "mutation_proposal": {
                        "mutation_type": "add_node",
                        "reason": f"検証不合格({failure_category}): {'; '.join(failed_reasons[:2])}",
                        "expected_effect": "不足しているアクション項目・必須セクション・制約整合性を補完し、不変の成功判定基準を全達成する",
                    },
                    "remediation_hints": [
                        f"検証失敗の是正: {r}" for r in failed_reasons
                    ],
                }

        return {
            "verifier_agent": self.verifier_agent,
            "verifier_model_id": self.verifier_model_id,
            "passed": all_passed,
            "score": score,
            "criteria_results": criteria_results,
            "failure_category": "none" if all_passed else failure_category,
            "fix_target": "" if all_passed else fix_target,
            "retry_plan": retry_plan,
        }
