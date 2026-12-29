"""Dynamic Solution & Execution Graph Planner + Versioned Graph Mutation Engine.

Separates immutable problem objectives/constraints/acceptance criteria from
mutable execution graphs (nodes, agents, models, harnesses, parallelism).
"""

from __future__ import annotations

import copy
from collections import deque
from typing import Any

from app.providers import ModelRegistry


def validate_dag(graph: dict[str, Any]) -> tuple[bool, str]:
    """Verify node uniqueness, valid edges, and acyclicity (Kahn's algorithm)."""
    nodes = graph.get("nodes", [])
    if not nodes:
        return False, "実行グラフには最低1つのタスクノードが必要です"
    node_ids = [n["id"] for n in nodes]
    if len(node_ids) != len(set(node_ids)):
        return False, "重複するノードIDが存在します"
    id_set = set(node_ids)

    in_degree: dict[str, int] = {nid: 0 for nid in id_set}
    adj: dict[str, list[str]] = {nid: [] for nid in id_set}

    for node in nodes:
        for dep in node.get("dependencies", []):
            if dep not in id_set:
                return False, f"ノード '{node['id']}' が存在しない依存ノード '{dep}' を参照しています"
            if dep == node["id"]:
                return False, f"ノード '{node['id']}' が自己参照しています"
            adj[dep].append(node["id"])
            in_degree[node["id"]] += 1

    q = deque([nid for nid, deg in in_degree.items() if deg == 0])
    visited = 0
    while q:
        cur = q.popleft()
        visited += 1
        for nxt in adj[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                q.append(nxt)
    if visited != len(id_set):
        return False, "実行グラフに循環依存（サイクル）が検出されました"
    return True, "ok"


def rebuild_edges_from_dependencies(graph: dict[str, Any]) -> dict[str, Any]:
    """Ensure graph.edges stays strictly synchronized with node.dependencies."""
    edges: list[dict[str, str]] = []
    for node in graph.get("nodes", []):
        for dep in node.get("dependencies", []):
            edges.append({"source": dep, "target": node["id"], "label": "depends_on"})
    graph["edges"] = edges
    return graph


def generate_customized_solution(
    problem: dict[str, Any],
    user_profile: dict[str, Any],
    model_registry: ModelRegistry,
    model_override: str | None = None,
) -> dict[str, Any]:
    """Generate a brand-new solution & execution DAG tailored to user context and problem."""
    user_items = user_profile.get("context_items", [])
    user_blob = " ".join(f"{i['key']} {i['value']}" for i in user_items).lower()
    prob_blob = f"{problem.get('title', '')} {problem.get('raw_input', '')} {' '.join(problem.get('constraints', []))}".lower()

    is_nocode = any(
        kw in user_blob
        for kw in ["ノーコード", "コード実装は不可", "python/cli環境なし", "no-code", "非エンジニア"]
    )
    is_zero_budget = (
        float(problem.get("budget_limit_usd", 1.0)) == 0.0
        or any(kw in user_blob or kw in prob_blob for kw in ["追加費用ゼロ", "無料", "0円", "費用ゼロ"])
    )

    # Choose real available models only (never silently assign unavailable LLM!)
    analyzer_model = model_override or "local:deterministic-analyzer-v1"
    planner_model = model_override or "local:deterministic-planner-v1"
    executor_model = model_override or "local:deterministic-executor-v1"

    # Detect if problem explicitly requests an external action (inspect raw request intent, NOT negated constraints!)
    intent_blob = f"{problem.get('title', '')} {problem.get('raw_input', '')}".lower()
    for negated in ["外部送信は禁止", "外部送信禁止", "外部送信なし", "送信しない", "pushしない", "課金しない", "決済なし"]:
        intent_blob = intent_blob.replace(negated, "")

    ext_cap: str | None = None
    ext_label = ""
    if any(k in intent_blob for k in ["メール送信", "メールを送", "send email", "email送信"]):
        ext_cap, ext_label = "send_email", "外部メール送信ゲートウェイ"
    elif any(k in intent_blob for k in ["git push", "リモートへpush", "githubへpush", "リモートプッシュ"]):
        ext_cap, ext_label = "git_push", "GitリモートPushゲートウェイ"
    elif any(k in intent_blob for k in ["決済を実行", "購入を実行", "自動決済", "payment action"]):
        ext_cap, ext_label = "payment_action", "決済実行ゲートウェイ"
    elif any(k in intent_blob for k in ["外部api送信", "webhook送信", "外部送信する", "外部サイトへ投稿"]):
        ext_cap, ext_label = "external_http", "外部HTTP送信ゲートウェイ"
    elif any(k in intent_blob for k in ["シェル実行", "shellコマンド実行", "rm -rf"]):
        ext_cap, ext_label = "shell_exec", "シェル実行ゲートウェイ"

    nodes: list[dict[str, Any]] = [
        {
            "id": "n_context_frame",
            "name": "問題構造化・ユーザー制約照合",
            "description": f"ユーザー「{user_profile.get('name', '')}」のスキル・環境・制約と問題の不変条件を整理する",
            "agent_role": "PersonalContextAgent",
            "model_id": analyzer_model,
            "harness_id": "structured_synthesis",
            "dependencies": [],
            "required_capabilities": ["local_compute"],
            "expected_output": "制約・前提条件マップ",
            "completion_condition": "最終目的と制約を明示抽出",
            "deadline_seconds": 30,
            "retry_limit": 1,
            "parameters": {"focus": "problem_framing"},
        }
    ]

    if is_nocode:
        # Parallel customized track for no-code / non-engineer user
        nodes.append(
            {
                "id": "n_nocode_workflow",
                "name": "ノーコード手順書・無料テンプレート設計",
                "description": "プログラミング不要でブラウザ・表計算ソフトのみで実行できる手順とテンプレートを設計する",
                "agent_role": "NoCodeWorkflowAgent",
                "model_id": planner_model,
                "harness_id": "structured_synthesis",
                "dependencies": ["n_context_frame"],
                "required_capabilities": ["local_compute"],
                "expected_output": "ノーコード標準手順書（SOP）",
                "completion_condition": "コード不要の具体手順を3件以上提示",
                "deadline_seconds": 45,
                "retry_limit": 1,
                "parameters": {"focus": "solution_design", "style": "nocode"},
            }
        )
        strategy_name = "ノーコード・低コスト特化"
        pref_skills = ["スプレッドシート", "ドキュメント"]
        req_tools: list[str] = []
        incompat = ["コード生成必須"]
    else:
        # Parallel customized track for technical/developer user
        nodes.append(
            {
                "id": "n_tech_architecture",
                "name": "技術アーキテクチャ・自動化パイプライン設計",
                "description": "Python/CLI/ローカル環境を活かした再現可能な自動化構成と実装ステップを設計する",
                "agent_role": "TechnicalArchitectAgent",
                "model_id": planner_model,
                "harness_id": "structured_synthesis",
                "dependencies": ["n_context_frame"],
                "required_capabilities": ["local_compute"],
                "expected_output": "技術設計・自動化手順",
                "completion_condition": "再現可能な実行手順と構成を含む",
                "deadline_seconds": 45,
                "retry_limit": 1,
                "parameters": {"focus": "architecture_design", "style": "developer"},
            }
        )
        strategy_name = "エンジニア・ローカル自動化特化"
        pref_skills = ["Python", "CLI"]
        req_tools = ["Python"] if "python" in user_blob else []
        incompat = ["コード実装は不可", "Python/CLI環境なし"]

    # Parallel Track B: Quantitative Time/Budget Allocation + Risk Checklist
    nodes.append(
        {
            "id": "n_quant_schedule",
            "name": "定量スケジュール・予算配分・リスク点検",
            "description": "期限・作業時間・予算制約に基づき定量的リソース配分とチェックリストを並列作成する",
            "agent_role": "ResourceOptimizerAgent",
            "model_id": planner_model,
            "harness_id": "quantitative_planner",
            "dependencies": ["n_context_frame"],
            "required_capabilities": ["local_compute"],
            "expected_output": "工数・予算配分表とチェックリスト",
            "completion_condition": "制約遵守とチェックリストを含む",
            "deadline_seconds": 45,
            "retry_limit": 1,
            "parameters": {"focus": "risk_and_testing"},
        }
    )

    branch_node_id = "n_nocode_workflow" if is_nocode else "n_tech_architecture"
    integrate_deps = [branch_node_id, "n_quant_schedule"]

    # Optional External Action Node (permission-gated!)
    if ext_cap:
        nodes.append(
            {
                "id": "n_external_action",
                "name": ext_label,
                "description": f"要求された外部操作（{ext_cap}）を権限ポリシー検証の上で実行する",
                "agent_role": "ExternalGatewayAgent",
                "model_id": executor_model,
                "harness_id": "external_action_gateway",
                "dependencies": [branch_node_id],
                "required_capabilities": [ext_cap],
                "expected_output": "外部操作実行結果および監査記録",
                "completion_condition": "権限承認済みで外部操作が完了すること",
                "deadline_seconds": 30,
                "retry_limit": 0,
                "parameters": {"action_type": ext_cap, "target": problem.get("title", "")},
            }
        )
        integrate_deps.append("n_external_action")

    # Final Integration & Artifact Writer Node
    nodes.append(
        {
            "id": "n_final_integrate",
            "name": "成果物統合・最終Markdown出力",
            "description": "全エージェントの並列出力を統合し、成功条件を網羅した最終成果物を保存する",
            "agent_role": "DeliverableIntegratorAgent",
            "model_id": executor_model,
            "harness_id": "artifact_writer",
            "dependencies": integrate_deps,
            "required_capabilities": ["local_compute", "workspace_write"],
            "expected_output": "統合成果物Markdownファイル",
            "completion_condition": "成果物ファイル生成・全基準網羅",
            "deadline_seconds": 45,
            "retry_limit": 1,
            "parameters": {"artifact_filename": "solution_deliverable.md"},
        }
    )

    graph = rebuild_edges_from_dependencies({"nodes": nodes, "edges": []})
    budget_tag = "無料制約対応" if is_zero_budget else "標準予算"

    # Extract domain tags & salient keywords from problem so future similar problems reuse this proven solution
    from app.analyzer import DOMAIN_KEYWORDS
    import re

    detected_tags = list(problem.get("domain_tags") or [])
    raw_for_tags = f"{problem.get('title', '')} {problem.get('raw_input', '')}".lower()
    for tag, kws in DOMAIN_KEYWORDS.items():
        if any(kw in raw_for_tags for kw in kws):
            detected_tags.append(tag)
            for kw in kws:
                if kw in raw_for_tags:
                    detected_tags.append(kw)
    # Extract 2+ char kanji/katakana/alphanumeric terms from title/raw_input
    for tok in re.findall(r"[一-龥ァ-ヶa-zA-Z0-9]{2,12}", f"{problem.get('title', '')} {problem.get('raw_input', '')}"):
        if tok not in {"作成したい", "まとめてほしい", "実行したい", "導入したい"}:
            detected_tags.append(tok)

    tags = list(dict.fromkeys(detected_tags + [strategy_name, budget_tag]))[:14]
    req_caps = sorted({cap for n in nodes for cap in n.get("required_capabilities", [])})

    return {
        "name": f"カスタム解決策: {problem.get('title', '問題')[:32]} ({strategy_name})",
        "description": (
            f"対象課題「{problem.get('title', '')}」— {problem.get('objective', '')}。"
            f"ユーザー「{user_profile.get('name', '')}」の制約・環境（{strategy_name} / {budget_tag}）に合わせて"
            f"動的生成された並列タスクグラフ（{len(nodes)}ノード）。"
        ),
        "domain_tags": tags,
        "origin": "generated",
        "preconditions": {
            "required_tools": req_tools,
            "required_capabilities": req_caps,
            "preferred_skills": pref_skills,
            "incompatible_constraints": incompat,
        },
        "verification_spec": [c.get("description", "") for c in problem.get("success_criteria", [])],
        "graph": graph,
    }


def apply_graph_mutation(
    current_graph: dict[str, Any],
    mutation_type: str,
    payload: dict[str, Any],
    force_major: bool = False,
) -> tuple[dict[str, Any], str, bool]:
    """Apply a structured graph mutation and classify severity (minor vs major).

    Returns (new_graph, severity, require_approval).
    """
    graph = copy.deepcopy(current_graph)
    nodes: list[dict[str, Any]] = graph.get("nodes", [])
    node_map = {n["id"]: n for n in nodes}

    severity = "minor"
    require_approval = False

    if mutation_type == "add_node":
        new_node = {
            "id": payload["id"],
            "name": payload["name"],
            "description": payload.get("description", "追加されたタスクノード"),
            "agent_role": payload.get("agent_role", "SpecialistAgent"),
            "model_id": payload.get("model_id", "local:deterministic-executor-v1"),
            "harness_id": payload.get("harness_id", "structured_synthesis"),
            "dependencies": list(payload.get("dependencies", [])),
            "required_capabilities": list(payload.get("required_capabilities", ["local_compute"])),
            "expected_output": payload.get("expected_output", "補助成果物"),
            "completion_condition": payload.get("completion_condition", "出力生成"),
            "deadline_seconds": int(payload.get("deadline_seconds", 45)),
            "retry_limit": int(payload.get("retry_limit", 1)),
            "parameters": dict(payload.get("parameters", {})),
        }
        nodes.append(new_node)
        # Optionally wire downstream nodes to depend on the new node
        for downstream_id in payload.get("insert_before", []):
            if downstream_id in node_map and new_node["id"] not in node_map[downstream_id]["dependencies"]:
                node_map[downstream_id]["dependencies"].append(new_node["id"])
        # Adding external privileged capability is ALWAYS a major change requiring human approval
        privileged = {"external_http", "send_email", "shell_exec", "git_push", "payment_action"}
        if privileged.intersection(set(new_node["required_capabilities"])):
            severity = "major"
            require_approval = True

    elif mutation_type == "remove_node":
        target_id = payload["node_id"]
        if target_id not in node_map:
            raise ValueError(f"Node '{target_id}' not found")
        removed = node_map[target_id]
        nodes = [n for n in nodes if n["id"] != target_id]
        # Rewire dependents to removed node's dependencies
        for n in nodes:
            if target_id in n["dependencies"]:
                n["dependencies"] = [d for d in n["dependencies"] if d != target_id]
                for inherited in removed.get("dependencies", []):
                    if inherited not in n["dependencies"] and inherited != n["id"]:
                        n["dependencies"].append(inherited)
        graph["nodes"] = nodes
        if removed.get("harness_id") == "artifact_writer":
            severity = "major"
            require_approval = True

    elif mutation_type == "split_node":
        target_id = payload["node_id"]
        if target_id not in node_map:
            raise ValueError(f"Node '{target_id}' not found")
        orig = node_map[target_id]
        subtasks = payload.get("subtasks") or [
            {
                "id": f"{target_id}_part_a",
                "name": f"{orig['name']}（前半・調査分解）",
                "description": f"{orig['description']} の前半分析パート",
                "agent_role": payload.get("agent_role_a", orig["agent_role"]),
                "model_id": payload.get("model_id_a", orig["model_id"]),
                "harness_id": orig["harness_id"],
            },
            {
                "id": f"{target_id}_part_b",
                "name": f"{orig['name']}（後半・精査補強）",
                "description": f"{orig['description']} の後半精査・品質補強パート",
                "agent_role": payload.get("agent_role_b", "QualitySpecialistAgent"),
                "model_id": payload.get("model_id_b", orig["model_id"]),
                "harness_id": orig["harness_id"],
            },
        ]
        parallel = bool(payload.get("parallel", True))
        new_nodes: list[dict[str, Any]] = []
        created_ids: list[str] = []
        for idx, sub in enumerate(subtasks):
            sub_id = sub["id"]
            created_ids.append(sub_id)
            deps = list(orig["dependencies"]) if (parallel or idx == 0) else [created_ids[idx - 1]]
            new_nodes.append(
                {
                    "id": sub_id,
                    "name": sub["name"],
                    "description": sub.get("description", orig["description"]),
                    "agent_role": sub.get("agent_role", orig["agent_role"]),
                    "model_id": sub.get("model_id", orig["model_id"]),
                    "harness_id": sub.get("harness_id", orig["harness_id"]),
                    "dependencies": deps,
                    "required_capabilities": list(orig.get("required_capabilities", ["local_compute"])),
                    "expected_output": orig.get("expected_output", ""),
                    "completion_condition": orig.get("completion_condition", ""),
                    "deadline_seconds": orig.get("deadline_seconds", 45),
                    "retry_limit": orig.get("retry_limit", 1),
                    "parameters": dict(orig.get("parameters", {})),
                }
            )
        replaced_nodes: list[dict[str, Any]] = []
        for n in nodes:
            if n["id"] == target_id:
                replaced_nodes.extend(new_nodes)
            else:
                if target_id in n["dependencies"]:
                    new_deps = [d for d in n["dependencies"] if d != target_id]
                    tail_ids = created_ids if parallel else [created_ids[-1]]
                    for tid in tail_ids:
                        if tid not in new_deps:
                            new_deps.append(tid)
                    n["dependencies"] = new_deps
                replaced_nodes.append(n)
        graph["nodes"] = replaced_nodes

    elif mutation_type == "merge_nodes":
        merge_ids = list(payload.get("node_ids", []))
        if len(merge_ids) < 2:
            raise ValueError("merge_nodes requires at least 2 node_ids")
        for mid in merge_ids:
            if mid not in node_map:
                raise ValueError(f"Node '{mid}' not found")
        first = node_map[merge_ids[0]]
        merged_id = payload.get("merged_id", f"merged_{merge_ids[0]}")
        merged_deps = list(
            dict.fromkeys(
                d
                for mid in merge_ids
                for d in node_map[mid].get("dependencies", [])
                if d not in merge_ids
            )
        )
        merged_caps = sorted({c for mid in merge_ids for c in node_map[mid].get("required_capabilities", [])})
        merged_node = {
            **first,
            "id": merged_id,
            "name": payload.get("name", " + ".join(node_map[m]["name"] for m in merge_ids)),
            "description": payload.get("description", " / ".join(node_map[m]["description"] for m in merge_ids)),
            "dependencies": merged_deps,
            "required_capabilities": merged_caps,
        }
        new_nodes = [n for n in nodes if n["id"] not in merge_ids]
        for n in new_nodes:
            if any(mid in n["dependencies"] for mid in merge_ids):
                n["dependencies"] = [d for d in n["dependencies"] if d not in merge_ids] + [merged_id]
        new_nodes.append(merged_node)
        graph["nodes"] = new_nodes

    elif mutation_type == "swap_model":
        target_id = payload["node_id"]
        if target_id not in node_map:
            raise ValueError(f"Node '{target_id}' not found")
        new_model = payload["model_id"]
        node_map[target_id]["model_id"] = new_model
        # Switching to a paid external LLM is logged as minor if within budget, or major if force_major
        if not new_model.startswith("local:") and "llm_api_call" not in node_map[target_id]["required_capabilities"]:
            node_map[target_id]["required_capabilities"].append("llm_api_call")

    elif mutation_type == "swap_harness":
        target_id = payload["node_id"]
        if target_id not in node_map:
            raise ValueError(f"Node '{target_id}' not found")
        node_map[target_id]["harness_id"] = payload["harness_id"]

    elif mutation_type == "update_dependencies":
        target_id = payload["node_id"]
        if target_id not in node_map:
            raise ValueError(f"Node '{target_id}' not found")
        node_map[target_id]["dependencies"] = list(payload.get("dependencies", []))

    elif mutation_type == "replace_graph":
        graph = copy.deepcopy(payload["graph"])
        severity = "major"
        require_approval = True

    else:
        raise ValueError(f"Unsupported mutation_type: {mutation_type}")

    if force_major:
        severity = "major"
        require_approval = True

    graph = rebuild_edges_from_dependencies(graph)
    ok, msg = validate_dag(graph)
    if not ok:
        raise ValueError(msg)

    return graph, severity, require_approval
