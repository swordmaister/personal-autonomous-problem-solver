"""SQLite repository layer for Personal Autonomous Problem Solver (PAPS).

Designed behind clean repository methods so the storage backend (SQLite)
can later be swapped for PostgreSQL, pgvector, or a Graph DB without altering
the orchestrator, planner, or verifier logic.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


DEFAULT_PERMISSIONS: list[dict[str, Any]] = [
    {
        "capability": "workspace_read",
        "allowed": True,
        "requires_approval": False,
        "max_budget_usd": 0.0,
        "description": "ローカルのワークスペースおよび成果物ディレクトリの読み取り",
    },
    {
        "capability": "workspace_write",
        "allowed": True,
        "requires_approval": False,
        "max_budget_usd": 0.0,
        "description": "サンドボックス成果物ディレクトリへのファイル生成・保存",
    },
    {
        "capability": "local_compute",
        "allowed": True,
        "requires_approval": False,
        "max_budget_usd": 1.0,
        "description": "ローカル分析・計画・計算・独立検証エンジンの実行",
    },
    {
        "capability": "llm_api_call",
        "allowed": True,
        "requires_approval": False,
        "max_budget_usd": 1.0,
        "description": "設定済みの外部LLM API / ローカルOllamaモデルの呼び出し",
    },
    {
        "capability": "external_http",
        "allowed": False,
        "requires_approval": True,
        "max_budget_usd": 0.0,
        "description": "外部Webサイトや外部APIへのHTTP送信（デフォルト禁止）",
    },
    {
        "capability": "send_email",
        "allowed": False,
        "requires_approval": True,
        "max_budget_usd": 0.0,
        "description": "外部へのメール送信・通知送信（デフォルト禁止）",
    },
    {
        "capability": "shell_exec",
        "allowed": False,
        "requires_approval": True,
        "max_budget_usd": 0.0,
        "description": "任意のシェルコマンド実行（デフォルト禁止）",
    },
    {
        "capability": "git_push",
        "allowed": False,
        "requires_approval": True,
        "max_budget_usd": 0.0,
        "description": "リモートリポジトリへのPushやPR公開（デフォルト禁止）",
    },
    {
        "capability": "payment_action",
        "allowed": False,
        "requires_approval": True,
        "max_budget_usd": 0.0,
        "description": "決済・課金・購入を伴う外部操作（デフォルト禁止）",
    },
]


class PAPSRepository:
    """Relational SQLite persistence for User, Problem, Solution, Execution, Governance."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Personal User',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_context_items (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    source TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    status TEXT NOT NULL DEFAULT 'active',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS permission_policies (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    capability TEXT NOT NULL,
                    allowed INTEGER NOT NULL DEFAULT 0,
                    requires_approval INTEGER NOT NULL DEFAULT 1,
                    max_budget_usd REAL NOT NULL DEFAULT 0.0,
                    description TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, capability)
                );

                CREATE TABLE IF NOT EXISTS problems (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    raw_input TEXT NOT NULL,
                    definition TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    deadline TEXT,
                    constraints_json TEXT NOT NULL DEFAULT '[]',
                    success_criteria_json TEXT NOT NULL DEFAULT '[]',
                    required_work_json TEXT NOT NULL DEFAULT '[]',
                    missing_info_json TEXT NOT NULL DEFAULT '[]',
                    clarifications_json TEXT NOT NULL DEFAULT '{}',
                    budget_limit_usd REAL NOT NULL DEFAULT 1.0,
                    max_retries INTEGER NOT NULL DEFAULT 2,
                    status TEXT NOT NULL DEFAULT 'analyzed',
                    selected_solution_id TEXT REFERENCES solutions(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS solutions (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    domain_tags_json TEXT NOT NULL DEFAULT '[]',
                    origin TEXT NOT NULL DEFAULT 'generated',
                    preconditions_json TEXT NOT NULL DEFAULT '{}',
                    required_agents_json TEXT NOT NULL DEFAULT '[]',
                    required_models_json TEXT NOT NULL DEFAULT '[]',
                    required_tools_json TEXT NOT NULL DEFAULT '[]',
                    verification_spec_json TEXT NOT NULL DEFAULT '[]',
                    current_version INTEGER NOT NULL DEFAULT 1,
                    graph_json TEXT NOT NULL,
                    total_runs INTEGER NOT NULL DEFAULT 0,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    success_rate REAL NOT NULL DEFAULT 0.0,
                    avg_duration_ms REAL NOT NULL DEFAULT 0.0,
                    avg_cost_usd REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS solution_versions (
                    id TEXT PRIMARY KEY,
                    solution_id TEXT NOT NULL REFERENCES solutions(id) ON DELETE CASCADE,
                    version_number INTEGER NOT NULL,
                    graph_json TEXT NOT NULL,
                    change_reason TEXT NOT NULL,
                    expected_effect TEXT NOT NULL,
                    changed_by TEXT NOT NULL,
                    change_severity TEXT NOT NULL DEFAULT 'minor',
                    approval_status TEXT NOT NULL DEFAULT 'applied',
                    reviewer_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS executions (
                    id TEXT PRIMARY KEY,
                    problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    solution_id TEXT NOT NULL REFERENCES solutions(id) ON DELETE CASCADE,
                    solution_version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 2,
                    budget_limit_usd REAL NOT NULL DEFAULT 1.0,
                    total_cost_usd REAL NOT NULL DEFAULT 0.0,
                    total_duration_ms INTEGER NOT NULL DEFAULT 0,
                    final_output_json TEXT NOT NULL DEFAULT '{}',
                    error_summary TEXT NOT NULL DEFAULT '',
                    logs_json TEXT NOT NULL DEFAULT '[]',
                    improvement_history_json TEXT NOT NULL DEFAULT '[]',
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS task_runs (
                    id TEXT PRIMARY KEY,
                    execution_id TEXT NOT NULL REFERENCES executions(id) ON DELETE CASCADE,
                    attempt_number INTEGER NOT NULL,
                    node_id TEXT NOT NULL,
                    task_name TEXT NOT NULL,
                    agent_role TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    provider_kind TEXT NOT NULL,
                    harness_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    wave_index INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    output_json TEXT NOT NULL DEFAULT '{}',
                    error_message TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS verification_reports (
                    id TEXT PRIMARY KEY,
                    execution_id TEXT NOT NULL REFERENCES executions(id) ON DELETE CASCADE,
                    attempt_number INTEGER NOT NULL,
                    verifier_agent TEXT NOT NULL,
                    verifier_model_id TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    score REAL NOT NULL,
                    criteria_results_json TEXT NOT NULL DEFAULT '[]',
                    failure_category TEXT NOT NULL DEFAULT 'none',
                    fix_target TEXT NOT NULL DEFAULT '',
                    retry_plan_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS permission_audit_logs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    execution_id TEXT,
                    node_id TEXT,
                    capability TEXT NOT NULL,
                    action_detail TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # -----------------------------------------------------------------------
    # Users & Personal Context
    # -----------------------------------------------------------------------

    def list_users(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]

    def create_user(self, name: str, role: str = "Personal User", user_id: str | None = None) -> dict[str, Any]:
        uid = user_id or new_id("usr")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO users (id, name, role, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (uid, name, role, now, now),
            )
            for perm in DEFAULT_PERMISSIONS:
                conn.execute(
                    """
                    INSERT INTO permission_policies
                        (id, user_id, capability, allowed, requires_approval, max_budget_usd, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id("prm"),
                        uid,
                        perm["capability"],
                        1 if perm["allowed"] else 0,
                        1 if perm["requires_approval"] else 0,
                        perm["max_budget_usd"],
                        perm["description"],
                        now,
                    ),
                )
        return self.get_user_profile(uid)  # type: ignore[return-value]

    def get_user_profile(self, user_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            items = conn.execute(
                "SELECT * FROM user_context_items WHERE user_id = ? ORDER BY category, updated_at DESC",
                (user_id,),
            ).fetchall()
            all_items = [dict(i) for i in items]
            active = [i for i in all_items if i["status"] == "active"]
            pending = [i for i in all_items if i["status"] == "pending_approval"]
            perms = conn.execute(
                "SELECT * FROM permission_policies WHERE user_id = ? ORDER BY capability ASC",
                (user_id,),
            ).fetchall()
            history_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM executions WHERE user_id = ?",
                (user_id,),
            ).fetchone()["cnt"]
            return {
                **dict(row),
                "context_items": active,
                "pending_suggestions": pending,
                "permissions": [
                    {
                        **dict(p),
                        "allowed": bool(p["allowed"]),
                        "requires_approval": bool(p["requires_approval"]),
                    }
                    for p in perms
                ],
                "execution_count": history_count,
            }

    def add_user_context_item(
        self,
        user_id: str,
        category: str,
        key: str,
        value: str,
        source: str = "user_declared",
        confidence: float = 1.0,
    ) -> dict[str, Any]:
        # Safeguard: AI-suggested context can NEVER be activated without user confirmation.
        status = "pending_approval" if source == "ai_suggested" else "active"
        item_id = new_id("ctx")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO user_context_items
                    (id, user_id, category, key, value, source, confidence, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (item_id, user_id, category, key, value, source, confidence, status, now),
            )
            conn.execute("UPDATE users SET updated_at = ? WHERE id = ?", (now, user_id))
            row = conn.execute("SELECT * FROM user_context_items WHERE id = ?", (item_id,)).fetchone()
            return dict(row)

    def update_user_context_item(self, item_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed_fields = {"key", "value", "source", "confidence", "status"}
        clean = {k: v for k, v in updates.items() if k in allowed_fields and v is not None}
        if not clean:
            return None
        clean["updated_at"] = utc_now()
        set_clause = ", ".join(f"{k} = ?" for k in clean)
        params = list(clean.values()) + [item_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE user_context_items SET {set_clause} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM user_context_items WHERE id = ?", (item_id,)).fetchone()
            return dict(row) if row else None

    def delete_user_context_item(self, item_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM user_context_items WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    # -----------------------------------------------------------------------
    # Permissions & Audit Log
    # -----------------------------------------------------------------------

    def list_permissions(self, user_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM permission_policies WHERE user_id = ? ORDER BY capability ASC",
                (user_id,),
            ).fetchall()
            return [
                {
                    **dict(r),
                    "allowed": bool(r["allowed"]),
                    "requires_approval": bool(r["requires_approval"]),
                }
                for r in rows
            ]

    def update_permission(
        self,
        user_id: str,
        capability: str,
        allowed: bool,
        requires_approval: bool,
        max_budget_usd: float,
    ) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            cur = conn.execute(
                """
                UPDATE permission_policies
                SET allowed = ?, requires_approval = ?, max_budget_usd = ?, updated_at = ?
                WHERE user_id = ? AND capability = ?
                """,
                (1 if allowed else 0, 1 if requires_approval else 0, max_budget_usd, now, user_id, capability),
            )
            if cur.rowcount == 0:
                conn.execute(
                    """
                    INSERT INTO permission_policies
                        (id, user_id, capability, allowed, requires_approval, max_budget_usd, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id("prm"),
                        user_id,
                        capability,
                        1 if allowed else 0,
                        1 if requires_approval else 0,
                        max_budget_usd,
                        capability,
                        now,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM permission_policies WHERE user_id = ? AND capability = ?",
                (user_id, capability),
            ).fetchone()
            return (
                {
                    **dict(row),
                    "allowed": bool(row["allowed"]),
                    "requires_approval": bool(row["requires_approval"]),
                }
                if row
                else None
            )

    def record_permission_audit(
        self,
        user_id: str,
        capability: str,
        action_detail: str,
        decision: str,
        reason: str,
        execution_id: str | None = None,
        node_id: str | None = None,
    ) -> dict[str, Any]:
        aid = new_id("aud")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO permission_audit_logs
                    (id, user_id, execution_id, node_id, capability, action_detail, decision, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, user_id, execution_id, node_id, capability, action_detail, decision, reason, now),
            )
            row = conn.execute("SELECT * FROM permission_audit_logs WHERE id = ?", (aid,)).fetchone()
            return dict(row)

    def list_permission_audit_logs(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if user_id:
                rows = conn.execute(
                    "SELECT * FROM permission_audit_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM permission_audit_logs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    # -----------------------------------------------------------------------
    # Problems
    # -----------------------------------------------------------------------

    def _deserialize_problem(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["constraints"] = json.loads(d.pop("constraints_json"))
        d["success_criteria"] = json.loads(d.pop("success_criteria_json"))
        d["required_work"] = json.loads(d.pop("required_work_json"))
        d["missing_info"] = json.loads(d.pop("missing_info_json"))
        d["clarifications"] = json.loads(d.pop("clarifications_json"))
        return d

    def create_problem(self, data: dict[str, Any]) -> dict[str, Any]:
        pid = data.get("id") or new_id("prb")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO problems (
                    id, user_id, title, raw_input, definition, objective, priority, deadline,
                    constraints_json, success_criteria_json, required_work_json, missing_info_json,
                    clarifications_json, budget_limit_usd, max_retries, status, selected_solution_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    data["user_id"],
                    data["title"],
                    data["raw_input"],
                    data["definition"],
                    data["objective"],
                    data.get("priority", "medium"),
                    data.get("deadline"),
                    json.dumps(data.get("constraints", []), ensure_ascii=False),
                    json.dumps(data.get("success_criteria", []), ensure_ascii=False),
                    json.dumps(data.get("required_work", []), ensure_ascii=False),
                    json.dumps(data.get("missing_info", []), ensure_ascii=False),
                    json.dumps(data.get("clarifications", {}), ensure_ascii=False),
                    float(data.get("budget_limit_usd", 1.0)),
                    int(data.get("max_retries", 2)),
                    data.get("status", "analyzed"),
                    data.get("selected_solution_id"),
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM problems WHERE id = ?", (pid,)).fetchone()
            return self._deserialize_problem(row)

    def get_problem(self, problem_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM problems WHERE id = ?", (problem_id,)).fetchone()
            return self._deserialize_problem(row) if row else None

    def list_problems(self, user_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if user_id:
                rows = conn.execute(
                    "SELECT * FROM problems WHERE user_id = ? ORDER BY created_at DESC",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM problems ORDER BY created_at DESC").fetchall()
            return [self._deserialize_problem(r) for r in rows]

    def update_problem_status(
        self,
        problem_id: str,
        status: str,
        selected_solution_id: str | None = None,
    ) -> None:
        now = utc_now()
        with self.connect() as conn:
            if selected_solution_id is not None:
                conn.execute(
                    "UPDATE problems SET status = ?, selected_solution_id = ?, updated_at = ? WHERE id = ?",
                    (status, selected_solution_id, now, problem_id),
                )
            else:
                conn.execute(
                    "UPDATE problems SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, problem_id),
                )

    # -----------------------------------------------------------------------
    # Solutions & Versioned Execution Graphs
    # -----------------------------------------------------------------------

    def _deserialize_solution(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["domain_tags"] = json.loads(d.pop("domain_tags_json"))
        d["preconditions"] = json.loads(d.pop("preconditions_json"))
        d["required_agents"] = json.loads(d.pop("required_agents_json"))
        d["required_models"] = json.loads(d.pop("required_models_json"))
        d["required_tools"] = json.loads(d.pop("required_tools_json"))
        d["verification_spec"] = json.loads(d.pop("verification_spec_json"))
        d["graph"] = json.loads(d.pop("graph_json"))
        return d

    def create_solution(
        self,
        name: str,
        description: str,
        graph: dict[str, Any],
        domain_tags: list[str] | None = None,
        origin: str = "generated",
        preconditions: dict[str, Any] | None = None,
        verification_spec: list[str] | None = None,
        change_reason: str = "Initial solution creation",
        expected_effect: str = "Establish baseline execution graph",
        changed_by: str = "orchestrator",
        solution_id: str | None = None,
    ) -> dict[str, Any]:
        sid = solution_id or new_id("sol")
        now = utc_now()
        nodes = graph.get("nodes", [])
        agents = sorted({n["agent_role"] for n in nodes})
        models = sorted({n["model_id"] for n in nodes})
        tools = sorted({cap for n in nodes for cap in n.get("required_capabilities", [])})
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO solutions (
                    id, name, description, domain_tags_json, origin, preconditions_json,
                    required_agents_json, required_models_json, required_tools_json,
                    verification_spec_json, current_version, graph_json,
                    total_runs, success_count, success_rate, avg_duration_ms, avg_cost_usd,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 0, 0, 0.0, 0.0, 0.0, ?, ?)
                """,
                (
                    sid,
                    name,
                    description,
                    json.dumps(domain_tags or [], ensure_ascii=False),
                    origin,
                    json.dumps(preconditions or {}, ensure_ascii=False),
                    json.dumps(agents, ensure_ascii=False),
                    json.dumps(models, ensure_ascii=False),
                    json.dumps(tools, ensure_ascii=False),
                    json.dumps(verification_spec or [], ensure_ascii=False),
                    json.dumps(graph, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO solution_versions (
                    id, solution_id, version_number, graph_json, change_reason,
                    expected_effect, changed_by, change_severity, approval_status, reviewer_note, created_at
                ) VALUES (?, ?, 1, ?, ?, ?, ?, 'minor', 'applied', '', ?)
                """,
                (
                    new_id("ver"),
                    sid,
                    json.dumps(graph, ensure_ascii=False),
                    change_reason,
                    expected_effect,
                    changed_by,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM solutions WHERE id = ?", (sid,)).fetchone()
            return self._deserialize_solution(row)

    def get_solution(self, solution_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM solutions WHERE id = ?", (solution_id,)).fetchone()
            if not row:
                return None
            sol = self._deserialize_solution(row)
            versions = conn.execute(
                "SELECT * FROM solution_versions WHERE solution_id = ? ORDER BY version_number DESC",
                (solution_id,),
            ).fetchall()
            sol["versions"] = [
                {
                    **{k: v for k, v in dict(vr).items() if k != "graph_json"},
                    "graph": json.loads(vr["graph_json"]),
                }
                for vr in versions
            ]
            return sol

    def list_solutions(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM solutions ORDER BY success_rate DESC, total_runs DESC, created_at DESC"
            ).fetchall()
            results = []
            for r in rows:
                sol = self._deserialize_solution(r)
                pending = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM solution_versions WHERE solution_id = ? AND approval_status = 'pending_approval'",
                    (sol["id"],),
                ).fetchone()["cnt"]
                sol["pending_approvals"] = pending
                results.append(sol)
            return results

    def add_solution_version(
        self,
        solution_id: str,
        new_graph: dict[str, Any],
        change_reason: str,
        expected_effect: str,
        changed_by: str,
        change_severity: str = "minor",
        require_approval: bool = False,
    ) -> dict[str, Any]:
        now = utc_now()
        with self.connect() as conn:
            max_ver = conn.execute(
                "SELECT MAX(version_number) AS mv FROM solution_versions WHERE solution_id = ?",
                (solution_id,),
            ).fetchone()["mv"]
            next_ver = int(max_ver or 0) + 1
            approval_status = "pending_approval" if require_approval else "applied"
            ver_id = new_id("ver")
            conn.execute(
                """
                INSERT INTO solution_versions (
                    id, solution_id, version_number, graph_json, change_reason,
                    expected_effect, changed_by, change_severity, approval_status, reviewer_note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
                """,
                (
                    ver_id,
                    solution_id,
                    next_ver,
                    json.dumps(new_graph, ensure_ascii=False),
                    change_reason,
                    expected_effect,
                    changed_by,
                    change_severity,
                    approval_status,
                    now,
                ),
            )
            if not require_approval:
                self._apply_graph_to_solution_conn(conn, solution_id, next_ver, new_graph, now)
            row = conn.execute("SELECT * FROM solution_versions WHERE id = ?", (ver_id,)).fetchone()
            return {
                **{k: v for k, v in dict(row).items() if k != "graph_json"},
                "graph": json.loads(row["graph_json"]),
            }

    def _apply_graph_to_solution_conn(
        self,
        conn: sqlite3.Connection,
        solution_id: str,
        version_number: int,
        graph: dict[str, Any],
        now: str,
    ) -> None:
        nodes = graph.get("nodes", [])
        agents = sorted({n["agent_role"] for n in nodes})
        models = sorted({n["model_id"] for n in nodes})
        tools = sorted({cap for n in nodes for cap in n.get("required_capabilities", [])})
        conn.execute(
            """
            UPDATE solutions
            SET current_version = ?, graph_json = ?, required_agents_json = ?,
                required_models_json = ?, required_tools_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                version_number,
                json.dumps(graph, ensure_ascii=False),
                json.dumps(agents, ensure_ascii=False),
                json.dumps(models, ensure_ascii=False),
                json.dumps(tools, ensure_ascii=False),
                now,
                solution_id,
            ),
        )

    def review_solution_version(
        self,
        solution_id: str,
        version_number: int,
        approve: bool,
        reviewer_note: str = "",
    ) -> dict[str, Any] | None:
        now = utc_now()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM solution_versions WHERE solution_id = ? AND version_number = ?",
                (solution_id, version_number),
            ).fetchone()
            if not row:
                return None
            new_status = "applied" if approve else "rejected"
            conn.execute(
                "UPDATE solution_versions SET approval_status = ?, reviewer_note = ? WHERE id = ?",
                (new_status, reviewer_note, row["id"]),
            )
            if approve:
                graph = json.loads(row["graph_json"])
                self._apply_graph_to_solution_conn(conn, solution_id, version_number, graph, now)
            updated = conn.execute("SELECT * FROM solution_versions WHERE id = ?", (row["id"],)).fetchone()
            return {
                **{k: v for k, v in dict(updated).items() if k != "graph_json"},
                "graph": json.loads(updated["graph_json"]),
            }

    def rollback_solution_version(
        self,
        solution_id: str,
        target_version: int,
        reason: str = "Rollback requested by user",
    ) -> dict[str, Any] | None:
        with self.connect() as conn:
            target = conn.execute(
                "SELECT * FROM solution_versions WHERE solution_id = ? AND version_number = ?",
                (solution_id, target_version),
            ).fetchone()
            if not target:
                return None
            target_graph = json.loads(target["graph_json"])
        return self.add_solution_version(
            solution_id=solution_id,
            new_graph=target_graph,
            change_reason=f"Rollback to v{target_version}: {reason}",
            expected_effect=f"Restore verified graph snapshot from version {target_version}",
            changed_by="user",
            change_severity="minor",
            require_approval=False,
        )

    def update_solution_stats(
        self,
        solution_id: str,
        succeeded: bool,
        duration_ms: int,
        cost_usd: float,
    ) -> None:
        now = utc_now()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT total_runs, success_count, avg_duration_ms, avg_cost_usd FROM solutions WHERE id = ?",
                (solution_id,),
            ).fetchone()
            if not row:
                return
            total = int(row["total_runs"]) + 1
            succ = int(row["success_count"]) + (1 if succeeded else 0)
            rate = round(succ / total, 4)
            avg_dur = ((float(row["avg_duration_ms"]) * (total - 1)) + duration_ms) / total
            avg_cost = ((float(row["avg_cost_usd"]) * (total - 1)) + cost_usd) / total
            conn.execute(
                """
                UPDATE solutions
                SET total_runs = ?, success_count = ?, success_rate = ?,
                    avg_duration_ms = ?, avg_cost_usd = ?, updated_at = ?
                WHERE id = ?
                """,
                (total, succ, rate, round(avg_dur, 2), round(avg_cost, 6), now, solution_id),
            )

    # -----------------------------------------------------------------------
    # Executions, Task Runs, Verification Reports
    # -----------------------------------------------------------------------

    def create_execution(
        self,
        problem_id: str,
        user_id: str,
        solution_id: str,
        solution_version: int,
        max_retries: int,
        budget_limit_usd: float,
    ) -> dict[str, Any]:
        eid = new_id("exe")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO executions (
                    id, problem_id, user_id, solution_id, solution_version, status,
                    attempt_count, max_retries, budget_limit_usd, total_cost_usd, total_duration_ms,
                    final_output_json, error_summary, logs_json, improvement_history_json,
                    started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, 'running', 0, ?, ?, 0.0, 0, '{}', '', '[]', '[]', ?, NULL)
                """,
                (eid, problem_id, user_id, solution_id, solution_version, max_retries, budget_limit_usd, now),
            )
            row = conn.execute("SELECT * FROM executions WHERE id = ?", (eid,)).fetchone()
            return self._deserialize_execution(row)

    def _deserialize_execution(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["final_output"] = json.loads(d.pop("final_output_json"))
        d["logs"] = json.loads(d.pop("logs_json"))
        d["improvement_history"] = json.loads(d.pop("improvement_history_json"))
        return d

    def update_execution(self, execution_id: str, updates: dict[str, Any]) -> None:
        mapped: dict[str, Any] = {}
        for k, v in updates.items():
            if k in {"final_output", "logs", "improvement_history"}:
                mapped[f"{k}_json"] = json.dumps(v, ensure_ascii=False)
            else:
                mapped[k] = v
        set_clause = ", ".join(f"{k} = ?" for k in mapped)
        params = list(mapped.values()) + [execution_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE executions SET {set_clause} WHERE id = ?", params)

    def record_task_run(self, task_data: dict[str, Any]) -> dict[str, Any]:
        tid = task_data.get("id") or new_id("tsk")
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO task_runs (
                    id, execution_id, attempt_number, node_id, task_name, agent_role,
                    model_id, provider_kind, harness_id, status, dependencies_json,
                    wave_index, duration_ms, cost_usd, tokens_used, output_json,
                    error_message, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    task_data["execution_id"],
                    task_data["attempt_number"],
                    task_data["node_id"],
                    task_data["task_name"],
                    task_data["agent_role"],
                    task_data["model_id"],
                    task_data["provider_kind"],
                    task_data["harness_id"],
                    task_data["status"],
                    json.dumps(task_data.get("dependencies", []), ensure_ascii=False),
                    int(task_data.get("wave_index", 0)),
                    int(task_data.get("duration_ms", 0)),
                    float(task_data.get("cost_usd", 0.0)),
                    int(task_data.get("tokens_used", 0)),
                    json.dumps(task_data.get("output", {}), ensure_ascii=False),
                    task_data.get("error_message", ""),
                    task_data["started_at"],
                    task_data.get("finished_at"),
                ),
            )
            row = conn.execute("SELECT * FROM task_runs WHERE id = ?", (tid,)).fetchone()
            return self._deserialize_task_run(row)

    def _deserialize_task_run(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["dependencies"] = json.loads(d.pop("dependencies_json"))
        d["output"] = json.loads(d.pop("output_json"))
        return d

    def record_verification_report(self, report: dict[str, Any]) -> dict[str, Any]:
        vid = report.get("id") or new_id("vrf")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO verification_reports (
                    id, execution_id, attempt_number, verifier_agent, verifier_model_id,
                    passed, score, criteria_results_json, failure_category, fix_target,
                    retry_plan_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid,
                    report["execution_id"],
                    report["attempt_number"],
                    report["verifier_agent"],
                    report["verifier_model_id"],
                    1 if report["passed"] else 0,
                    float(report["score"]),
                    json.dumps(report.get("criteria_results", []), ensure_ascii=False),
                    report.get("failure_category", "none"),
                    report.get("fix_target", ""),
                    json.dumps(report.get("retry_plan", {}), ensure_ascii=False),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM verification_reports WHERE id = ?", (vid,)).fetchone()
            return self._deserialize_verification(row)

    def _deserialize_verification(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["passed"] = bool(d["passed"])
        d["criteria_results"] = json.loads(d.pop("criteria_results_json"))
        d["retry_plan"] = json.loads(d.pop("retry_plan_json"))
        return d

    def get_execution_detail(self, execution_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM executions WHERE id = ?", (execution_id,)).fetchone()
            if not row:
                return None
            ex = self._deserialize_execution(row)
            tasks = conn.execute(
                "SELECT * FROM task_runs WHERE execution_id = ? ORDER BY attempt_number ASC, wave_index ASC, started_at ASC",
                (execution_id,),
            ).fetchall()
            verifs = conn.execute(
                "SELECT * FROM verification_reports WHERE execution_id = ? ORDER BY attempt_number ASC",
                (execution_id,),
            ).fetchall()
            audits = conn.execute(
                "SELECT * FROM permission_audit_logs WHERE execution_id = ? ORDER BY created_at ASC",
                (execution_id,),
            ).fetchall()
            prob = conn.execute("SELECT title, objective, priority FROM problems WHERE id = ?", (ex["problem_id"],)).fetchone()
            sol = conn.execute("SELECT name, current_version FROM solutions WHERE id = ?", (ex["solution_id"],)).fetchone()
            ex["task_runs"] = [self._deserialize_task_run(t) for t in tasks]
            ex["verification_reports"] = [self._deserialize_verification(v) for v in verifs]
            ex["permission_audits"] = [dict(a) for a in audits]
            ex["problem_title"] = prob["title"] if prob else ""
            ex["problem_objective"] = prob["objective"] if prob else ""
            ex["solution_name"] = sol["name"] if sol else ""
            return ex

    def list_executions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, p.title AS problem_title, s.name AS solution_name, u.name AS user_name
                FROM executions e
                LEFT JOIN problems p ON p.id = e.problem_id
                LEFT JOIN solutions s ON s.id = e.solution_id
                LEFT JOIN users u ON u.id = e.user_id
                ORDER BY e.started_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [self._deserialize_execution(r) for r in rows]

    # -----------------------------------------------------------------------
    # Analytics (Model / Harness / Graph / Solution effectiveness)
    # -----------------------------------------------------------------------

    def get_analytics(self) -> dict[str, Any]:
        with self.connect() as conn:
            total_exec = conn.execute("SELECT COUNT(*) AS c FROM executions").fetchone()["c"]
            succ_exec = conn.execute("SELECT COUNT(*) AS c FROM executions WHERE status = 'succeeded'").fetchone()["c"]
            blocked_exec = conn.execute("SELECT COUNT(*) AS c FROM executions WHERE status = 'blocked_permission'").fetchone()["c"]
            total_cost = conn.execute("SELECT COALESCE(SUM(total_cost_usd), 0.0) AS s FROM executions").fetchone()["s"]
            avg_dur = conn.execute("SELECT COALESCE(AVG(total_duration_ms), 0.0) AS a FROM executions").fetchone()["a"]

            model_rows = conn.execute(
                """
                SELECT model_id, provider_kind,
                       COUNT(*) AS runs,
                       SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS successes,
                       AVG(duration_ms) AS avg_duration_ms,
                       SUM(cost_usd) AS total_cost_usd
                FROM task_runs
                GROUP BY model_id, provider_kind
                ORDER BY runs DESC
                """
            ).fetchall()

            harness_rows = conn.execute(
                """
                SELECT harness_id,
                       COUNT(*) AS runs,
                       SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS successes,
                       AVG(duration_ms) AS avg_duration_ms
                FROM task_runs
                GROUP BY harness_id
                ORDER BY runs DESC
                """
            ).fetchall()

            sol_rows = conn.execute(
                """
                SELECT id, name, origin, current_version, total_runs, success_count,
                       success_rate, avg_duration_ms, avg_cost_usd
                FROM solutions
                ORDER BY total_runs DESC, success_rate DESC
                """
            ).fetchall()

            failure_rows = conn.execute(
                """
                SELECT failure_category, COUNT(*) AS count
                FROM verification_reports
                WHERE passed = 0
                GROUP BY failure_category
                ORDER BY count DESC
                """
            ).fetchall()

            return {
                "summary": {
                    "total_executions": total_exec,
                    "succeeded_executions": succ_exec,
                    "blocked_executions": blocked_exec,
                    "overall_success_rate": round(succ_exec / total_exec, 4) if total_exec else 0.0,
                    "total_cost_usd": round(float(total_cost), 6),
                    "avg_duration_ms": round(float(avg_dur), 1),
                    "total_problems": conn.execute("SELECT COUNT(*) AS c FROM problems").fetchone()["c"],
                    "total_solutions": conn.execute("SELECT COUNT(*) AS c FROM solutions").fetchone()["c"],
                    "total_users": conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"],
                },
                "by_model": [
                    {
                        **dict(r),
                        "success_rate": round(r["successes"] / r["runs"], 4) if r["runs"] else 0.0,
                        "avg_duration_ms": round(float(r["avg_duration_ms"] or 0), 1),
                        "total_cost_usd": round(float(r["total_cost_usd"] or 0), 6),
                    }
                    for r in model_rows
                ],
                "by_harness": [
                    {
                        **dict(r),
                        "success_rate": round(r["successes"] / r["runs"], 4) if r["runs"] else 0.0,
                        "avg_duration_ms": round(float(r["avg_duration_ms"] or 0), 1),
                    }
                    for r in harness_rows
                ],
                "by_solution": [dict(r) for r in sol_rows],
                "failure_categories": [dict(r) for r in failure_rows],
            }

    # -----------------------------------------------------------------------
    # Initial Seed Data (Realistic Baseline User & Proven Solution Blueprints)
    # -----------------------------------------------------------------------

    def seed_if_empty(self) -> None:
        if self.list_users():
            return

        # Default user profile
        u1 = self.create_user(
            name="ユーザー（標準プロファイル）",
            role="ソフトウェアエンジニア / 個人事業主",
            user_id="usr_default",
        )
        default_items = [
            ("goal", "生産性向上", "日常の調査・設計・実装・学習を自律パイプラインで効率化する", "user_declared", 1.0),
            ("preference", "出力形式", "日本語で簡潔な箇条書き・チェックリスト・実行手順を含むMarkdown形式", "user_declared", 1.0),
            ("skill", "プログラミング", "Python, TypeScript, SQL, Linux CLI を使った自動化・開発が可能", "user_declared", 0.95),
            ("environment_tool", "ローカル環境", "Linux (Ubuntu), Python 3.12, Node.js 22, SQLite, Git", "verified_observation", 1.0),
            ("constraint", "コスト上限", "外部API費用は1タスクあたり1ドル以内・不要な外部送信は禁止", "user_declared", 1.0),
            ("constraint", "作業時間", "平日の作業時間は1日2時間以内、週末に集中作業可能", "user_declared", 0.9),
        ]
        for cat, key, val, src, conf in default_items:
            self.add_user_context_item(u1["id"], cat, key, val, src, conf)

        # Second distinct user profile (for immediate testing/comparison of personalization!)
        u2 = self.create_user(
            name="非エンジニア（低予算・ノーコード環境）",
            role="プロジェクトマネージャー / ビジネス職",
            user_id="usr_nocode",
        )
        nocode_items = [
            ("goal", "業務効率化", "プログラミングなしで日常業務とドキュメント作成を高速化したい", "user_declared", 1.0),
            ("preference", "説明スタイル", "専門用語を避け、ステップバイステップの手順書とテンプレート重視", "user_declared", 1.0),
            ("skill", "ビジネスツール", "スプレッドシート・ドキュメント作成・進行管理が得意（コード実装は不可）", "user_declared", 1.0),
            ("environment_tool", "利用環境", "ブラウザ・表計算ソフト・ノーコードツールのみ（Python/CLI環境なし）", "user_declared", 1.0),
            ("constraint", "予算制約", "追加費用ゼロ（無料ツール・既存環境のみ）で完結させること", "user_declared", 1.0),
        ]
        for cat, key, val, src, conf in nocode_items:
            self.add_user_context_item(u2["id"], cat, key, val, src, conf)

        # Seed 3 proven reusable baseline solutions with real DAGs
        self._seed_solutions()

    def _seed_solutions(self) -> None:
        if self.list_solutions():
            return

        # Seed 1: Technical Learning / Skill Acquisition Blueprint
        learning_graph = {
            "nodes": [
                {
                    "id": "n_goal_audit",
                    "name": "目標・前提スキル診断",
                    "description": "ユーザーの現在スキル・利用可能時間・目標から学習ギャップと優先領域を抽出する",
                    "agent_role": "ContextAnalystAgent",
                    "model_id": "local:deterministic-analyzer-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": [],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "学習ギャップ分析と制約サマリー",
                    "completion_condition": "目標・制約・現状スキルの3項目を含む",
                    "deadline_seconds": 30,
                    "retry_limit": 1,
                    "parameters": {"focus": "skill_gap_and_constraints"},
                },
                {
                    "id": "n_curriculum",
                    "name": "段階的カリキュラム設計",
                    "description": "期限と1日あたり作業時間に合わせて週次・日次の学習マイルストーンを構築する",
                    "agent_role": "CurriculumArchitectAgent",
                    "model_id": "local:deterministic-planner-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": ["n_goal_audit"],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "週次マイルストーンと実践演習メニュー",
                    "completion_condition": "3つ以上の具体的アクションと期限配分を含む",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"focus": "schedule_and_curriculum"},
                },
                {
                    "id": "n_practice_kit",
                    "name": "実践課題・チェックリスト作成",
                    "description": "ユーザー環境に合わせたハンズオン課題と到達度チェックリストを並列生成する",
                    "agent_role": "PracticeDesignerAgent",
                    "model_id": "local:deterministic-executor-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": ["n_goal_audit"],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "実践課題と自己評価チェックリスト",
                    "completion_condition": "チェックリストと環境適合手順を含む",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"focus": "practice_and_checklist"},
                },
                {
                    "id": "n_integrate",
                    "name": "実行可能プラン統合・成果物保存",
                    "description": "分析・カリキュラム・実践課題を統合しMarkdown計画書として保存する",
                    "agent_role": "IntegratorAgent",
                    "model_id": "local:deterministic-executor-v1",
                    "harness_id": "artifact_writer",
                    "dependencies": ["n_curriculum", "n_practice_kit"],
                    "required_capabilities": ["local_compute", "workspace_write"],
                    "expected_output": "統合学習計画書（Markdownファイル）",
                    "completion_condition": "成果物ファイルが生成され全成功条件を満たす",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"artifact_filename": "learning_plan.md"},
                },
            ],
            "edges": [
                {"source": "n_goal_audit", "target": "n_curriculum", "label": "gap_context"},
                {"source": "n_goal_audit", "target": "n_practice_kit", "label": "user_env"},
                {"source": "n_curriculum", "target": "n_integrate", "label": "curriculum"},
                {"source": "n_practice_kit", "target": "n_integrate", "label": "exercises"},
            ],
        }
        s1 = self.create_solution(
            solution_id="sol_learning_plan",
            name="パーソナライズ学習・スキル習得パイプライン",
            description="資格試験・語学・プログラミング等の学習計画を、ユーザーのスキルと時間制約に合わせて設計・成果物化する再利用可能ワークフロー",
            domain_tags=["学習", "勉強", "計画", "資格", "スキル", "カリキュラム", "ロードマップ", "learning", "study", "roadmap"],
            origin="seed",
            preconditions={
                "required_tools": [],
                "required_capabilities": ["local_compute", "workspace_write"],
                "preferred_skills": [],
                "incompatible_constraints": [],
            },
            verification_spec=[
                "目的と制約条件が計画に反映されていること",
                "具体的なアクション項目が3件以上含まれること",
                "統合成果物ファイルが生成されていること",
            ],
            graph=learning_graph,
            change_reason="Initial proven seed blueprint for structured learning problems",
            expected_effect="Provide high-reuse parallel workflow for study/skill acquisition",
            changed_by="orchestrator",
        )
        self.update_solution_stats(s1["id"], True, 180, 0.0)

        # Seed 2: Software Automation / Tool Building Blueprint
        dev_graph = {
            "nodes": [
                {
                    "id": "n_req_spec",
                    "name": "要件定義・制約整理",
                    "description": "業務課題から入出力仕様・制約・セキュリティ境界を明確化する",
                    "agent_role": "SpecAnalystAgent",
                    "model_id": "local:deterministic-analyzer-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": [],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "要件仕様書（入出力・制約・受入条件）",
                    "completion_condition": "目的・制約・受入条件が構造化されている",
                    "deadline_seconds": 30,
                    "retry_limit": 1,
                    "parameters": {"focus": "technical_spec"},
                },
                {
                    "id": "n_arch_design",
                    "name": "アーキテクチャ・実装設計",
                    "description": "ユーザーの開発環境（Python/Node/SQLite等）に適した構成とモジュール設計を行う",
                    "agent_role": "SystemArchitectAgent",
                    "model_id": "local:deterministic-planner-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": ["n_req_spec"],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "構成図・データ構造・実行手順",
                    "completion_condition": "環境制約を満たす設計案を含む",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"focus": "architecture_design"},
                },
                {
                    "id": "n_test_plan",
                    "name": "テスト計画・リスク対策設計",
                    "description": "失敗ケース・エッジケース・検証コマンドを並列設計する",
                    "agent_role": "QualityEngineerAgent",
                    "model_id": "local:deterministic-planner-v1",
                    "harness_id": "structured_synthesis",
                    "dependencies": ["n_req_spec"],
                    "required_capabilities": ["local_compute"],
                    "expected_output": "テスト観点とリスク軽減策",
                    "completion_condition": "検証手順とリスク対策を含む",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"focus": "risk_and_testing"},
                },
                {
                    "id": "n_deliverable",
                    "name": "設計書・実装ブループリント出力",
                    "description": "要件・設計・テスト計画を統合し、ローカル実行可能な設計ドキュメントを保存する",
                    "agent_role": "IntegratorAgent",
                    "model_id": "local:deterministic-executor-v1",
                    "harness_id": "artifact_writer",
                    "dependencies": ["n_arch_design", "n_test_plan"],
                    "required_capabilities": ["local_compute", "workspace_write"],
                    "expected_output": "統合設計・実装ブループリント（Markdown）",
                    "completion_condition": "成果物ファイルが出力され全条件を満たす",
                    "deadline_seconds": 45,
                    "retry_limit": 1,
                    "parameters": {"artifact_filename": "automation_blueprint.md"},
                },
            ],
            "edges": [
                {"source": "n_req_spec", "target": "n_arch_design", "label": "spec"},
                {"source": "n_req_spec", "target": "n_test_plan", "label": "spec"},
                {"source": "n_arch_design", "target": "n_deliverable", "label": "design"},
                {"source": "n_test_plan", "target": "n_deliverable", "label": "qa_plan"},
            ],
        }
        s2 = self.create_solution(
            solution_id="sol_dev_automation",
            name="ソフトウェア自動化・ツール設計パイプライン",
            description="Python/CLI/スクリプトを用いた業務自動化や開発ツール設計の並列実行グラフ",
            domain_tags=["自動化", "スクリプト", "Python", "開発", "ツール", "API", "システム", "バッチ", "automation", "script", "code"],
            origin="seed",
            preconditions={
                "required_tools": ["Python"],
                "required_capabilities": ["local_compute", "workspace_write"],
                "preferred_skills": ["Python", "プログラミング", "CLI"],
                "incompatible_constraints": ["ノーコード", "コード実装は不可", "Python/CLI環境なし"],
            },
            verification_spec=[
                "技術要件とユーザー環境制約の整合性が取れていること",
                "検証手順とリスク対策が含まれていること",
                "成果物ファイルが生成されていること",
            ],
            graph=dev_graph,
            change_reason="Initial seed blueprint for developer automation tasks",
            expected_effect="Enable immediate reuse for Python/CLI automation requests",
            changed_by="orchestrator",
        )
        self.update_solution_stats(s2["id"], True, 210, 0.0)
