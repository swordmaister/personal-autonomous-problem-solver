"""Solution Matching Engine for PAPS.

Evaluates candidate solutions along three explicit axes:
1. Lexical / Semantic Similarity (pluggable SimilarityBackend — ready for vector DB swap)
2. Precondition Compatibility (required tools, capabilities, incompatible constraints)
3. User Context Fit (skills, preferences, historical success rate)
"""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from collections import Counter
from typing import Any


class SimilarityBackend(ABC):
    """Abstract similarity scorer so future vector/embedding DBs plug in cleanly."""

    @abstractmethod
    def score(self, query_text: str, candidate_text: str, query_tags: list[str], candidate_tags: list[str]) -> float:
        raise NotImplementedError


class HybridLexicalSimilarity(SimilarityBackend):
    """Japanese+English token & character-bigram cosine similarity + tag overlap."""

    def _ngrams(self, text: str) -> Counter[str]:
        cleaned = re.sub(r"[\s\n\r\t、。,.!?！？()（）\[\]「」:：/]+", " ", text.lower()).strip()
        counts: Counter[str] = Counter()
        for token in cleaned.split():
            if len(token) >= 2:
                counts[f"w:{token}"] += 2
            # Character bigrams work reliably for Japanese without external tokenizers
            if len(token) >= 2:
                for i in range(len(token) - 1):
                    counts[f"b:{token[i:i+2]}"] += 1
        return counts

    def score(self, query_text: str, candidate_text: str, query_tags: list[str], candidate_tags: list[str]) -> float:
        v1 = self._ngrams(query_text)
        v2 = self._ngrams(candidate_text)
        if not v1 or not v2:
            lexical = 0.0
        else:
            dot = sum(v1[k] * v2[k] for k in v1.keys() & v2.keys())
            n1 = math.sqrt(sum(v * v for v in v1.values()))
            n2 = math.sqrt(sum(v * v for v in v2.values()))
            lexical = dot / (n1 * n2) if n1 and n2 else 0.0

        t1 = {t.lower() for t in query_tags}
        t2 = {t.lower() for t in candidate_tags}
        tag_hits = 0
        for tag in t2:
            if tag in query_text.lower() or tag in t1:
                tag_hits += 1
        tag_score = min(1.0, tag_hits / max(1, min(3, len(t2)))) if t2 else 0.0

        return round(min(1.0, 0.55 * lexical + 0.45 * tag_score), 4)


class SolutionMatcher:
    """Ranks existing solutions by similarity, preconditions, and user-context fit."""

    REUSE_THRESHOLD = 0.52

    def __init__(self, similarity_backend: SimilarityBackend | None = None) -> None:
        self.similarity = similarity_backend or HybridLexicalSimilarity()

    def match(
        self,
        problem: dict[str, Any],
        user_profile: dict[str, Any],
        solutions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        query_text = " ".join(
            [
                problem.get("title", ""),
                problem.get("raw_input", ""),
                problem.get("definition", ""),
                problem.get("objective", ""),
                " ".join(problem.get("constraints", [])),
            ]
        )
        query_tags = problem.get("domain_tags", [])
        user_items = user_profile.get("context_items", [])
        user_blob = " ".join(f"{i['key']} {i['value']}" for i in user_items).lower()
        problem_constraints_blob = " ".join(problem.get("constraints", [])).lower()
        full_constraint_blob = f"{user_blob} {problem_constraints_blob}"

        perm_map = {p["capability"]: p["allowed"] for p in user_profile.get("permissions", [])}

        ranked: list[dict[str, Any]] = []
        for sol in solutions:
            cand_text = " ".join(
                [
                    sol.get("name", ""),
                    sol.get("description", ""),
                    " ".join(sol.get("domain_tags", [])),
                    " ".join(n.get("name", "") + " " + n.get("description", "") for n in sol.get("graph", {}).get("nodes", [])),
                ]
            )
            sim_score = self.similarity.score(query_text, cand_text, query_tags, sol.get("domain_tags", []))

            pre = sol.get("preconditions", {})
            reasons: list[str] = []
            hard_conflict = False

            # 1. Check incompatible constraints against user & problem constraints
            incompat = pre.get("incompatible_constraints", [])
            for bad in incompat:
                if bad.lower() in full_constraint_blob:
                    hard_conflict = True
                    reasons.append(f"制約競合: 解決策は「{bad}」環境と非互換")

            # 2. Check required tools in user environment
            req_tools = pre.get("required_tools", [])
            tool_matches = 0
            missing_tools: list[str] = []
            for tool in req_tools:
                if tool.lower() in user_blob:
                    tool_matches += 1
                else:
                    missing_tools.append(tool)
            if req_tools:
                tool_ratio = tool_matches / len(req_tools)
                if missing_tools:
                    reasons.append(f"不足ツール: {', '.join(missing_tools)}")
                    if tool_matches == 0:
                        hard_conflict = True
            else:
                tool_ratio = 1.0

            # 3. Check permission compatibility
            req_caps = pre.get("required_capabilities", []) or sol.get("required_tools", [])
            denied_caps = [cap for cap in req_caps if perm_map and not perm_map.get(cap, False)]
            if denied_caps:
                hard_conflict = True
                reasons.append(f"権限不足: {', '.join(denied_caps)}")

            # 4. External operation problem should NOT reuse a purely offline template blindly
            if any(k in query_text.lower() for k in ["メール送信", "git push", "外部api送信", "決済"]):
                if not any(cap in req_caps for cap in ["send_email", "git_push", "external_http", "payment_action"]):
                    reasons.append("問題に含まれる外部操作ステップが既存グラフに未定義")
                    sim_score = round(sim_score * 0.45, 4)

            precondition_score = 0.0 if hard_conflict else round(tool_ratio, 4)

            # 5. User context fit (skills + historical success rate)
            pref_skills = pre.get("preferred_skills", [])
            if pref_skills:
                skill_hits = sum(1 for sk in pref_skills if sk.lower() in user_blob)
                skill_fit = skill_hits / len(pref_skills)
            else:
                skill_fit = 0.85

            hist_rate = float(sol.get("success_rate", 0.0)) if int(sol.get("total_runs", 0)) > 0 else 0.75
            user_fit = round(0.6 * skill_fit + 0.4 * hist_rate, 4)

            total_score = round(0.50 * sim_score + 0.25 * precondition_score + 0.25 * user_fit, 4)
            if hard_conflict:
                total_score = round(total_score * 0.25, 4)

            recommended = (not hard_conflict) and (sim_score >= 0.30) and (total_score >= self.REUSE_THRESHOLD)
            if recommended and not reasons:
                reasons.append("高い類似度・前提条件適合・ユーザー適合度を満たすため再利用推奨")
            elif not recommended and not reasons:
                reasons.append("既存解決策との類似度が閾値未満のため新規解決策の生成を推奨")

            ranked.append(
                {
                    "solution_id": sol["id"],
                    "solution_name": sol["name"],
                    "origin": sol.get("origin", "generated"),
                    "current_version": sol.get("current_version", 1),
                    "similarity_score": sim_score,
                    "precondition_score": precondition_score,
                    "user_fit_score": user_fit,
                    "total_score": total_score,
                    "hard_conflict": hard_conflict,
                    "recommended_reuse": recommended,
                    "historical_success_rate": float(sol.get("success_rate", 0.0)),
                    "total_runs": int(sol.get("total_runs", 0)),
                    "reasons": reasons,
                }
            )

        ranked.sort(key=lambda r: (r["recommended_reuse"], r["total_score"]), reverse=True)
        return ranked
