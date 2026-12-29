"""Core Pydantic data structures for Personal Autonomous Problem Solver (PAPS).

Defines the 4 foundational entities (User, Problem, Solution, Execution) plus
graph versioning, verification, and permission governance schemas.
"""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# A. User & Personal Context
# ---------------------------------------------------------------------------

ContextCategory = Literal[
    "goal",
    "preference",
    "skill",
    "environment_tool",
    "constraint",
    "permission_note",
]

ContextSource = Literal[
    "user_declared",
    "verified_observation",
    "system_default",
    "ai_suggested",
]

ContextStatus = Literal["active", "pending_approval", "rejected"]


class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    role: str = Field(default="Personal User", max_length=160)


class UserContextItemCreate(BaseModel):
    category: ContextCategory
    key: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1, max_length=2000)
    source: ContextSource = "user_declared"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class UserContextItemUpdate(BaseModel):
    key: str | None = None
    value: str | None = None
    source: ContextSource | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: ContextStatus | None = None


class UserContextItem(BaseModel):
    id: str
    user_id: str
    category: ContextCategory
    key: str
    value: str
    source: ContextSource
    confidence: float
    status: ContextStatus
    updated_at: str


class UserProfile(BaseModel):
    id: str
    name: str
    role: str
    created_at: str
    updated_at: str
    context_items: list[UserContextItem] = Field(default_factory=list)
    pending_suggestions: list[UserContextItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# B. Problem
# ---------------------------------------------------------------------------

PriorityLevel = Literal["low", "medium", "high", "critical"]


class SuccessCriterion(BaseModel):
    id: str
    description: str
    check_type: Literal[
        "required_section",
        "required_keywords",
        "artifact_exists",
        "constraint_compliance",
        "min_action_items",
        "no_blocked_tasks",
        "custom_rule",
    ] = "required_keywords"
    target: str = ""
    immutable: bool = True


class ProblemAnalyzeRequest(BaseModel):
    user_id: str
    raw_input: str = Field(..., min_length=3)
    model_id: str | None = None
    clarifications: dict[str, str] = Field(default_factory=dict)


class ProblemCreateRequest(BaseModel):
    user_id: str
    title: str
    raw_input: str
    definition: str
    objective: str
    priority: PriorityLevel = "medium"
    deadline: str | None = None
    constraints: list[str] = Field(default_factory=list)
    success_criteria: list[SuccessCriterion] = Field(default_factory=list)
    required_work: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    clarifications: dict[str, str] = Field(default_factory=dict)
    budget_limit_usd: float = Field(default=1.0, ge=0.0)
    max_retries: int = Field(default=2, ge=0, le=5)


# ---------------------------------------------------------------------------
# C. Solution & Execution Graph
# ---------------------------------------------------------------------------

class TaskNode(BaseModel):
    id: str
    name: str
    description: str
    agent_role: str
    model_id: str
    harness_id: str
    dependencies: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=lambda: ["local_compute"])
    expected_output: str = ""
    completion_condition: str = ""
    deadline_seconds: int = Field(default=60, ge=5, le=3600)
    retry_limit: int = Field(default=1, ge=0, le=3)
    parameters: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: str
    target: str
    label: str = "depends_on"


class ExecutionGraph(BaseModel):
    nodes: list[TaskNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class SolutionPreconditions(BaseModel):
    required_tools: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    incompatible_constraints: list[str] = Field(default_factory=list)


class SolutionCreateRequest(BaseModel):
    name: str
    description: str
    domain_tags: list[str] = Field(default_factory=list)
    origin: Literal["seed", "reused", "generated"] = "generated"
    preconditions: SolutionPreconditions = Field(default_factory=SolutionPreconditions)
    verification_spec: list[str] = Field(default_factory=list)
    graph: ExecutionGraph


class GraphMutationRequest(BaseModel):
    mutation_type: Literal[
        "add_node",
        "remove_node",
        "split_node",
        "merge_nodes",
        "swap_model",
        "swap_harness",
        "update_dependencies",
        "replace_graph",
    ]
    reason: str = Field(..., min_length=3)
    expected_effect: str = Field(..., min_length=3)
    changed_by: Literal["user", "orchestrator", "improvement_loop"] = "user"
    payload: dict[str, Any] = Field(default_factory=dict)
    force_major: bool = False


class GraphApprovalRequest(BaseModel):
    approve: bool
    reviewer_note: str = ""


class GraphRollbackRequest(BaseModel):
    target_version: int
    reason: str = "Rollback requested by user"


# ---------------------------------------------------------------------------
# D. Execution & Verification
# ---------------------------------------------------------------------------

class ExecuteProblemRequest(BaseModel):
    solution_id: str | None = None
    auto_generate_if_no_match: bool = True
    force_generate_new: bool = False
    model_override: str | None = None
    inject_initial_defect: bool = False
    budget_limit_usd: float | None = None
    max_retries: int | None = None


# ---------------------------------------------------------------------------
# E. Permissions & Provider Configuration
# ---------------------------------------------------------------------------

class PermissionPolicyUpdate(BaseModel):
    allowed: bool
    requires_approval: bool = False
    max_budget_usd: float = Field(default=1.0, ge=0.0)


class RuntimeProviderConfigRequest(BaseModel):
    provider: Literal["openai", "gemini", "anthropic", "ollama"]
    api_key: str | None = None
    base_url: str | None = None
