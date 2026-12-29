"""Dynamic DAG Orchestrator with Parallel Execution, Permission Guard, and Self-Improvement Loop."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from pathlib import Path
from typing import Any

from app.db import PAPSRepository, utc_now
from app.harnesses import HarnessRegistry
from app.matcher import SolutionMatcher
from app.planner import apply_graph_mutation, generate_customized_solution, validate_dag
from app.providers import ModelRegistry, ModelUnavailableError
from app.verifier import IndependentVerifier


def build_execution_waves(graph: dict[str, Any]) -> list[list[dict[str, Any]]]:
    """Group DAG nodes into topological parallel execution waves."""
    ok, err = validate_dag(graph)
    if not ok:
        raise ValueError(err)

    nodes = graph["nodes"]
    node_map = {n["id"]: n for n in nodes}
    in_degree = {n["id"]: len(n.get("dependencies", [])) for n in nodes}
    dependents: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for n in nodes:
        for dep in n.get("dependencies", []):
            dependents[dep].append(n["id"])

    waves: list[list[dict[str, Any]]] = []
    ready = deque([nid for nid, deg in in_degree.items() if deg == 0])
    while ready:
        wave_ids = list(ready)
        ready.clear()
        waves.append([node_map[nid] for nid in wave_ids])
        for nid in wave_ids:
            for nxt in dependents[nid]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    ready.append(nxt)
    return waves


class PermissionGuard:
    """Strictly enforces user permission policies and records every decision to audit logs."""

    def __init__(self, repo: PAPSRepository) -> None:
        self.repo = repo

    def check_node(
        self,
        user_profile: dict[str, Any],
        execution_id: str,
        node: dict[str, Any],
    ) -> tuple[bool, str]:
        perm_map = {p["capability"]: p for p in user_profile.get("permissions", [])}
        user_id = user_profile["id"]
        for cap in node.get("required_capabilities", []):
            policy = perm_map.get(cap)
            if not policy or not policy["allowed"]:
                reason = f"権限ポリシーにより操作 '{cap}' は禁止されています（未許可の外部操作をブロック）"
                self.repo.record_permission_audit(
                    user_id=user_id,
                    execution_id=execution_id,
                    node_id=node["id"],
                    capability=cap,
                    action_detail=f"{node['name']} ({node['harness_id']})",
                    decision="denied",
                    reason=reason,
                )
                return False, reason
            self.repo.record_permission_audit(
                user_id=user_id,
                execution_id=execution_id,
                node_id=node["id"],
                capability=cap,
                action_detail=f"{node['name']} ({node['harness_id']})",
                decision="allowed",
                reason=f"許可済みポリシー '{cap}' に基づき実行許可",
            )
        return True, "ok"


class Orchestrator:
    """Coordinates solution selection/generation, parallel execution, verification, and self-improvement."""

    def __init__(
        self,
        repo: PAPSRepository,
        model_registry: ModelRegistry,
        harness_registry: HarnessRegistry,
        artifacts_root: Path,
    ) -> None:
        self.repo = repo
        self.models = model_registry
        self.harnesses = harness_registry
        self.matcher = SolutionMatcher()
        self.verifier = IndependentVerifier()
        self.guard = PermissionGuard(repo)
        self.artifacts_root = artifacts_root
        self.artifacts_root.mkdir(parents=True, exist_ok=True)

    async def execute_problem(
        self,
        problem_id: str,
        solution_id: str | None = None,
        auto_generate_if_no_match: bool = True,
        force_generate_new: bool = False,
        model_override: str | None = None,
        inject_initial_defect: bool = False,
        budget_limit_usd: float | None = None,
        max_retries: int | None = None,
    ) -> dict[str, Any]:
        problem = self.repo.get_problem(problem_id)
        if not problem:
            raise ValueError(f"Problem '{problem_id}' not found")
        user_profile = self.repo.get_user_profile(problem["user_id"])
        if not user_profile:
            raise ValueError(f"User '{problem['user_id']}' not found")

        logs: list[dict[str, Any]] = []
        improvement_history: list[dict[str, Any]] = []

        def log(level: str, stage: str, message: str, meta: dict[str, Any] | None = None) -> None:
            logs.append(
                {
                    "timestamp": utc_now(),
                    "level": level,
                    "stage": stage,
                    "message": message,
                    "meta": meta or {},
                }
            )

        # 1. Select existing solution or dynamically generate a customized new solution
        selection_mode = "explicit"
        selected_solution: dict[str, Any] | None = None
        if solution_id and not force_generate_new:
            selected_solution = self.repo.get_solution(solution_id)
            if not selected_solution:
                raise ValueError(f"Solution '{solution_id}' not found")
            log("info", "selection", f"指定された解決策「{selected_solution['name']}」(v{selected_solution['current_version']}) を使用")
        else:
            candidates = self.matcher.match(problem, user_profile, self.repo.list_solutions())
            best = candidates[0] if candidates else None
            if (not force_generate_new) and best and best["recommended_reuse"]:
                selection_mode = "reused"
                selected_solution = self.repo.get_solution(best["solution_id"])
                log(
                    "info",
                    "selection",
                    f"既存解決策「{selected_solution['name']}」を再利用選択 (総合スコア {best['total_score']:.2f}: 類似度 {best['similarity_score']:.2f} / 前提 {best['precondition_score']:.2f} / ユーザー適合 {best['user_fit_score']:.2f})",
                    {"match": best},
                )
            elif auto_generate_if_no_match or force_generate_new:
                selection_mode = "generated"
                gen_spec = generate_customized_solution(problem, user_profile, self.models, model_override=model_override)
                selected_solution = self.repo.create_solution(
                    name=gen_spec["name"],
                    description=gen_spec["description"],
                    graph=gen_spec["graph"],
                    domain_tags=gen_spec["domain_tags"],
                    origin="generated",
                    preconditions=gen_spec["preconditions"],
                    verification_spec=gen_spec["verification_spec"],
                    change_reason=f"問題「{problem['title']}」およびユーザー「{user_profile['name']}」の制約に適合する新規解決策を自動生成",
                    expected_effect="既存DBに適合解がない問題に対し、制約遵守の並列実行グラフを構築",
                    changed_by="orchestrator",
                )
                log(
                    "info",
                    "selection",
                    f"適合する既存解決策が存在しないため、ユーザー環境最適化済みの新規解決策「{selected_solution['name']}」を生成",
                    {"solution_id": selected_solution["id"]},
                )
            else:
                raise ValueError("No matching solution found and auto_generate_if_no_match is False")

        assert selected_solution is not None
        eff_budget = float(budget_limit_usd if budget_limit_usd is not None else problem["budget_limit_usd"])
        eff_retries = int(max_retries if max_retries is not None else problem["max_retries"])

        self.repo.update_problem_status(problem_id, "running", selected_solution["id"])
        execution = self.repo.create_execution(
            problem_id=problem_id,
            user_id=user_profile["id"],
            solution_id=selected_solution["id"],
            solution_version=selected_solution["current_version"],
            max_retries=eff_retries,
            budget_limit_usd=eff_budget,
        )
        exec_id = execution["id"]
        exec_start = time.perf_counter()

        total_cost = 0.0
        remediation_hints: list[str] = []
        final_status = "failed"
        final_output: dict[str, Any] = {}
        error_summary = ""
        current_version = selected_solution["current_version"]
        current_graph = selected_solution["graph"]

        # 2. Execution + Independent Verification + Self-Improvement Retry Loop
        max_attempts = eff_retries + 1
        for attempt in range(1, max_attempts + 1):
            log(
                "info",
                "orchestrator",
                f"試行 {attempt}/{max_attempts} を開始（解決策 v{current_version}, ノード数 {len(current_graph['nodes'])}）",
            )
            waves = build_execution_waves(current_graph)
            attempt_outputs: dict[str, Any] = {}
            attempt_task_runs: list[dict[str, Any]] = []
            attempt_dir = self.artifacts_root / exec_id / f"attempt_{attempt}"
            had_blocked = False
            had_fatal_error = False

            for wave_idx, wave_nodes in enumerate(waves):
                log(
                    "info",
                    "wave",
                    f"Wave {wave_idx} を並列実行開始: {', '.join(n['name'] for n in wave_nodes)}",
                    {"wave_index": wave_idx, "parallel_count": len(wave_nodes)},
                )
                coros = [
                    self._run_single_node(
                        execution_id=exec_id,
                        attempt_number=attempt,
                        wave_index=wave_idx,
                        node=node,
                        problem=problem,
                        user_profile=user_profile,
                        upstream_outputs={dep: attempt_outputs[dep] for dep in node.get("dependencies", []) if dep in attempt_outputs},
                        attempt_dir=attempt_dir,
                        remediation_hints=remediation_hints,
                        model_override=model_override,
                        inject_defect=(inject_initial_defect and attempt == 1),
                        budget_remaining=max(0.0, eff_budget - total_cost),
                    )
                    for node in wave_nodes
                ]
                results = await asyncio.gather(*coros)
                for node, task_run in zip(wave_nodes, results):
                    attempt_task_runs.append(task_run)
                    total_cost = round(total_cost + float(task_run["cost_usd"]), 6)
                    if task_run["status"] == "succeeded":
                        attempt_outputs[node["id"]] = task_run["output"]
                        log(
                            "info",
                            "task",
                            f"[完了] {node['name']} ({node['agent_role']} / {task_run['model_id']}) - {task_run['duration_ms']}ms",
                        )
                    elif task_run["status"] == "blocked":
                        had_blocked = True
                        error_summary = task_run["error_message"]
                        log("warning", "permission", f"[権限ブロック] {node['name']}: {task_run['error_message']}")
                    else:
                        had_fatal_error = True
                        error_summary = task_run["error_message"]
                        log("error", "task", f"[エラー] {node['name']}: {task_run['error_message']}")

                # Stop downstream waves if a required upstream node was blocked or failed
                if had_blocked or had_fatal_error:
                    break

            # Identify integrated deliverable output (prefer artifact_writer node, else last succeeded node)
            final_output = {}
            for tr in reversed(attempt_task_runs):
                if tr["status"] == "succeeded" and tr["harness_id"] == "artifact_writer":
                    final_output = tr["output"]
                    break
            if not final_output:
                for tr in reversed(attempt_task_runs):
                    if tr["status"] == "succeeded":
                        final_output = tr["output"]
                        break

            # 3. Independent Verification (strictly separate from executors!)
            verif = self.verifier.verify(problem, user_profile, attempt_task_runs, final_output)
            self.repo.record_verification_report(
                {
                    "execution_id": exec_id,
                    "attempt_number": attempt,
                    **verif,
                }
            )
            log(
                "info" if verif["passed"] else "warning",
                "verification",
                f"独立検証結果 (試行 {attempt}): {'合格' if verif['passed'] else '不合格'} / スコア {verif['score']:.2f} / 分類: {verif['failure_category']}",
                {"criteria_results": verif["criteria_results"]},
            )

            if verif["passed"]:
                final_status = "succeeded"
                error_summary = ""
                break

            # Handle non-retryable halts (Permission blocked / Model unavailable / Budget exhausted)
            if verif["failure_category"] == "permission_blocked":
                final_status = "blocked_permission"
                error_summary = verif["retry_plan"].get("summary", error_summary)
                log("warning", "governance", error_summary)
                break

            if verif["failure_category"] == "model_unavailable":
                final_status = "failed"
                error_summary = verif["retry_plan"].get("summary", error_summary)
                log("error", "model", error_summary)
                break

            if total_cost > eff_budget:
                final_status = "failed"
                error_summary = f"予算上限 (${eff_budget:.2f}) に到達したため再試行を停止しました"
                log("warning", "budget", error_summary)
                break

            if attempt >= max_attempts:
                final_status = "failed"
                error_summary = f"最大再試行回数 ({eff_retries}) に到達しても不変の成功判定基準を満たせませんでした"
                log("error", "retry", error_summary)
                break

            # 4. Self-Improvement Loop: Analyze Failure -> Mutate Graph (versioned!) -> Retry
            retry_plan = verif["retry_plan"]
            remediation_hints = list(retry_plan.get("remediation_hints", []))
            mut_prop = retry_plan.get("mutation_proposal", {})

            # Insert a dedicated RemediationSpecialistAgent before the final integrator node
            remed_node_id = f"n_remediation_a{attempt}"
            integrator_ids = [n["id"] for n in current_graph["nodes"] if n["harness_id"] == "artifact_writer"]
            upstream_for_remed = [
                n["id"]
                for n in current_graph["nodes"]
                if n["id"] not in integrator_ids and not n["id"].startswith("n_remediation_")
            ][-2:]

            new_graph, severity, req_approval = apply_graph_mutation(
                current_graph=current_graph,
                mutation_type="add_node",
                payload={
                    "id": remed_node_id,
                    "name": f"品質補強・欠落是正エージェント (試行{attempt}改善)",
                    "description": f"独立検証で検出された不合格要因（{verif['failure_category']}）を解消し、アクション項目・必須セクション・制約整合性を補完する",
                    "agent_role": "RemediationSpecialistAgent",
                    "model_id": model_override or "local:deterministic-planner-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": upstream_for_remed,
                    "insert_before": integrator_ids,
                    "required_capabilities": ["local_compute"],
                    "parameters": {"focus": "quality_and_remediation"},
                },
            )
            ver_rec = self.repo.add_solution_version(
                solution_id=selected_solution["id"],
                new_graph=new_graph,
                change_reason=mut_prop.get("reason", f"検証不合格({verif['failure_category']})に基づく自動グラフ修正"),
                expected_effect=mut_prop.get("expected_effect", "欠落要件を補完し次回の独立検証を合格させる"),
                changed_by="improvement_loop",
                change_severity=severity,
                require_approval=req_approval,
            )
            current_version = ver_rec["version_number"]
            current_graph = new_graph
            improvement_entry = {
                "from_attempt": attempt,
                "to_attempt": attempt + 1,
                "failure_category": verif["failure_category"],
                "fix_target": verif["fix_target"],
                "new_solution_version": current_version,
                "added_node_id": remed_node_id,
                "reason": ver_rec["change_reason"],
                "expected_effect": ver_rec["expected_effect"],
            }
            improvement_history.append(improvement_entry)
            log(
                "info",
                "improvement",
                f"自動改善ループ: 解決策グラフを v{current_version} へ更新しノード `{remed_node_id}` を追加して再実行します",
                improvement_entry,
            )

        total_duration_ms = max(1, int((time.perf_counter() - exec_start) * 1000))
        final_output["selection_mode"] = selection_mode

        self.repo.update_execution(
            exec_id,
            {
                "solution_version": current_version,
                "status": final_status,
                "attempt_count": attempt,
                "total_cost_usd": total_cost,
                "total_duration_ms": total_duration_ms,
                "final_output": final_output,
                "error_summary": error_summary,
                "logs": logs,
                "improvement_history": improvement_history,
                "finished_at": utc_now(),
            },
        )
        self.repo.update_problem_status(
            problem_id,
            "solved" if final_status == "succeeded" else "failed",
            selected_solution["id"],
        )
        self.repo.update_solution_stats(
            selected_solution["id"],
            succeeded=(final_status == "succeeded"),
            duration_ms=total_duration_ms,
            cost_usd=total_cost,
        )

        return self.repo.get_execution_detail(exec_id)  # type: ignore[return-value]

    async def _run_single_node(
        self,
        execution_id: str,
        attempt_number: int,
        wave_index: int,
        node: dict[str, Any],
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        upstream_outputs: dict[str, Any],
        attempt_dir: Path,
        remediation_hints: list[str],
        model_override: str | None,
        inject_defect: bool,
        budget_remaining: float,
    ) -> dict[str, Any]:
        started_at = utc_now()
        t0 = time.perf_counter()
        eff_node = dict(node)
        if model_override:
            eff_node["model_id"] = model_override
            if not model_override.startswith("local:") and "llm_api_call" not in eff_node["required_capabilities"]:
                eff_node["required_capabilities"] = list(eff_node["required_capabilities"]) + ["llm_api_call"]

        model_id = eff_node["model_id"]
        provider_kind = "deterministic" if model_id.startswith("local:") else "llm"

        # 1. Permission Gate BEFORE execution
        allowed, reason = self.guard.check_node(user_profile, execution_id, eff_node)
        if not allowed:
            dur = max(1, int((time.perf_counter() - t0) * 1000))
            return self.repo.record_task_run(
                {
                    "execution_id": execution_id,
                    "attempt_number": attempt_number,
                    "node_id": eff_node["id"],
                    "task_name": eff_node["name"],
                    "agent_role": eff_node["agent_role"],
                    "model_id": model_id,
                    "provider_kind": provider_kind,
                    "harness_id": eff_node["harness_id"],
                    "status": "blocked",
                    "dependencies": eff_node.get("dependencies", []),
                    "wave_index": wave_index,
                    "duration_ms": dur,
                    "cost_usd": 0.0,
                    "tokens_used": 0,
                    "output": {},
                    "error_message": reason,
                    "started_at": started_at,
                    "finished_at": utc_now(),
                }
            )

        # 2. Run Harness (in thread so blocking HTTP/disk IO runs genuinely in parallel across the wave!)
        try:
            harness = self.harnesses.get(eff_node["harness_id"])
            res = await asyncio.to_thread(
                harness.run,
                eff_node,
                self.models,
                problem,
                user_profile,
                upstream_outputs,
                attempt_dir,
                remediation_hints,
                inject_defect,
            )
            dur = max(1, int((time.perf_counter() - t0) * 1000))
            return self.repo.record_task_run(
                {
                    "execution_id": execution_id,
                    "attempt_number": attempt_number,
                    "node_id": eff_node["id"],
                    "task_name": eff_node["name"],
                    "agent_role": eff_node["agent_role"],
                    "model_id": model_id,
                    "provider_kind": res.provider_kind,
                    "harness_id": eff_node["harness_id"],
                    "status": "succeeded",
                    "dependencies": eff_node.get("dependencies", []),
                    "wave_index": wave_index,
                    "duration_ms": dur,
                    "cost_usd": res.cost_usd,
                    "tokens_used": res.tokens_used,
                    "output": res.output,
                    "error_message": "",
                    "started_at": started_at,
                    "finished_at": utc_now(),
                }
            )
        except (ModelUnavailableError, Exception) as exc:
            dur = max(1, int((time.perf_counter() - t0) * 1000))
            return self.repo.record_task_run(
                {
                    "execution_id": execution_id,
                    "attempt_number": attempt_number,
                    "node_id": eff_node["id"],
                    "task_name": eff_node["name"],
                    "agent_role": eff_node["agent_role"],
                    "model_id": model_id,
                    "provider_kind": provider_kind,
                    "harness_id": eff_node["harness_id"],
                    "status": "failed",
                    "dependencies": eff_node.get("dependencies", []),
                    "wave_index": wave_index,
                    "duration_ms": dur,
                    "cost_usd": 0.0,
                    "tokens_used": 0,
                    "output": {},
                    "error_message": str(exc),
                    "started_at": started_at,
                    "finished_at": utc_now(),
                }
            )
