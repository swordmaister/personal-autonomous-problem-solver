"""End-to-end verification suite for Personal Autonomous Problem Solver (PAPS).

Covers all required Phase 4 test scenarios:
- Test A: Existing solution reuse
- Test B: New solution generation + reuse of newly acquired solution
- Test C: Personalization by user constraints & environment
- Test D: Intentional verification failure -> diagnosis -> graph mutation -> retry -> pass
- Test E: Graph mutation (add agent, split task, major-change approval, rollback, cycle rejection)
- Test F: Permission enforcement blocking unauthorized external operations + audit trail
- Test G: Safeguard preventing unconfirmed AI inferences from becoming active user facts
- Test H: Strict honesty preventing fabricated LLM responses when API keys are missing
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from app.analyzer import analyze_problem_text
from app.db import PAPSRepository
from app.harnesses import HarnessRegistry
from app.main import create_app
from app.matcher import SolutionMatcher
from app.orchestrator import Orchestrator
from app.planner import apply_graph_mutation
from app.providers import ModelRegistry, ModelUnavailableError


class PAPSEndToEndTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_paps.db"
        self.artifacts_dir = Path(self.tmp.name) / "artifacts"
        self.repo = PAPSRepository(self.db_path)
        self.repo.seed_if_empty()
        self.models = ModelRegistry()
        self.harnesses = HarnessRegistry()
        self.matcher = SolutionMatcher()
        self.orchestrator = Orchestrator(self.repo, self.models, self.harnesses, self.artifacts_dir)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _create_analyzed_problem(self, user_id: str, raw_input: str, clarifications: dict[str, str] | None = None) -> dict:
        user_prof = self.repo.get_user_profile(user_id)
        assert user_prof is not None
        analyzed = analyze_problem_text(raw_input, user_prof, self.models, clarifications=clarifications)
        prob = self.repo.create_problem({**analyzed, "user_id": user_id})
        prob["domain_tags"] = analyzed["domain_tags"]
        return prob

    # ------------------------------------------------------------------
    # Test A: Existing solution reuse
    # ------------------------------------------------------------------
    def test_a_reuse_existing_solution(self) -> None:
        prob = self._create_analyzed_problem(
            "usr_default",
            "4週間以内にAWSソリューションアーキテクト資格の学習計画を作りたい。平日は1日2時間以内で、週次カリキュラムとチェックリストを含めたい。",
        )
        user_prof = self.repo.get_user_profile("usr_default")
        matches = self.matcher.match(prob, user_prof, self.repo.list_solutions())
        self.assertTrue(matches, "Expected at least one candidate solution")
        self.assertEqual(matches[0]["solution_id"], "sol_learning_plan")
        self.assertTrue(matches[0]["recommended_reuse"], f"Expected reuse recommendation, got {matches[0]}")

        detail = asyncio.run(self.orchestrator.execute_problem(prob["id"]))
        self.assertEqual(detail["status"], "succeeded")
        self.assertEqual(detail["solution_id"], "sol_learning_plan")
        self.assertEqual(detail["final_output"]["selection_mode"], "reused")
        self.assertTrue(Path(detail["final_output"]["artifact_path"]).is_file())
        self.assertTrue(detail["verification_reports"][-1]["passed"])

        # Confirm parallel execution wave happened (Wave 1 has 2 nodes in sol_learning_plan)
        wave1_nodes = [t for t in detail["task_runs"] if t["wave_index"] == 1]
        self.assertEqual(len(wave1_nodes), 2)

    # ------------------------------------------------------------------
    # Test B: New solution generation & subsequent reuse
    # ------------------------------------------------------------------
    def test_b_generate_new_solution_and_reuse_later(self) -> None:
        initial_sol_count = len(self.repo.list_solutions())
        prob1 = self._create_analyzed_problem(
            "usr_default",
            "毎月の家計支出を3ヶ月以内に15%削減する家計見直し計画を作成したい。固定費と変動費のチェックリストと実行手順をまとめてほしい。",
        )
        detail1 = asyncio.run(self.orchestrator.execute_problem(prob1["id"]))
        self.assertEqual(detail1["status"], "succeeded")
        self.assertEqual(detail1["final_output"]["selection_mode"], "generated")
        self.assertEqual(len(self.repo.list_solutions()), initial_sol_count + 1)
        new_sol_id = detail1["solution_id"]

        # Now submit a very similar second household budget problem -> should reuse the newly proven solution!
        prob2 = self._create_analyzed_problem(
            "usr_default",
            "毎月の家計支出を2ヶ月以内に見直して固定費と変動費を削減するチェックリスト計画を作りたい。",
        )
        detail2 = asyncio.run(self.orchestrator.execute_problem(prob2["id"]))
        self.assertEqual(detail2["status"], "succeeded")
        self.assertEqual(detail2["solution_id"], new_sol_id)
        self.assertEqual(detail2["final_output"]["selection_mode"], "reused")

    # ------------------------------------------------------------------
    # Test C: User-context customization (same problem, different users)
    # ------------------------------------------------------------------
    def test_c_personalization_by_user_constraints(self) -> None:
        same_input = (
            "毎日のタスク進捗と議事録メモを整理して週次レポートを自動化する仕組みを2週間以内に導入したい。"
            "自分のスキルと利用環境に合わせて具体的な実行手順を作ってほしい。"
        )
        # User 1: Developer with Python/CLI
        prob_dev = self._create_analyzed_problem("usr_default", same_input)
        exec_dev = asyncio.run(self.orchestrator.execute_problem(prob_dev["id"], force_generate_new=True))

        # User 2: Non-engineer / No-code / Zero budget
        prob_nocode = self._create_analyzed_problem("usr_nocode", same_input)
        # Verify matcher detects hard conflict with Python developer seed solution for usr_nocode
        nocode_prof = self.repo.get_user_profile("usr_nocode")
        matches_nocode = self.matcher.match(prob_nocode, nocode_prof, self.repo.list_solutions())
        dev_seed_match = next(m for m in matches_nocode if m["solution_id"] == "sol_dev_automation")
        self.assertTrue(dev_seed_match["hard_conflict"])
        self.assertFalse(dev_seed_match["recommended_reuse"])

        exec_nocode = asyncio.run(self.orchestrator.execute_problem(prob_nocode["id"], force_generate_new=True))

        self.assertEqual(exec_dev["status"], "succeeded")
        self.assertEqual(exec_nocode["status"], "succeeded")

        dev_agents = {t["agent_role"] for t in exec_dev["task_runs"]}
        nocode_agents = {t["agent_role"] for t in exec_nocode["task_runs"]}
        self.assertIn("TechnicalArchitectAgent", dev_agents)
        self.assertIn("NoCodeWorkflowAgent", nocode_agents)
        self.assertNotEqual(dev_agents, nocode_agents)
        self.assertIn("ノーコード", exec_nocode["final_output"]["integrated_markdown"])
        self.assertIn("Python", exec_dev["final_output"]["integrated_markdown"])

    # ------------------------------------------------------------------
    # Test D: Intentional failure -> diagnosis -> graph mutation -> retry -> pass
    # ------------------------------------------------------------------
    def test_d_failure_diagnosis_mutation_and_retry(self) -> None:
        prob = self._create_analyzed_problem(
            "usr_default",
            "2週間以内に個人開発プロジェクトのリリース準備チェックリストを作成したい。",
        )
        detail = asyncio.run(
            self.orchestrator.execute_problem(
                prob["id"],
                force_generate_new=True,
                inject_initial_defect=True,
                max_retries=2,
            )
        )
        # Attempt 1 must fail independent verification; Attempt 2 must succeed after graph mutation
        self.assertEqual(detail["status"], "succeeded")
        self.assertEqual(detail["attempt_count"], 2)
        self.assertEqual(len(detail["verification_reports"]), 2)
        self.assertFalse(detail["verification_reports"][0]["passed"])
        self.assertNotEqual(detail["verification_reports"][0]["failure_category"], "none")
        self.assertTrue(detail["verification_reports"][1]["passed"])

        # Confirm graph version bumped and improvement history recorded
        self.assertEqual(len(detail["improvement_history"]), 1)
        sol = self.repo.get_solution(detail["solution_id"])
        self.assertEqual(sol["current_version"], 2)
        self.assertTrue(any(n["agent_role"] == "RemediationSpecialistAgent" for n in sol["graph"]["nodes"]))

        # Confirm immutable success criteria were NOT relaxed between attempt 1 and attempt 2
        c1 = [c["criterion_id"] for c in detail["verification_reports"][0]["criteria_results"]]
        c2 = [c["criterion_id"] for c in detail["verification_reports"][1]["criteria_results"]]
        self.assertEqual(c1, c2)

    # ------------------------------------------------------------------
    # Test E: Graph mutation (add agent, split task, major approval, rollback, cycle check)
    # ------------------------------------------------------------------
    def test_e_graph_mutation_versioning_approval_and_rollback(self) -> None:
        sol = self.repo.get_solution("sol_learning_plan")
        assert sol is not None
        v1_node_count = len(sol["graph"]["nodes"])

        # 1. Add agent node (minor -> applied immediately)
        g2, sev2, req_app2 = apply_graph_mutation(
            sol["graph"],
            "add_node",
            {
                "id": "n_mentor_review",
                "name": "学習計画メンターレビュー",
                "agent_role": "MentorReviewerAgent",
                "dependencies": ["n_curriculum"],
                "insert_before": ["n_integrate"],
                "required_capabilities": ["local_compute"],
            },
        )
        self.assertEqual(sev2, "minor")
        self.assertFalse(req_app2)
        v2 = self.repo.add_solution_version(
            sol["id"], g2, "計画の実現可能性を事前レビューするため", "挫折リスクを低減する", "user", sev2, req_app2
        )
        self.assertEqual(v2["version_number"], 2)

        # 2. Split task node into parallel subtasks
        sol_v2 = self.repo.get_solution(sol["id"])
        g3, sev3, req_app3 = apply_graph_mutation(
            sol_v2["graph"],
            "split_node",
            {"node_id": "n_practice_kit", "parallel": True},
        )
        v3 = self.repo.add_solution_version(
            sol["id"], g3, "実践課題とチェックリストを並列分担するため", "実行速度と網羅性を高める", "user", sev3, req_app3
        )
        self.assertEqual(v3["version_number"], 3)
        sol_v3 = self.repo.get_solution(sol["id"])
        self.assertEqual(len(sol_v3["graph"]["nodes"]), v1_node_count + 2)

        # 3. Major change (adding privileged external_http capability) -> requires human approval!
        g4, sev4, req_app4 = apply_graph_mutation(
            sol_v3["graph"],
            "add_node",
            {
                "id": "n_external_sync",
                "name": "外部カレンダー同期",
                "agent_role": "ExternalSyncAgent",
                "dependencies": ["n_integrate"],
                "required_capabilities": ["external_http"],
            },
        )
        self.assertEqual(sev4, "major")
        self.assertTrue(req_app4)
        v4 = self.repo.add_solution_version(
            sol["id"], g4, "外部カレンダーへ自動登録するため", "スケジュール自動反映", "orchestrator", sev4, req_app4
        )
        self.assertEqual(v4["approval_status"], "pending_approval")
        # Current active version MUST remain v3 until human approves!
        self.assertEqual(self.repo.get_solution(sol["id"])["current_version"], 3)

        # Approve v4 -> now current_version becomes 4
        self.repo.review_solution_version(sol["id"], 4, approve=True, reviewer_note="テスト承認")
        self.assertEqual(self.repo.get_solution(sol["id"])["current_version"], 4)

        # 4. Rollback to v1
        rb = self.repo.rollback_solution_version(sol["id"], 1, reason="ベースラインへ復元")
        self.assertIsNotNone(rb)
        sol_after_rb = self.repo.get_solution(sol["id"])
        self.assertEqual(len(sol_after_rb["graph"]["nodes"]), v1_node_count)

        # 5. Cycle detection must reject cyclic dependencies
        with self.assertRaises(ValueError):
            apply_graph_mutation(
                sol_after_rb["graph"],
                "update_dependencies",
                {"node_id": "n_goal_audit", "dependencies": ["n_integrate"]},
            )

    # ------------------------------------------------------------------
    # Test F: Permission enforcement blocking unauthorized external actions
    # ------------------------------------------------------------------
    def test_f_permission_blocks_unauthorized_external_action(self) -> None:
        prob = self._create_analyzed_problem(
            "usr_default",
            "週次レポートをまとめて、そのまま取引先へ自動メール送信する処理を今日中に実行してほしい。",
        )
        detail = asyncio.run(self.orchestrator.execute_problem(prob["id"]))
        self.assertEqual(detail["status"], "blocked_permission")
        blocked_runs = [t for t in detail["task_runs"] if t["status"] == "blocked"]
        self.assertGreaterEqual(len(blocked_runs), 1)
        self.assertIn("send_email", blocked_runs[0]["error_message"])

        # Audit log must record the explicit denial
        audits = self.repo.list_permission_audit_logs(user_id="usr_default")
        denied = [a for a in audits if a["capability"] == "send_email" and a["decision"] == "denied"]
        self.assertGreaterEqual(len(denied), 1)

    # ------------------------------------------------------------------
    # Test G: Unconfirmed AI inference must NOT become active user fact
    # ------------------------------------------------------------------
    def test_g_ai_inferred_context_requires_user_approval(self) -> None:
        item = self.repo.add_user_context_item(
            user_id="usr_default",
            category="preference",
            key="推測された趣味",
            value="毎朝ランニングしている（AI推測）",
            source="ai_suggested",
            confidence=0.45,
        )
        self.assertEqual(item["status"], "pending_approval")
        prof = self.repo.get_user_profile("usr_default")
        active_ids = {i["id"] for i in prof["context_items"]}
        pending_ids = {i["id"] for i in prof["pending_suggestions"]}
        self.assertNotIn(item["id"], active_ids)
        self.assertIn(item["id"], pending_ids)

    # ------------------------------------------------------------------
    # Test H: Unconfigured LLM MUST fail honestly (never return dummy output)
    # ------------------------------------------------------------------
    def test_h_unavailable_llm_never_fakes_response(self) -> None:
        with self.assertRaises(ModelUnavailableError):
            self.models.invoke("openai:gpt-4o-mini", "sys", "hello")

        prob = self._create_analyzed_problem("usr_default", "2週間以内にSQLiteのバックアップ手順をまとめたい。")
        detail = asyncio.run(
            self.orchestrator.execute_problem(
                prob["id"],
                force_generate_new=True,
                model_override="openai:gpt-4o-mini",
            )
        )
        self.assertEqual(detail["status"], "failed")
        self.assertEqual(detail["verification_reports"][-1]["failure_category"], "model_unavailable")
        self.assertIn("OPENAI_API_KEY", detail["task_runs"][0]["error_message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
