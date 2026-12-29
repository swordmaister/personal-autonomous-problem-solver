# Personal Autonomous Problem Solver (PAPS) — System Architecture & Design

## 1. Phase 1: Environment Investigation Summary

- **OS / Runtime**: Ubuntu 24.04 Linux (`antigravity` user), Python 3.12.16, Node.js v22.23.5, SQLite 3.50.6.
- **Pre-installed Libraries**: FastAPI 0.163.2, Pydantic 2.14.3, Uvicorn 0.54.0, Python stdlib (`sqlite3`, `asyncio`, `unittest`, `urllib`, `json`, `math`).
- **Available LLM APIs at Investigation Time**:
  - `OPENAI_API_KEY`: Not configured
  - `GEMINI_API_KEY`: Not configured
  - `ANTHROPIC_API_KEY`: Not configured
  - Local `ollama`: Not installed
- **Design Consequence (Strict Honesty Principle)**:
  - The system MUST NEVER fabricate dummy LLM output or pretend a deterministic engine is a live LLM.
  - Every `ModelProvider` reports live availability (`available: true/false`, `kind: "llm" | "deterministic"`).
  - Unconfigured external LLM models return explicit `ModelUnavailableError` if selected; they never return fake text.
  - Real, transparent local deterministic engines (`local:deterministic-analyzer-v1`, `local:deterministic-planner-v1`, `local:deterministic-executor-v1`, `local:deterministic-verifier-v1`) execute genuine structured analysis, context-aware DAG planning, sandboxed artifact synthesis, and strict rule-based independent verification right out of the box—and external LLM providers (`openai`, `gemini`, `anthropic`, `ollama`) plug into the exact same `ModelProvider` interface whenever credentials/endpoints are provided.

## 2. Technology Selection & Rationale

| Layer | Choice | Rationale |
|---|---|---|
| Backend API & Orchestrator | Python 3.12 + FastAPI + Pydantic v2 | Already installed (zero install fragility), strict typed schemas, native `asyncio` for parallel DAG execution, trivial future integration with Python AI/vector/graph ecosystems. |
| Persistence | SQLite3 (`data/paps.db`) behind Repository interfaces | Local ACID storage with relational foreign keys across User / Problem / Solution / Execution. Abstracted via `StorageRepository` and `SolutionMatcher` so migrating to PostgreSQL, pgvector/Qdrant, or Neo4j requires replacing only the repository/matcher implementation. |
| Model Layer | `ModelProvider` ABC + `ModelRegistry` | Model-agnostic interface supporting `local-deterministic`, `openai`, `gemini`, `anthropic`, and `ollama` via pure HTTP/stdlib—no vendor SDK lock-in and no secrets in source code. |
| Harness Layer | `ExecutionHarness` ABC + `HarnessRegistry` | Swappable execution harnesses (`structured_synthesis`, `artifact_writer`, `data_computation`, `external_action_gateway`, `independent_verifier`) decoupled from models. |
| Frontend UI | Vanilla HTML5 + Vanilla CSS + ES Modules JS + Custom SVG DAG | Fast, zero-build-step, responsive, interactive graph visualization, directly backed by real REST API state. |

## 3. Core Data Model (4 Interlinked Entities + Governance)

### A. `User` & `UserContextItem`
- `users`: `id`, `name`, `role`, `created_at`, `updated_at`
- `user_context_items`:
  - `id`, `user_id` (FK -> `users.id`)
  - `category`: `goal | preference | skill | environment_tool | constraint | permission_note`
  - `key`, `value` (structured text/JSON)
  - `source`: `user_declared | verified_observation | system_default | ai_suggested`
  - `confidence`: `0.0 - 1.0`
  - `status`: `active | pending_approval | rejected`
  - `updated_at`
  - **Safeguard**: AI-suggested items are ALWAYS stored with `status = "pending_approval"` and are NEVER used as ground-truth facts unless explicitly approved by the user.

### B. `Problem`
- `problems`:
  - `id`, `user_id` (FK -> `users.id`)
  - `title`, `raw_input` (original natural language)
  - `definition`, `objective` (**immutable once locked**), `priority` (`low|medium|high|critical`), `deadline`
  - `constraints_json` (**immutable mandatory user constraints**)
  - `success_criteria_json` (**immutable verification criteria**)
  - `required_work_json`, `missing_info_json`, `clarifications_json`
  - `budget_limit_usd`, `max_retries`
  - `status`: `draft | needs_clarification | analyzed | running | solved | failed`
  - `selected_solution_id` (FK -> `solutions.id`, nullable)
  - `created_at`, `updated_at`

### C. `Solution` & `SolutionVersion`
- `solutions`:
  - `id`, `name`, `description`, `domain_tags_json`
  - `origin`: `seed | reused | generated`
  - `preconditions_json` (required tools, constraints compatibility, skill assumptions)
  - `required_agents_json`, `required_models_json`, `required_tools_json`
  - `verification_spec_json` (how independent verifier checks results)
  - `current_version`, `graph_json` (nodes & directed edges)
  - `total_runs`, `success_count`, `success_rate`, `avg_duration_ms`, `avg_cost_usd`
  - `created_at`, `updated_at`
- `solution_versions`:
  - `id`, `solution_id` (FK -> `solutions.id`)
  - `version_number`
  - `graph_json` (snapshot for rollback)
  - `change_reason`, `expected_effect`, `changed_by` (`user | orchestrator | improvement_loop`)
  - `change_severity`: `minor | major`
  - `approval_status`: `applied | pending_approval | rejected | rolled_back`
  - `created_at`

### D. `Execution`, `TaskRun`, `VerificationReport`, `GraphMutation`
- `executions`:
  - `id`, `problem_id` (FK -> `problems.id`), `user_id` (FK -> `users.id`), `solution_id` (FK -> `solutions.id`)
  - `solution_version`, `status` (`pending | running | verifying | retrying | succeeded | failed | blocked_permission | waiting_approval`)
  - `attempt_count`, `max_retries`, `budget_limit_usd`, `total_cost_usd`, `total_duration_ms`
  - `final_output_json`, `error_summary`, `logs_json`, `improvement_history_json`
  - `started_at`, `finished_at`
- `task_runs`:
  - `id`, `execution_id` (FK -> `executions.id`), `attempt_number`, `node_id`, `task_name`
  - `agent_role`, `model_id`, `provider_kind`, `harness_id`
  - `status` (`pending | running | succeeded | failed | blocked | skipped`)
  - `dependencies_json`, `wave_index` (parallel execution batch)
  - `duration_ms`, `cost_usd`, `tokens_used`
  - `output_json`, `error_message`, `started_at`, `finished_at`
- `verification_reports`:
  - `id`, `execution_id`, `attempt_number`, `verifier_agent`, `verifier_model_id`
  - `passed` (bool), `score` (0.0-1.0)
  - `criteria_results_json` (per-criterion pass/fail + evidence)
  - `failure_category` (`none | missing_requirement | constraint_violation | execution_error | permission_blocked | quality_gap | model_unavailable`)
  - `fix_target`, `retry_plan_json`
  - `created_at`

### E. Governance: `PermissionPolicy` & `PermissionAuditLog`
- `permission_policies`:
  - `id`, `user_id`, `capability` (e.g., `workspace_read`, `workspace_write`, `local_compute`, `external_http`, `send_email`, `shell_exec`, `git_push`, `payment_action`)
  - `allowed` (bool), `requires_approval` (bool), `max_budget_usd`, `description`, `updated_at`
- `permission_audit_logs`:
  - `id`, `user_id`, `execution_id`, `node_id`, `capability`, `action_detail`, `decision` (`allowed | denied | approval_required`), `reason`, `created_at`

## 4. Objective vs. Means Separation (Graph Mutation Governance)

### Strictly Immutable (Locked in `Problem` & `PermissionPolicy`)
1. Final `objective` of the problem
2. User-specified mandatory `constraints`
3. `budget_limit_usd`, `max_retries`, and `permission_policies`
4. Security boundaries (sandboxed paths, denied capabilities)
5. `success_criteria` (acceptance criteria — the verifier and self-improvement loop are programmatically prevented from relaxing or editing `success_criteria`!)

### Mutable Means (Versioned in `Solution` & `SolutionVersion`)
- Task decomposition (splitting a node into parallel/sequential subtasks) & merging
- Adding/removing agents
- Swapping model or harness on any node
- Reordering dependencies & enabling parallel waves
- Adjusting retry policies or recovery steps

### Major vs. Minor Graph Changes
- **Minor changes** (e.g., adding a missing coverage subtask, swapping to an approved local harness, increasing detail focus during self-improvement within budget/permissions) are recorded with `change_reason` + `expected_effect`, snapshotted to a new `SolutionVersion`, and applied.
- **Major changes** (e.g., adding external capabilities, exceeding cost estimate threshold, deleting a core verification/compliance step, changing >50% of graph topology) are created with `approval_status = "pending_approval"` and require explicit human approval before activation. Any version can be rolled back to a previous `SolutionVersion`.

## 5. Solution Matching Algorithm (Vector/Graph-DB Ready)

`SolutionMatcher` evaluates candidate solutions along 3 orthogonal axes:
1. **Semantic / Lexical Similarity (`0.0 - 1.0`)**: Token + Japanese character-bigram + domain tag Jaccard/TF-IDF similarity (pluggable `EmbeddingBackend` interface ready for vector DB swap).
2. **Precondition Compatibility (`0.0 - 1.0`)**: Checks whether required tools/environments and constraints are satisfied by the problem & user.
3. **User Context Fit (`0.0 - 1.0`)**: Evaluates match against the user's active skills, preferences, available environment/tools, constraints, and historical success rate (`success_rate`).

Combined score = `0.45 * similarity + 0.30 * precondition_score + 0.25 * user_fit`, penalized if any hard constraint conflicts or required capability is denied by `PermissionPolicy`.
- Threshold `>= 0.52` and no hard precondition conflict -> **Recommend Reuse** (still adapts node parameters to user context without breaking the proven graph).
- Below threshold or hard conflict -> **Generate New Solution** customized to the user's skills, tools, constraints, and permissions.

## 6. Execution & Independent Verification Loop

1. **Topological Wave Scheduler**: Validates DAG (rejects cycles), groups independent nodes into parallel waves (`wave_index = 0, 1, 2, ...`), and executes each wave concurrently via `asyncio.gather`.
2. **Permission Gate**: Before any task executes a capability, `PermissionGuard.check()` validates against `permission_policies` and logs to `permission_audit_logs`. Denied capabilities abort that task immediately (`status = blocked`) and never execute.
3. **Independent Verification**: After synthesis completes, a separate `VerifierAgent` (never the executor agent!) inspects the integrated deliverable strictly against the Problem's immutable `success_criteria` and `constraints`.
4. **Root-Cause Analysis & Self-Improvement Retry**:
   - If verification fails AND `attempt < max_retries` AND `spent_cost < budget_limit_usd`:
     1. Classify `failure_category`
     2. Identify `fix_target` (which node/agent/harness/gap caused failure)
     3. Generate a mutated `SolutionVersion` (e.g., inject remediation/compliance agent node, split overloaded node, or switch harness/model) with recorded `change_reason` and `expected_effect`
     4. Re-execute the updated DAG
     5. Re-verify independently against the **exact same unmodified criteria**
   - If criteria pass, record success, update `Solution.success_rate`, and persist full metrics for future reuse & analytics.
