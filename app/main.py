"""FastAPI application server for Personal Autonomous Problem Solver (PAPS)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analyzer import analyze_problem_text
from app.db import PAPSRepository
from app.harnesses import HarnessRegistry
from app.matcher import SolutionMatcher
from app.models import (
    ExecuteProblemRequest,
    GraphApprovalRequest,
    GraphMutationRequest,
    GraphRollbackRequest,
    PermissionPolicyUpdate,
    ProblemAnalyzeRequest,
    ProblemCreateRequest,
    RuntimeProviderConfigRequest,
    SolutionCreateRequest,
    UserContextItemCreate,
    UserContextItemUpdate,
    UserCreate,
)
from app.orchestrator import Orchestrator
from app.planner import apply_graph_mutation, rebuild_edges_from_dependencies, validate_dag
from app.providers import ModelRegistry, ModelUnavailableError


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    db_path: str | Path | None = None,
    artifacts_dir: str | Path | None = None,
    seed: bool = True,
) -> FastAPI:
    eff_db = Path(db_path or os.environ.get("PAPS_DB_PATH") or (BASE_DIR / "data" / "paps.db"))
    eff_artifacts = Path(artifacts_dir or os.environ.get("PAPS_ARTIFACTS_DIR") or (BASE_DIR / "artifacts"))

    repo = PAPSRepository(eff_db)
    if seed:
        repo.seed_if_empty()

    model_registry = ModelRegistry()
    harness_registry = HarnessRegistry()
    matcher = SolutionMatcher()
    orchestrator = Orchestrator(repo, model_registry, harness_registry, eff_artifacts)

    app = FastAPI(
        title="Personal Autonomous Problem Solver (PAPS)",
        version="0.1.0",
        description="個人専属・自律型問題解決システム 初期実働プロトタイプ",
    )

    # Expose internals on app.state for clean testability
    app.state.repo = repo
    app.state.models = model_registry
    app.state.harnesses = harness_registry
    app.state.orchestrator = orchestrator

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    # -----------------------------------------------------------------------
    # Health, Models, Harnesses, Analytics
    # -----------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        models = model_registry.list_all_models()
        return {
            "status": "ok",
            "db_path": str(eff_db),
            "available_deterministic_models": sum(1 for m in models if m.available and m.provider_kind == "deterministic"),
            "available_llm_models": sum(1 for m in models if m.available and m.provider_kind == "llm"),
        }

    @app.get("/api/models")
    def list_models() -> dict[str, Any]:
        return {"models": [m.to_dict() for m in model_registry.list_all_models()]}

    @app.post("/api/providers/configure")
    def configure_provider(req: RuntimeProviderConfigRequest) -> dict[str, Any]:
        model_registry.configure_runtime_provider(req.provider, api_key=req.api_key, base_url=req.base_url)
        return {
            "status": "updated",
            "provider": req.provider,
            "note": "認証情報はメモリ上にのみ保持され、ソースコードやDBには保存されません。",
            "models": [m.to_dict() for m in model_registry.list_all_models()],
        }

    @app.get("/api/harnesses")
    def list_harnesses() -> dict[str, Any]:
        return {"harnesses": harness_registry.list_harnesses()}

    @app.get("/api/analytics")
    def analytics() -> dict[str, Any]:
        data = repo.get_analytics()
        data["models"] = [m.to_dict() for m in model_registry.list_all_models()]
        return data

    # -----------------------------------------------------------------------
    # A. Users & Personal Context
    # -----------------------------------------------------------------------

    @app.get("/api/users")
    def list_users() -> dict[str, Any]:
        return {"users": [repo.get_user_profile(u["id"]) for u in repo.list_users()]}

    @app.post("/api/users")
    def create_user(req: UserCreate) -> dict[str, Any]:
        return repo.create_user(name=req.name, role=req.role)

    @app.get("/api/users/{user_id}")
    def get_user(user_id: str) -> dict[str, Any]:
        prof = repo.get_user_profile(user_id)
        if not prof:
            raise HTTPException(status_code=404, detail="User not found")
        return prof

    @app.post("/api/users/{user_id}/context")
    def add_user_context(user_id: str, req: UserContextItemCreate) -> dict[str, Any]:
        if not repo.get_user_profile(user_id):
            raise HTTPException(status_code=404, detail="User not found")
        return repo.add_user_context_item(
            user_id=user_id,
            category=req.category,
            key=req.key,
            value=req.value,
            source=req.source,
            confidence=req.confidence,
        )

    @app.patch("/api/users/{user_id}/context/{item_id}")
    def update_user_context(user_id: str, item_id: str, req: UserContextItemUpdate) -> dict[str, Any]:
        updated = repo.update_user_context_item(item_id, req.model_dump(exclude_none=True))
        if not updated:
            raise HTTPException(status_code=404, detail="Context item not found")
        return updated

    @app.delete("/api/users/{user_id}/context/{item_id}")
    def delete_user_context(user_id: str, item_id: str) -> dict[str, Any]:
        ok = repo.delete_user_context_item(item_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Context item not found")
        return {"deleted": True, "id": item_id}

    # -----------------------------------------------------------------------
    # E. Permissions & Audit Logs
    # -----------------------------------------------------------------------

    @app.get("/api/users/{user_id}/permissions")
    def list_permissions(user_id: str) -> dict[str, Any]:
        if not repo.get_user_profile(user_id):
            raise HTTPException(status_code=404, detail="User not found")
        return {"permissions": repo.list_permissions(user_id)}

    @app.put("/api/users/{user_id}/permissions/{capability}")
    def update_permission(user_id: str, capability: str, req: PermissionPolicyUpdate) -> dict[str, Any]:
        if not repo.get_user_profile(user_id):
            raise HTTPException(status_code=404, detail="User not found")
        updated = repo.update_permission(
            user_id=user_id,
            capability=capability,
            allowed=req.allowed,
            requires_approval=req.requires_approval,
            max_budget_usd=req.max_budget_usd,
        )
        return updated  # type: ignore[return-value]

    @app.get("/api/audit-logs")
    def list_audit_logs(user_id: str | None = None, limit: int = Query(default=100, le=500)) -> dict[str, Any]:
        return {"audit_logs": repo.list_permission_audit_logs(user_id=user_id, limit=limit)}

    # -----------------------------------------------------------------------
    # B. Problems & Analysis
    # -----------------------------------------------------------------------

    @app.post("/api/problems/analyze")
    def analyze_problem(req: ProblemAnalyzeRequest) -> dict[str, Any]:
        user_prof = repo.get_user_profile(req.user_id)
        if not user_prof:
            raise HTTPException(status_code=404, detail="User not found")
        try:
            structured = analyze_problem_text(
                raw_input=req.raw_input,
                user_profile=user_prof,
                model_registry=model_registry,
                model_id=req.model_id,
                clarifications=req.clarifications,
            )
        except ModelUnavailableError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        matches = matcher.match(structured, user_prof, repo.list_solutions())
        return {
            "analysis": structured,
            "solution_matches": matches,
        }

    @app.post("/api/problems")
    def create_problem(req: ProblemCreateRequest) -> dict[str, Any]:
        if not repo.get_user_profile(req.user_id):
            raise HTTPException(status_code=404, detail="User not found")
        payload = req.model_dump()
        payload["status"] = "needs_clarification" if payload["missing_info"] and not payload["clarifications"] else "analyzed"
        created = repo.create_problem(payload)
        user_prof = repo.get_user_profile(req.user_id)
        matches = matcher.match(created, user_prof, repo.list_solutions())  # type: ignore[arg-type]
        return {"problem": created, "solution_matches": matches}

    @app.get("/api/problems")
    def list_problems(user_id: str | None = None) -> dict[str, Any]:
        return {"problems": repo.list_problems(user_id=user_id)}

    @app.get("/api/problems/{problem_id}")
    def get_problem(problem_id: str) -> dict[str, Any]:
        prob = repo.get_problem(problem_id)
        if not prob:
            raise HTTPException(status_code=404, detail="Problem not found")
        user_prof = repo.get_user_profile(prob["user_id"])
        matches = matcher.match(prob, user_prof, repo.list_solutions()) if user_prof else []
        return {"problem": prob, "solution_matches": matches}

    @app.get("/api/problems/{problem_id}/matches")
    def get_problem_matches(problem_id: str) -> dict[str, Any]:
        prob = repo.get_problem(problem_id)
        if not prob:
            raise HTTPException(status_code=404, detail="Problem not found")
        user_prof = repo.get_user_profile(prob["user_id"])
        if not user_prof:
            raise HTTPException(status_code=404, detail="User not found")
        return {"matches": matcher.match(prob, user_prof, repo.list_solutions())}

    @app.post("/api/problems/{problem_id}/execute")
    async def execute_problem(problem_id: str, req: ExecuteProblemRequest) -> dict[str, Any]:
        try:
            detail = await orchestrator.execute_problem(
                problem_id=problem_id,
                solution_id=req.solution_id,
                auto_generate_if_no_match=req.auto_generate_if_no_match,
                force_generate_new=req.force_generate_new,
                model_override=req.model_override,
                inject_initial_defect=req.inject_initial_defect,
                budget_limit_usd=req.budget_limit_usd,
                max_retries=req.max_retries,
            )
            return detail
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -----------------------------------------------------------------------
    # C. Solutions & Versioned Graph Mutations
    # -----------------------------------------------------------------------

    @app.get("/api/solutions")
    def list_solutions() -> dict[str, Any]:
        return {"solutions": repo.list_solutions()}

    @app.post("/api/solutions")
    def create_solution(req: SolutionCreateRequest) -> dict[str, Any]:
        graph = rebuild_edges_from_dependencies(req.graph.model_dump())
        ok, msg = validate_dag(graph)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return repo.create_solution(
            name=req.name,
            description=req.description,
            graph=graph,
            domain_tags=req.domain_tags,
            origin=req.origin,
            preconditions=req.preconditions.model_dump(),
            verification_spec=req.verification_spec,
        )

    @app.get("/api/solutions/{solution_id}")
    def get_solution(solution_id: str) -> dict[str, Any]:
        sol = repo.get_solution(solution_id)
        if not sol:
            raise HTTPException(status_code=404, detail="Solution not found")
        return sol

    @app.post("/api/solutions/{solution_id}/mutate")
    def mutate_solution_graph(solution_id: str, req: GraphMutationRequest) -> dict[str, Any]:
        sol = repo.get_solution(solution_id)
        if not sol:
            raise HTTPException(status_code=404, detail="Solution not found")
        try:
            new_graph, severity, require_approval = apply_graph_mutation(
                current_graph=sol["graph"],
                mutation_type=req.mutation_type,
                payload=req.payload,
                force_major=req.force_major,
            )
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        version = repo.add_solution_version(
            solution_id=solution_id,
            new_graph=new_graph,
            change_reason=req.reason,
            expected_effect=req.expected_effect,
            changed_by=req.changed_by,
            change_severity=severity,
            require_approval=require_approval,
        )
        updated_sol = repo.get_solution(solution_id)
        return {
            "version": version,
            "requires_human_approval": require_approval,
            "solution": updated_sol,
        }

    @app.post("/api/solutions/{solution_id}/versions/{version_number}/review")
    def review_solution_version(solution_id: str, version_number: int, req: GraphApprovalRequest) -> dict[str, Any]:
        res = repo.review_solution_version(
            solution_id=solution_id,
            version_number=version_number,
            approve=req.approve,
            reviewer_note=req.reviewer_note,
        )
        if not res:
            raise HTTPException(status_code=404, detail="Solution version not found")
        return {"version": res, "solution": repo.get_solution(solution_id)}

    @app.post("/api/solutions/{solution_id}/rollback")
    def rollback_solution(solution_id: str, req: GraphRollbackRequest) -> dict[str, Any]:
        res = repo.rollback_solution_version(
            solution_id=solution_id,
            target_version=req.target_version,
            reason=req.reason,
        )
        if not res:
            raise HTTPException(status_code=404, detail="Target version not found")
        return {"version": res, "solution": repo.get_solution(solution_id)}

    # -----------------------------------------------------------------------
    # D. Executions
    # -----------------------------------------------------------------------

    @app.get("/api/executions")
    def list_executions(limit: int = Query(default=50, le=200)) -> dict[str, Any]:
        return {"executions": repo.list_executions(limit=limit)}

    @app.get("/api/executions/{execution_id}")
    def get_execution(execution_id: str) -> dict[str, Any]:
        ex = repo.get_execution_detail(execution_id)
        if not ex:
            raise HTTPException(status_code=404, detail="Execution not found")
        return ex

    return app


app = create_app()
