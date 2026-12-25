"""
Module 6 & Module 17: Adaptive Voice & Text Technical Interview Engine.
Orchestrates company-round-tailored interviews across all 100+ companies:
- Deterministic Module 17 state machine & difficulty/depth guards
- Tier-1 bge-small/deterministic coverage + Tier-2 Qwen2.5-3B LLM evaluation
- Postgres JSONB follow-up trees (LLM fallback only when no tree node matches)
- Judge0 coding execution during CODING_Q + 1 complexity/style LLM review
- Turn-based voice delivery proxy tracking + BKT SkillProfile & PerformanceHistory updates
"""

from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Any
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.bkt.service import DEFAULT_BKT, update_mastery
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.collection import InterviewExperience
from app.models.company import Company
from app.models.interview import InterviewMessage, LLMCallLog, TechnicalInterview
from app.models.oa import PerformanceHistory
from app.services.collection.company_mapper import CompanyMapper
from app.services.collection.curated_companies_data import ALL_100_COMPANIES
from app.services.interview_engine.evaluator import TieredInterviewEvaluator
from app.services.interview_engine.question_bank import InterviewQuestionBank
from app.services.interview_engine.state_machine import (
    InterviewOutcome,
    InterviewState,
    adjust_difficulty,
    compute_next_state,
)
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import EloCalibrationService, recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService
from app.services.taxonomy_service import sync_user_taxonomy_skills
from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields

logger = logging.getLogger("uvicorn")

CURATED_BY_ID = {c["company_id"]: c for c in ALL_100_COMPANIES}


class InterviewEngine:
    """Service layer for starting, stepping through, and finalizing technical interviews."""

    @classmethod
    async def _resolve_company_and_round(
        cls,
        db: AsyncSession,
        company_id: str | None,
        round_number: int | None,
    ) -> tuple[str, str, str, dict[str, Any]]:
        """Resolves company metadata and target round blueprint from Postgres or curated fallback."""
        if not company_id or company_id.lower() in ("general", "standard", "none"):
            default_round = {
                "round_number": round_number or 2,
                "round_name": "Technical Interview Simulation",
                "round_type": "coding",
                "difficulty": "Medium",
                "topics": ["Graphs", "Sliding Window", "System Design", "Dynamic Programming"],
                "what_is_asked": "Interactive DSA, problem-solving, live coding, and project deep dive.",
                "questions": [],
                "tips": "Clarify constraints and complexity before coding.",
            }
            return "general", "General Technical Track", "Software Development Engineer", default_round

        # Try exact match, then CompanyMapper
        comp = (
            await db.execute(select(Company).where(Company.company_id == company_id))
        ).scalars().first()
        if not comp:
            _, mapped_slug = CompanyMapper.map_company_name(company_id)
            comp = (
                await db.execute(select(Company).where(Company.company_id == mapped_slug))
            ).scalars().first()

        curated = CURATED_BY_ID.get(comp.company_id if comp else company_id.lower())
        c_id = comp.company_id if comp else (curated["company_id"] if curated else company_id.lower())
        c_name = comp.name if comp else (curated["name"] if curated else company_id.title())

        role = "Software Development Engineer"
        if comp and comp.description and "Target Role: " in comp.description:
            role = comp.description.split("Target Role: ")[-1].rstrip(")")
        elif curated and curated.get("role"):
            role = curated["role"]

        stages = []
        if comp and isinstance(comp.hiring_stages, list) and comp.hiring_stages and isinstance(comp.hiring_stages[0], dict):
            stages = comp.hiring_stages
        elif curated and curated.get("rounds"):
            stages = curated["rounds"]

        chosen_round: dict[str, Any] | None = None
        if stages:
            target_num = round_number or (2 if len(stages) >= 2 else 1)
            for s in stages:
                if s.get("round_number") == target_num:
                    chosen_round = dict(s)
                    break
            if not chosen_round:
                idx = max(0, min(len(stages) - 1, target_num - 1))
                chosen_round = dict(stages[idx])
        else:
            chosen_round = {
                "round_number": round_number or 2,
                "round_name": f"Round {round_number or 2}: Technical Interview",
                "round_type": "coding",
                "difficulty": "Medium",
                "topics": ["Arrays", "Trees", "System Design"],
                "what_is_asked": f"Technical problem solving and engineering depth for {c_name}.",
                "questions": [],
                "tips": "Think aloud clearly and justify time/space trade-offs.",
            }

        return c_id, c_name, role, chosen_round

    @classmethod
    def _pick_next_question(
        cls,
        pool: list[dict[str, Any]],
        asked_ids: list[str],
        target_state: InterviewState,
        difficulty: str,
        weak_topics: set[str],
        recently_seen_ids: list[str] | None = None,
        bkt_mastery: dict[str, float] | None = None,
        company_topics: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Deterministically selects the highest-priority unseen question driven by:
        1) Company round intelligence & curated company problems
        2) Candidate's BKT topic mastery gaps (`SkillProfile`)
        3) Target difficulty match
        """
        seen = set(asked_ids or []) | set(recently_seen_ids or [])
        unasked = [q for q in pool if q["id"] not in seen]
        if not unasked:
            unasked = [q for q in pool if q["id"] not in (asked_ids or [])] or list(pool)

        desired_rt = "coding"
        if target_state == InterviewState.BEHAVIORAL_Q:
            desired_rt = "behavioral"
        elif target_state == InterviewState.PROJECT_Q:
            desired_rt = "project"

        candidates = [q for q in unasked if q.get("round_type") == desired_rt]
        if not candidates and target_state == InterviewState.CONCEPT_Q:
            candidates = [q for q in unasked if q.get("round_type") in ("system_design", "coding")]
        if not candidates:
            candidates = unasked

        comp_topics_l = [t.lower() for t in (company_topics or [])]
        bkt_lower = {k.lower(): float(v) for k, v in (bkt_mastery or {}).items()}

        def _score(q: dict[str, Any]) -> tuple[float, str]:
            score = 0.0
            if str(q["id"]).startswith("comp-"):
                score += 6.0
            q_topics = [t.lower() for t in q.get("topics", [])]
            for qt in q_topics:
                if qt in comp_topics_l:
                    idx = comp_topics_l.index(qt)
                    score += max(1.5, 4.0 - idx * 0.4)
                if qt in weak_topics:
                    score += 2.0
                matched_p = [p for bk, p in bkt_lower.items() if qt == bk or qt in bk or bk in qt]
                if matched_p:
                    min_p = min(matched_p)
                    if min_p < 0.65:
                        score += (0.75 - min_p) * 4.5
                    elif min_p >= 0.80:
                        score -= 0.8
            if q.get("difficulty", "Medium").lower() == difficulty.lower():
                score += 1.5
            return (score, str(q["id"]))

        candidates.sort(key=lambda q: (-_score(q)[0], _score(q)[1]))
        if candidates:
            return candidates[0]
        fallback_pool = InterviewQuestionBank.build_company_round_pool(
            company_id=None,
            company_name="General",
            round_info={"round_type": desired_rt, "topics": company_topics or ["Algorithms", "System Design"]},
        )
        return fallback_pool[0]

    @classmethod
    async def _load_effective_skill_context(
        cls,
        db: AsyncSession,
        user_id: str,
    ) -> tuple[dict[str, float], set[str], str]:
        """Loads prerequisite-adjusted decayed BKT map, weak topic names, and Elo-calibrated target difficulty."""
        try:
            enhanced = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
            eff_map: dict[str, float] = {}
            weak_set: set[str] = set()
            for sk in enhanced.get("skills", []):
                t_name = str(sk.get("topic") or sk.get("topic_name") or "").strip()
                if not t_name:
                    continue
                eff_val = round(float(sk.get("prerequisite_adjusted_mastery", sk.get("mastery_probability", 0.35))), 3)
                eff_map[t_name] = eff_val
                if eff_val < 0.55:
                    weak_set.add(t_name.lower())
            elo_rating = float(enhanced.get("profile", {}).get("elo_rating") or 1200.0)
            return eff_map, weak_set, recommend_target_difficulty(elo_rating)
        except Exception:
            skill_rows = (
                await db.execute(select(SkillProfile).where(SkillProfile.user_id == user_id))
            ).scalars().all()
            eff_map = {s.topic_name: round(float(s.mastery_probability or 0.35), 3) for s in skill_rows}
            weak_set = {s.topic_name.lower() for s in skill_rows if float(s.mastery_probability or 0.35) < 0.55}
            return eff_map, weak_set, "Medium"

    @classmethod
    async def _log_llm_call(
        cls,
        db: AsyncSession,
        interview: TechnicalInterview,
        feature: str,
        meta: dict[str, Any] | None,
    ) -> None:
        if not meta:
            return
        p_tok = int(meta.get("prompt_tokens", 0))
        c_tok = int(meta.get("completion_tokens", 0))
        log = LLMCallLog(
            feature=feature,
            reference_id=interview.id,
            provider=str(meta.get("provider", "deterministic")),
            model=str(meta.get("model", "unknown")),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            latency_ms=int(meta.get("latency_ms", 0)),
        )
        db.add(log)
        if meta.get("provider") not in ("deterministic", "cache"):
            interview.llm_calls_count = (interview.llm_calls_count or 0) + 1
            interview.tokens_used = (interview.tokens_used or 0) + p_tok + c_tok

    @classmethod
    async def _resolve_company_intel(
        cls,
        db: AsyncSession,
        company_id: str | None,
    ) -> dict[str, Any]:
        """Retrieves real stored company intelligence (topic priors, difficulty distribution, verified report count)."""
        if not company_id or company_id.lower() in ("general", "standard", "none"):
            return {
                "company_id": "general",
                "top_topics": ["Arrays", "Trees", "DBMS", "Operating Systems"],
                "difficulty_profile": {"Easy": 0.25, "Medium": 0.55, "Hard": 0.20},
                "verified_reports": 0,
                "source_note": "Standard CS & DSA interview prior",
            }
        comp = (
            await db.execute(select(Company).where(Company.company_id == company_id))
        ).scalars().first()
        exp_rows = (
            await db.execute(
                select(InterviewExperience).where(
                    InterviewExperience.company_id == company_id,
                    InterviewExperience.status == "approved",
                )
            )
        ).scalars().all()

        topic_counts: dict[str, float] = {}
        if comp and isinstance(comp.topic_profile, dict):
            for k, v in comp.topic_profile.items():
                if isinstance(v, (int, float)):
                    topic_counts[str(k)] = float(v)
        if comp and isinstance(comp.hiring_stages, list):
            for stg in comp.hiring_stages:
                if isinstance(stg, dict):
                    for t in stg.get("topics") or []:
                        topic_counts[str(t)] = topic_counts.get(str(t), 0.0) + 1.0
        for exp in exp_rows:
            for r in exp.rounds or []:
                if isinstance(r, dict):
                    for t in r.get("topics") or []:
                        topic_counts[str(t)] = topic_counts.get(str(t), 0.0) + 1.0

        sorted_topics = [
            k for k, _ in sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)
        ][:6]
        diff_prof = (comp.difficulty_profile if comp and isinstance(comp.difficulty_profile, dict) else {}) or {
            "Easy": 0.2,
            "Medium": 0.6,
            "Hard": 0.2,
        }
        return {
            "company_id": company_id,
            "top_topics": sorted_topics or ["Arrays", "Graphs", "System Design"],
            "difficulty_profile": diff_prof,
            "verified_reports": len(exp_rows),
            "source_note": (
                f"Retrieved from {len(exp_rows)} verified interview report(s) + company stage profile"
                if exp_rows
                else "Derived from structured company round syllabus (confidence increases as reports accumulate)"
            ),
        }

    @classmethod
    def _score_dimensions_averages(cls, turn_evidence: list[dict[str, Any]]) -> dict[str, float]:
        keys = [
            "technical_correctness",
            "conceptual_understanding",
            "logical_reasoning",
            "problem_solving",
            "communication_clarity",
            "complexity_analysis",
            "depth_of_explanation",
        ]
        avgs: dict[str, float] = {}
        for k in keys:
            vals = [
                float(e["dimensions"][k]) * 100.0
                for e in turn_evidence
                if isinstance(e.get("dimensions"), dict) and e["dimensions"].get(k) is not None
            ]
            if vals:
                avgs[k] = round(sum(vals) / len(vals), 1)
        return avgs

    @classmethod
    def _map_topic_to_taxonomy(cls, raw_topic: str) -> list[tuple[str, str, str]]:
        """Maps interview topic labels to canonical taxonomy IDs (`taxonomy.yaml`) for unified BKT updates."""
        t = (raw_topic or "").lower().strip()
        if not t or any(k in t for k in ("self intro", "background", "general", "warmup", "ownership", "leadership", "conflict")):
            return []
        mapping = [
            (["array"], ("arrays", "Arrays", "DSA")),
            (["string"], ("strings", "Strings", "DSA")),
            (["linked list"], ("linked-lists", "Linked Lists", "DSA")),
            (["monotonic", "stack", "queue"], ("stacks-queues", "Stacks & Queues", "DSA")),
            (["bst", "binary search tree"], ("binary-search-trees", "Binary Search Trees (BST)", "DSA")),
            (["tree"], ("trees", "Binary Trees", "DSA")),
            (["graph", "bfs", "dfs", "dijkstra", "topological", "shortest path"], ("graphs", "Graphs", "DSA")),
            (["dynamic programming", "dp", "memoization", "tabulation", "knapsack"], ("dynamic-programming", "Dynamic Programming", "DSA")),
            (["greedy"], ("greedy", "Greedy Algorithms", "DSA")),
            (["binary search"], ("binary-search", "Binary Search", "DSA")),
            (["sliding window"], ("sliding-window", "Sliding Window", "DSA")),
            (["two pointer"], ("two-pointers", "Two Pointers", "DSA")),
            (["heap", "priority queue"], ("heaps", "Heaps & Priority Queues", "DSA")),
            (["backtrack"], ("backtracking", "Backtracking", "DSA")),
            (["trie"], ("trie", "Trie (Prefix Tree)", "DSA")),
            (["recursion"], ("recursion", "Recursion & Divide and Conquer", "DSA")),
            (["hash", "map"], ("hashing", "Hashing & Hash Tables", "DSA")),
            (["operating system", "virtual memory", "paging", "tlb", "scheduling", "process", "thread"], ("operating-systems", "Operating Systems", "CS Fundamentals")),
            (["concurrency", "deadlock", "mutex", "semaphore", "lock"], ("concurrency-sync", "Concurrency & Deadlocks", "CS Fundamentals")),
            (["transaction", "acid", "mvcc", "b-tree", "b+tree", "indexing"], ("transactions-indexing", "Transactions & B-Trees", "CS Fundamentals")),
            (["dbms", "normalization", "schema"], ("dbms-core", "DBMS & SQL", "CS Fundamentals")),
            (["sql"], ("sql-queries", "SQL Query Crafting", "Languages")),
            (["http", "https", "tls", "dns", "websocket"], ("application-protocols", "Application Protocols", "CS Fundamentals")),
            (["network", "tcp", "udp"], ("computer-networks", "Computer Networks", "CS Fundamentals")),
            (["design pattern"], ("design-patterns", "Design Patterns", "CS Fundamentals")),
            (["oop", "object-oriented", "solid", "polymorphism"], ("oop-design", "Object-Oriented Design (LLD)", "CS Fundamentals")),
            (["system design", "redis", "caching", "scalability", "architecture"], ("system-design-hld", "System Design (HLD)", "CS Fundamentals")),
            (["python"], ("python-lang", "Python", "Languages")),
            (["java"], ("java-lang", "Java", "Languages")),
            (["c++"], ("cpp-lang", "C++", "Languages")),
            (["javascript", "typescript"], ("javascript-lang", "JavaScript / TypeScript", "Languages")),
        ]
        matched: list[tuple[str, str, str]] = []
        seen_ids: set[str] = set()
        for keywords, target in mapping:
            if any(k in t for k in keywords) and target[0] not in seen_ids:
                seen_ids.add(target[0])
                matched.append(target)
        if not matched:
            slug = t.replace(" ", "-")
            matched.append((slug, raw_topic.strip(), "DSA"))
        return matched

    @classmethod
    async def _update_bkt_skill(
        cls,
        db: AsyncSession,
        user_id: str,
        topics: list[str],
        score: float,
    ) -> dict[str, dict[str, Any]]:
        """
        Updates candidate's unified taxonomy `SkillProfile` rows using Bayesian Knowledge Tracing (BKT)
        and returns `{topic_name: {prior, posterior, correct, ...}}`.
        """
        is_correct = score >= 0.65
        await sync_user_taxonomy_skills(db, user_id)

        all_skills = (
            await db.execute(select(SkillProfile).where(SkillProfile.user_id == user_id))
        ).scalars().all()
        by_id = {s.topic_id: s for s in all_skills}
        by_name = {s.topic_name.lower(): s for s in all_skills}

        deltas: dict[str, dict[str, Any]] = {}
        updated_ids: set[str] = set()
        for raw_topic in (topics or [])[:3]:
            canonical_targets = cls._map_topic_to_taxonomy(raw_topic)
            for tid, tname, cat in canonical_targets:
                if tid in updated_ids:
                    continue
                updated_ids.add(tid)
                skill = by_id.get(tid) or by_name.get(tname.lower())
                prior = float(skill.mastery_probability or 0.35) if skill else 0.35
                updated_p = update_mastery(prior, is_correct, DEFAULT_BKT)
                if skill:
                    sync_skill_bkt_fields(skill, updated_p)
                    skill.attempts = int(skill.attempts or 0) + 1
                else:
                    new_sp = SkillProfile(
                        user_id=user_id,
                        topic_id=tid,
                        topic_name=tname,
                        category=cat,
                        mastery_probability=updated_p,
                        bkt_mastery=updated_p,
                        proficiency=updated_p,
                        attempts=1,
                    )
                    db.add(new_sp)
                    by_id[tid] = new_sp
                deltas[tname] = {
                    "topic_id": tid,
                    "prior": round(prior, 3),
                    "posterior": round(updated_p, 3),
                    "correct": is_correct,
                    "p_learn": DEFAULT_BKT["p_learn"],
                    "p_guess": DEFAULT_BKT["p_guess"],
                    "p_slip": DEFAULT_BKT["p_slip"],
                }
        return deltas

    @classmethod
    def _extract_intro_highlights(cls, intro_text: str) -> list[str]:
        """Deterministically extracts mentioned tech stack/project topics from self-intro."""
        lower = (intro_text or "").lower()
        catalog = [
            ("Python", "python"), ("Java", "java"), ("C++", "c++"),
            ("JavaScript", "javascript"), ("TypeScript", "typescript"),
            ("React", "react"), ("FastAPI", "fastapi"), ("Node.js", "node"),
            ("PostgreSQL", "postgres"), ("SQL", "sql"), ("Redis", "redis"),
            ("Docker", "docker"), ("Kubernetes", "kubernetes"), ("AWS", "aws"),
            ("Machine Learning", "machine learning"), ("Microservices", "microservice"),
            ("System Design", "system design"), ("APIs", "api"), ("DSA", "dsa"),
            ("Distributed Systems", "distributed"), ("Caching", "cach"),
        ]
        found: list[str] = []
        for label, key in catalog:
            if key in lower and label not in found:
                found.append(label)
        return found[:4]

    @classmethod
    def _default_criteria_for_state(cls, state_name: str, round_type: str) -> list[str]:
        if state_name == InterviewState.INTRO.value:
            return ["Background Summary", "Technical Stack", "Project Impact"]
        if state_name == InterviewState.CODING_Q.value:
            return ["Algorithm Choice", "Time Complexity", "Space Complexity", "Edge Cases"]
        if state_name == InterviewState.BEHAVIORAL_Q.value or round_type == "behavioral":
            return ["Situation & Task", "Individual Action", "Quantified Result"]
        if state_name == InterviewState.PROJECT_Q.value:
            return ["Architecture Clarity", "Bottleneck Analysis", "Design Trade-offs"]
        if round_type == "system_design":
            return ["API & Data Model", "Scalability", "Concurrency & Trade-offs"]
        return ["Time Complexity", "Space Complexity", "Edge Cases"]

    @classmethod
    async def start_session(
        cls,
        db: AsyncSession,
        user_id: str,
        company_id: str | None = None,
        round_number: int | None = None,
        interaction_mode: str = "voice",
        duration_minutes: int = 30,
        user_name: str | None = None,
        role: str | None = None,
        category: str | None = None,
        difficulty: str | None = None,
        language: str = "English",
    ) -> dict[str, Any]:
        c_id, c_name, resolved_role, round_info = await cls._resolve_company_and_round(
            db=db,
            company_id=company_id,
            round_number=round_number,
        )
        final_role = (role or "").strip() or resolved_role
        company_intel = await cls._resolve_company_intel(db=db, company_id=c_id)
        round_type = InterviewQuestionBank.normalize_round_type(
            round_info.get("round_type"),
            round_info.get("round_name"),
            category=category,
        )
        diff_mode = (difficulty or "").strip() or "Adaptive"
        if diff_mode not in ("Easy", "Medium", "Hard", "Adaptive"):
            diff_mode = "Adaptive"
        starting_diff = round_info.get("difficulty", "Medium") if diff_mode == "Adaptive" else diff_mode
        if starting_diff not in ("Easy", "Medium", "Hard"):
            starting_diff = "Medium"

        pool = InterviewQuestionBank.build_company_round_pool(
            company_id=c_id,
            company_name=c_name,
            round_info=round_info,
            category=category,
            company_intel=company_intel,
        )

        # Always start with a natural Self-Introduction (`INTRO`), NOT directly with a DSA problem
        first_name = (user_name or "").strip().split(" ")[0] if user_name else ""
        greeting_name = f" {first_name}" if first_name else ""
        round_label = category.strip() if category and category.strip() else (round_info.get("round_name") or f"Round {round_info.get('round_number', 2)}")
        focus_topics_list = (
            [category.strip()]
            if category and category.strip() and category.strip() not in ("Mixed technical interview", "Core CS fundamentals")
            else (round_info.get("topics") or company_intel.get("top_topics") or ["problem solving"])
        )
        focus_topics = ", ".join(focus_topics_list[:3])

        intro_question = {
            "id": "iv-intro-self",
            "round_type": "intro",
            "topics": ["Self Introduction", "Background & Projects"],
            "difficulty": "Warmup",
            "criteria_tags": ["Background Summary", "Core Tech Stack", "Key Project"],
            "prompt": (
                f"Hi{greeting_name}, welcome to your {round_label} interview for the {final_role} role. "
                f"Today we'll explore {focus_topics} interactively. "
                "To get started, briefly introduce yourself, share your background, and walk me through one technical project you built."
            ),
            "key_points": [],
            "follow_up_tree": {},
        }

        max_questions = 3 if duration_minutes <= 15 else (4 if duration_minutes <= 30 else (6 if duration_minutes <= 45 else 8))
        now = datetime.now(timezone.utc)
        deadline = now + timedelta(minutes=duration_minutes)

        # Seed initial effective BKT mastery map (decayed + prerequisite-adjusted)
        bkt_snapshot, _, _ = await cls._load_effective_skill_context(db, user_id)
        for ft in focus_topics_list[:4]:
            if ft not in bkt_snapshot:
                bkt_snapshot[ft] = 0.35

        # Fetch recently asked question/coding IDs for this user so interviews never repeat the exact same Q1
        recent_rows = (
            await db.execute(
                select(TechnicalInterview)
                .where(TechnicalInterview.user_id == user_id)
                .order_by(desc(TechnicalInterview.created_at))
                .limit(8)
            )
        ).scalars().all()
        recently_seen_ids: list[str] = []
        for rr in recent_rows:
            st = rr.session_state or {}
            for qid in st.get("asked_question_ids") or []:
                if qid not in recently_seen_ids:
                    recently_seen_ids.append(qid)
            cp = st.get("current_coding_problem") or {}
            if cp.get("id") and cp["id"] not in recently_seen_ids:
                recently_seen_ids.append(cp["id"])

        session_state = {
            "question_pool": pool,
            "asked_question_ids": [],
            "recently_seen_ids": recently_seen_ids,
            "current_question": intro_question,
            "parent_question_state": InterviewState.INTRO.value,
            "coding_completed": round_type not in ("coding", "mixed"),
            "current_coding_problem": None,
            "intro_highlights": [],
            "intro_text": "",
            "intro_attempts": 0,
            "topic_scores": {},
            "bkt_mastery": bkt_snapshot,
            "bkt_updates": [],
            "turn_evidence": [],
            "followup_history": [],
            "missing_concepts": [],
            "incorrect_claims": [],
            "last_summary": "Started interview with candidate self-introduction.",
            "round_info": round_info,
            "company_intel": company_intel,
            "config": {
                "company_id": c_id,
                "role": final_role,
                "category": category or "Company Round Default",
                "difficulty_mode": diff_mode,
                "duration_minutes": duration_minutes,
                "language": language or "English",
                "interaction_mode": interaction_mode,
            },
        }

        interview = TechnicalInterview(
            user_id=user_id,
            company_id=c_id,
            company_name=c_name,
            role=final_role,
            round_number=int(round_info.get("round_number") or (round_number or 2)),
            round_name=round_label,
            round_type=round_type,
            interaction_mode=interaction_mode if interaction_mode in ("voice", "text") else "voice",
            current_state=InterviewState.INTRO.value,
            status="in_progress",
            difficulty_level=starting_diff,
            depth=0,
            question_count=0,
            max_questions=max_questions,
            duration_minutes=duration_minutes,
            start_ts=now,
            deadline=deadline,
            session_state=session_state,
            delivery_metrics={
                "voice_turns": 0,
                "total_words": 0,
                "total_duration_seconds": 0.0,
                "total_fillers": 0,
                "avg_wpm": 0.0,
                "filler_rate_percent": 0.0,
                "delivery_proxy_score": 0.0,
                "is_proxy": True,
            },
        )
        db.add(interview)
        await db.flush()

        opening_msg = InterviewMessage(
            interview_id=interview.id,
            turn_index=0,
            sender="interviewer",
            state=InterviewState.INTRO.value,
            question_id=intro_question["id"],
            content=intro_question["prompt"],
            input_mode="text",
            evaluation={},
        )
        db.add(opening_msg)
        await db.commit()
        await db.refresh(interview)

        return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

    @classmethod
    async def get_session(
        cls,
        db: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> dict[str, Any]:
        interview = await db.get(TechnicalInterview, session_id)
        if not interview or interview.user_id != user_id:
            raise ValueError("Interview session not found")

        msgs = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == interview.id)
                .order_by(InterviewMessage.turn_index)
            )
        ).scalars().all()

        now = datetime.now(timezone.utc)
        deadline = interview.deadline
        if deadline and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        time_remaining = max(0, int((deadline - now).total_seconds())) if deadline else 0

        state = interview.session_state or {}
        curr_q = state.get("current_question") or {}

        return {
            "session_id": interview.id,
            "company_id": interview.company_id,
            "company_name": interview.company_name,
            "role": interview.role,
            "round_number": interview.round_number,
            "round_name": interview.round_name,
            "round_type": interview.round_type,
            "interaction_mode": interview.interaction_mode,
            "current_state": interview.current_state,
            "status": interview.status,
            "difficulty_level": interview.difficulty_level,
            "depth": interview.depth,
            "question_count": interview.question_count,
            "max_questions": interview.max_questions,
            "duration_minutes": interview.duration_minutes,
            "time_remaining_seconds": time_remaining,
            "round_info": state.get("round_info") or {},
            "config": state.get("config") or {},
            "company_intel": state.get("company_intel") or {},
            "bkt_mastery": state.get("bkt_mastery") or {},
            "current_question": {
                "id": curr_q.get("id"),
                "topics": curr_q.get("topics", []),
                "difficulty": curr_q.get("difficulty", interview.difficulty_level),
                "prompt": curr_q.get("prompt", ""),
                "criteria_tags": curr_q.get("criteria_tags") or cls._default_criteria_for_state(interview.current_state, interview.round_type),
            } if curr_q else None,
            "coding_problem": state.get("current_coding_problem"),
            "overall_score": interview.overall_score,
            "technical_score": interview.technical_score,
            "delivery_metrics": interview.delivery_metrics or {},
            "telemetry": {
                "llm_calls_count": interview.llm_calls_count or 0,
                "tier1_only_turns": interview.tier1_only_turns or 0,
                "tier2_llm_turns": interview.tier2_llm_turns or 0,
                "tokens_used": interview.tokens_used or 0,
            },
            "final_report": interview.final_report or {},
            "messages": [
                {
                    "id": m.id,
                    "turn_index": m.turn_index,
                    "sender": m.sender,
                    "state": m.state,
                    "question_id": m.question_id,
                    "content": m.content,
                    "input_mode": m.input_mode,
                    "evaluation": m.evaluation or {},
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in msgs
            ],
        }

    @classmethod
    def _merge_delivery_metrics(
        cls,
        existing: dict[str, Any],
        turn_delivery: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not turn_delivery or not turn_delivery.get("word_count"):
            return existing
        voice_turns = int(existing.get("voice_turns", 0)) + 1
        total_words = int(existing.get("total_words", 0)) + int(turn_delivery.get("word_count", 0))
        total_dur = float(existing.get("total_duration_seconds", 0.0)) + float(turn_delivery.get("duration_seconds", 0.0))
        total_fillers = int(existing.get("total_fillers", 0)) + int(turn_delivery.get("filler_count", 0))
        avg_wpm = round((total_words / total_dur) * 60.0, 1) if total_dur > 0 else float(turn_delivery.get("wpm", 0.0))
        filler_rate = round((total_fillers / total_words) * 100.0, 1) if total_words > 0 else 0.0
        prev_proxy = float(existing.get("delivery_proxy_score", 0.0))
        curr_proxy = float(turn_delivery.get("delivery_proxy_score", 0.0))
        avg_proxy = round(((prev_proxy * (voice_turns - 1)) + curr_proxy) / voice_turns, 1)
        return {
            "voice_turns": voice_turns,
            "total_words": total_words,
            "total_duration_seconds": round(total_dur, 1),
            "total_fillers": total_fillers,
            "avg_wpm": avg_wpm,
            "filler_rate_percent": filler_rate,
            "delivery_proxy_score": avg_proxy,
            "last_turn": turn_delivery,
            "is_proxy": True,
        }

    @classmethod
    async def process_turn(
        cls,
        db: AsyncSession,
        session_id: str,
        user_id: str,
        answer_text: str,
        input_mode: str = "text",
        delivery_turn: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        interview = await db.get(TechnicalInterview, session_id)
        if not interview or interview.user_id != user_id:
            raise ValueError("Interview session not found")
        if interview.status == "completed":
            return await cls.get_session(db, session_id, user_id)

        state = dict(interview.session_state or {})
        curr_q = state.get("current_question") or {}
        curr_state_enum = InterviewState(interview.current_state)

        msgs = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == interview.id)
                .order_by(InterviewMessage.turn_index)
            )
        ).scalars().all()
        next_turn_idx = (msgs[-1].turn_index + 1) if msgs else 0

        # Special natural handling for Self-Introduction (`INTRO`) -> stay on mic-check, or advance to Q1
        if curr_state_enum == InterviewState.INTRO:
            if input_mode == "voice" and delivery_turn:
                interview.delivery_metrics = cls._merge_delivery_metrics(
                    interview.delivery_metrics or {},
                    delivery_turn,
                )

            intro_attempts = int(state.get("intro_attempts") or 0) + 1
            state["intro_attempts"] = intro_attempts
            prior_intro = state.get("intro_text", "")
            # Reject speaker-bleed echo if mic accidentally captured the interviewer's own greeting
            clean_ans_toks = [w for w in re.findall(r"[a-z0-9]+", answer_text.lower()) if len(w) > 2]
            prompt_toks = set(re.findall(r"[a-z0-9]+", (curr_q.get("prompt") or "").lower()))
            echo_ratio = (
                sum(1 for w in clean_ans_toks if w in prompt_toks) / len(clean_ans_toks)
                if clean_ans_toks
                else 0.0
            )
            is_echo = 0 < len(clean_ans_toks) <= 14 and echo_ratio >= 0.72 and intro_attempts < 4
            combined_intro = prior_intro if is_echo else f"{prior_intro} {answer_text}".strip()[:1200]
            state["intro_text"] = combined_intro
            highlights = cls._extract_intro_highlights(combined_intro)

            round_info = state.get("round_info") or {}
            round_focus = round_info.get("what_is_asked") or ""
            round_topics = round_info.get("topics") or []

            first_q_state = (
                InterviewState.BEHAVIORAL_Q
                if interview.round_type == "behavioral"
                else InterviewState.CONCEPT_Q
            )
            await sync_user_taxonomy_skills(db, user_id)
            bkt_map, weak_topics, elo_diff = await cls._load_effective_skill_context(db, user_id)
            comp_topics = list(dict.fromkeys([
                *(round_topics or []),
                *((state.get("company_intel") or {}).get("top_topics") or []),
            ]))
            target_diff = (
                elo_diff
                if (state.get("config") or {}).get("difficulty_mode", "Adaptive") == "Adaptive"
                else (interview.difficulty_level or "Medium")
            )
            seed_q = dict(
                cls._pick_next_question(
                    pool=state.get("question_pool") or [],
                    asked_ids=state.get("asked_question_ids") or [],
                    target_state=first_q_state,
                    difficulty=target_diff,
                    weak_topics=weak_topics,
                    recently_seen_ids=state.get("recently_seen_ids") or [],
                    bkt_mastery=bkt_map,
                    company_topics=comp_topics,
                )
            )

            intro_res, intro_meta = await TieredInterviewEvaluator.evaluate_intro_turn(
                intro_text=answer_text,
                role=interview.role or "Software Development Engineer",
                round_name=interview.round_name or "Technical Interview",
                round_type=interview.round_type,
                round_focus=round_focus,
                round_topics=round_topics,
                seed_question=seed_q,
                highlights=highlights,
                intro_attempts=intro_attempts,
                prior_intro_text=prior_intro,
            )
            await cls._log_llm_call(db, interview, "interview_intro", intro_meta)

            db.add(
                InterviewMessage(
                    interview_id=interview.id,
                    turn_index=next_turn_idx,
                    sender="candidate",
                    state=InterviewState.INTRO.value,
                    question_id=curr_q.get("id"),
                    content=answer_text,
                    input_mode=input_mode,
                    evaluation={
                        "tier_used": "intro_check" if not intro_res.get("intro_complete") else "intro_acknowledgement",
                        "outcome": "pending_intro" if not intro_res.get("intro_complete") else "completed",
                        "intro_highlights": highlights,
                        "delivery": delivery_turn or {},
                    },
                )
            )
            next_turn_idx += 1

            if not intro_res.get("intro_complete"):
                # Candidate was checking mic/audio or hasn't given a real intro yet -> STAY in INTRO!
                stay_reply = intro_res.get("reaction_and_transition") or (
                    "Yes, I can hear you clearly! Whenever you're ready, please share your self-introduction, background, and a key project."
                )
                db.add(
                    InterviewMessage(
                        interview_id=interview.id,
                        turn_index=next_turn_idx,
                        sender="interviewer",
                        state=InterviewState.INTRO.value,
                        question_id=curr_q.get("id"),
                        content=stay_reply,
                        input_mode="text",
                        evaluation={"staying_in_intro": True},
                    )
                )
                interview.session_state = state
                flag_modified(interview, "session_state")
                await db.commit()
                await db.refresh(interview)
                return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

            # Real intro complete -> store highlights and sync Question Card with Q1
            state["intro_highlights"] = highlights

            detailed_q = (intro_res.get("detailed_question") or seed_q["prompt"]).strip()
            q_topics = intro_res.get("topics") or seed_q.get("topics") or round_topics[:3]
            q_criteria = intro_res.get("criteria_tags") or cls._default_criteria_for_state(first_q_state.value, interview.round_type)
            q_kps = intro_res.get("expected_key_points") or seed_q.get("key_points") or []

            asked = list(state.get("asked_question_ids") or [])
            if seed_q["id"] not in asked:
                asked.append(seed_q["id"])
            state["asked_question_ids"] = asked

            # For DSA/Coding rounds, open Q1 directly as CODING_Q with an unseen coding problem
            # so the Coding Screen sidebar is immediately visible alongside interactive voice discussion!
            if interview.round_type == "coding":
                target_state = InterviewState.CODING_Q
                coding_prob = InterviewQuestionBank.pick_coding_problem(
                    company_id=interview.company_id,
                    topics=list(dict.fromkeys([*comp_topics, *q_topics])),
                    difficulty=interview.difficulty_level or "Medium",
                    exclude_ids=state.get("recently_seen_ids") or [],
                    bkt_mastery=bkt_map,
                )
                state["current_coding_problem"] = coding_prob
                if coding_prob["id"] not in asked:
                    asked.append(coding_prob["id"])
                state["asked_question_ids"] = asked
                detailed_q = (
                    f"{coding_prob['title']}\n\n{coding_prob['description']}\n\n"
                    "Start by walking me through your approach, time/space complexity, and edge cases out loud, "
                    "then implement your solution in the Code Editor on the right."
                )
                q_topics = coding_prob.get("topics", q_topics)
                q_criteria = ["Optimal Approach", "Time Complexity", "Space Complexity", "Edge Cases"]
            else:
                target_state = first_q_state
                state["current_coding_problem"] = None

            synced_q = {
                "id": seed_q["id"],
                "round_type": seed_q.get("round_type", interview.round_type),
                "topics": q_topics,
                "difficulty": seed_q.get("difficulty", interview.difficulty_level or "Medium"),
                "criteria_tags": q_criteria,
                "prompt": detailed_q,
                "key_points": q_kps,
                "follow_up_tree": seed_q.get("follow_up_tree") or {},
            }
            state["current_question"] = synced_q
            state["parent_question_state"] = target_state.value
            state["last_summary"] = (
                f"Candidate introduced background ({', '.join(highlights) or 'general CS'}); asked Q1 on {', '.join(q_topics[:2])}."
            )

            interview.current_state = target_state.value
            interview.question_count = 1
            interview.depth = 0

            reaction = (intro_res.get("reaction_and_transition") or "Thanks for sharing your background!").strip()
            full_msg = f"{reaction}\n\n{detailed_q}"

            db.add(
                InterviewMessage(
                    interview_id=interview.id,
                    turn_index=next_turn_idx,
                    sender="interviewer",
                    state=target_state.value,
                    question_id=synced_q["id"],
                    content=full_msg,
                    input_mode="text",
                    evaluation={"transition_from": InterviewState.INTRO.value, "outcome": "strong"},
                )
            )
            interview.session_state = state
            flag_modified(interview, "session_state")
            await db.commit()
            await db.refresh(interview)
            return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

        # 1. Interactive LLM Evaluation (every candidate reply is sent to Groq LLM when available)
        round_info = state.get("round_info") or {}
        round_focus = round_info.get("what_is_asked") or ""
        round_topics = round_info.get("topics") or []
        eval_res, llm_meta = await TieredInterviewEvaluator.evaluate_answer(
            question_id=curr_q.get("id", "q"),
            question_prompt=curr_q.get("prompt", ""),
            key_points=curr_q.get("key_points", []),
            answer=answer_text,
            last_summary=state.get("last_summary", ""),
            round_type=interview.round_type,
            role=interview.role or "Software Development Engineer",
            round_name=interview.round_name or "Technical Interview",
            round_focus=round_focus,
            always_use_llm=True,
        )
        await cls._log_llm_call(db, interview, "interview_tier2", llm_meta)

        if llm_meta and llm_meta.get("provider") not in ("deterministic", None):
            interview.tier2_llm_turns = (interview.tier2_llm_turns or 0) + 1
        else:
            interview.tier1_only_turns = (interview.tier1_only_turns or 0) + 1

        # Update delivery proxy if voice turn
        if input_mode == "voice" and delivery_turn:
            interview.delivery_metrics = cls._merge_delivery_metrics(
                interview.delivery_metrics or {},
                delivery_turn,
            )

        # Save candidate turn message
        eval_payload = {
            "tier_used": eval_res["tier_used"],
            "score": round(eval_res["score"] * 100, 1),
            "coverage": eval_res["coverage"],
            "covered": eval_res["covered"],
            "missing": eval_res["missing"],
            "identified_gaps": eval_res.get("identified_gaps", eval_res["missing"]),
            "concepts_mentioned": eval_res.get("concepts_mentioned", []),
            "dimensions": eval_res.get("dimensions", {}),
            "next_action": eval_res.get("next_action", "ASK_FOLLOWUP"),
            "followup_strategy": eval_res.get("followup_strategy", "concept_clarification"),
            "incorrect_claims": eval_res["incorrect_claims"],
            "outcome": eval_res["outcome"].value if isinstance(eval_res["outcome"], InterviewOutcome) else str(eval_res["outcome"]),
            "delivery": delivery_turn or {},
        }
        cand_msg = InterviewMessage(
            interview_id=interview.id,
            turn_index=next_turn_idx,
            sender="candidate",
            state=interview.current_state,
            question_id=curr_q.get("id"),
            content=answer_text,
            input_mode=input_mode,
            evaluation=eval_payload,
        )
        db.add(cand_msg)
        next_turn_idx += 1

        # 2. Record topic scores, 7-dim evidence, missing concepts, and BKT updates
        turn_score_pct = round(eval_res["score"] * 100, 1)
        topic_scores = dict(state.get("topic_scores") or {})
        for t in curr_q.get("topics") or ["General"]:
            topic_scores.setdefault(t, []).append(turn_score_pct)

        bkt_deltas = await cls._update_bkt_skill(
            db=db,
            user_id=user_id,
            topics=curr_q.get("topics", []),
            score=float(eval_res["score"]),
        )
        bkt_mastery = dict(state.get("bkt_mastery") or {})
        for b_topic, b_info in bkt_deltas.items():
            bkt_mastery[b_topic] = b_info["posterior"]
        state["bkt_mastery"] = bkt_mastery

        # Update Elo calibration + log mistake error tags (Phase 1 skill intelligence)
        primary_topic = (curr_q.get("topics") or ["General"])[0]
        mapped_t = cls._map_topic_to_taxonomy(primary_topic)
        elo_topic_id = mapped_t[0][0] if mapped_t else f"top-{primary_topic.lower().replace(' ', '-')[:30]}"
        await EloCalibrationService.record_attempt_elo(
            db=db,
            user_id=user_id,
            question_id=str(curr_q.get("id") or "interview-q"),
            observed_score=max(0.0, min(1.0, float(eval_res["score"]))),
            attempt_id=f"iv:{interview.id}:{cand_msg.turn_index}",
            topic_id=elo_topic_id,
            difficulty=str(curr_q.get("difficulty") or interview.difficulty_level or "Medium"),
        )
        err_tags = list(eval_res.get("incorrect_claims") or [])
        if float(eval_res["score"]) < 0.6:
            err_tags.extend(list(eval_res.get("missing") or [])[:2])
        if err_tags:
            await SkillAnalyticsService.log_error_tags(
                db=db,
                user_id=user_id,
                attempt_id=f"iv:{interview.id}:{cand_msg.turn_index}",
                question_id=str(curr_q.get("id") or "interview-q"),
                topic_id=elo_topic_id,
                tags=err_tags[:5],
            )
        ev_score = max(0.0, min(1.0, float(eval_res["score"])))
        await record_attempt_event(
            db,
            user_id=user_id,
            item_id=str(curr_q.get("id") or "interview-q"),
            item_type=str(curr_q.get("type") or interview.current_state or "concept"),
            source="interview",
            session_id=interview.id,
            verdict="correct" if ev_score >= 0.7 else ("partial" if ev_score >= 0.4 else "incorrect"),
            score=ev_score,
            partial=ev_score,
            error_tags=err_tags[:5],
            hint_level=int(state.get("hints_used") or 0) if state.get("hints_used") is not None else None,
            topic_id=elo_topic_id,
            difficulty=str(curr_q.get("difficulty") or interview.difficulty_level or "Medium"),
            company_id=interview.company_id,
            source_event_key=f"iv:{interview.id}:{cand_msg.turn_index}",
        )

        turn_evidence = list(state.get("turn_evidence") or [])
        turn_evidence.append({
            "state": interview.current_state,
            "question_prompt": (curr_q.get("prompt") or "")[:240],
            "topics": curr_q.get("topics") or ["General"],
            "score_pct": turn_score_pct,
            "dimensions": eval_res.get("dimensions", {}),
            "followup_strategy": eval_res.get("followup_strategy"),
            "candidate_reply": answer_text[:400],
            "assessment": eval_res.get("one_line_summary", ""),
            "missing": eval_res.get("missing", [])[:4],
            "incorrect_claims": eval_res.get("incorrect_claims", [])[:3],
        })
        state["turn_evidence"] = turn_evidence

        missing_all = list(state.get("missing_concepts") or [])
        for m in eval_res.get("missing", []):
            if m not in missing_all:
                missing_all.append(m)

        incorrect_all = list(state.get("incorrect_claims") or [])
        for ic in eval_res.get("incorrect_claims", []):
            if ic not in incorrect_all:
                incorrect_all.append(ic)

        # Special interactive handling when candidate speaks/discusses approach during CODING_Q:
        # Respond conversationally & keep the Coding Screen open until candidate submits code!
        if curr_state_enum == InterviewState.CODING_Q and state.get("current_coding_problem"):
            llm_reaction = (eval_res.get("interviewer_reaction") or "").strip()
            llm_followup = (eval_res.get("follow_up_question") or "").strip()
            if llm_reaction or llm_followup:
                coding_reply = f"{llm_reaction} {llm_followup}".strip()
                if "editor" not in coding_reply.lower() and "code" not in coding_reply.lower():
                    coding_reply += " Feel free to start writing your solution in the Code Editor and run the test cases when ready."
            else:
                coding_reply = (
                    "Good thinking — go ahead and implement that approach in the Code Editor on the right, "
                    "and run the sample test cases when you're ready to submit."
                )

            interview.current_state = InterviewState.CODING_Q.value
            state["last_summary"] = eval_res.get("one_line_summary") or state.get("last_summary", "")
            db.add(
                InterviewMessage(
                    interview_id=interview.id,
                    turn_index=next_turn_idx,
                    sender="interviewer",
                    state=InterviewState.CODING_Q.value,
                    question_id=curr_q.get("id"),
                    content=coding_reply,
                    input_mode="text",
                    evaluation={"coding_discussion": True},
                )
            )
            interview.session_state = state
            flag_modified(interview, "session_state")
            await db.commit()
            await db.refresh(interview)
            return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

        # 3. Deterministic State Machine Transition (Module 17)
        outcome = eval_res["outcome"]
        if not isinstance(outcome, InterviewOutcome):
            outcome = InterviewOutcome(str(outcome))

        now = datetime.now(timezone.utc)
        deadline = interview.deadline.replace(tzinfo=timezone.utc) if interview.deadline.tzinfo is None else interview.deadline
        time_remaining = max(0, int((deadline - now).total_seconds()))

        parent_state_str = state.get("parent_question_state") or interview.current_state
        try:
            parent_state_enum = InterviewState(parent_state_str)
        except ValueError:
            parent_state_enum = curr_state_enum

        next_state, new_depth = compute_next_state(
            current_state=curr_state_enum,
            outcome=outcome,
            round_type=interview.round_type,
            depth=interview.depth or 0,
            question_count=interview.question_count or 1,
            max_questions=interview.max_questions or 5,
            time_remaining_sec=time_remaining,
            coding_completed=bool(state.get("coding_completed", False)),
            parent_question_state=parent_state_enum,
            llm_next_action=eval_res.get("next_action"),
        )

        diff_mode = (state.get("config") or {}).get("difficulty_mode", "Adaptive")
        if diff_mode == "Adaptive":
            interview.difficulty_level = adjust_difficulty(interview.difficulty_level or "Medium", outcome)
        interview.depth = new_depth
        interview.current_state = next_state.value

        # Update summary & state before choosing next prompt
        state["topic_scores"] = topic_scores
        state["missing_concepts"] = missing_all
        state["incorrect_claims"] = incorrect_all
        state["last_summary"] = eval_res.get("one_line_summary", "")

        # 4. Handle Next Prompt by Target State
        if next_state == InterviewState.FINAL:
            interview.session_state = state
            flag_modified(interview, "session_state")
            await db.commit()
            return await cls.finish_session(db=db, session_id=interview.id, user_id=user_id)

        interviewer_text = ""
        if next_state in (InterviewState.FOLLOWUP, InterviewState.DEEPER_FOLLOWUP):
            llm_reaction = (eval_res.get("interviewer_reaction") or "").strip()
            llm_followup = (eval_res.get("follow_up_question") or "").strip()

            if llm_followup:
                follow_prompt = llm_followup
            else:
                fu_text, fu_meta = await TieredInterviewEvaluator.generate_unscripted_followup(
                    question_prompt=curr_q.get("prompt", ""),
                    missing_concepts=eval_res.get("missing", []),
                    incorrect_claims=eval_res.get("incorrect_claims", []),
                    depth=new_depth,
                    candidate_answer=answer_text,
                    followup_strategy=str(eval_res.get("followup_strategy") or "concept_clarification"),
                )
                await cls._log_llm_call(db, interview, "interview_followup", fu_meta)
                if fu_meta and fu_text.strip():
                    follow_prompt = fu_text
                else:
                    tree_prompt = TieredInterviewEvaluator.match_followup_tree(
                        follow_up_tree=curr_q.get("follow_up_tree") or {},
                        missing_concepts=eval_res.get("missing", []),
                        depth=new_depth,
                    )
                    follow_prompt = tree_prompt or fu_text

            if llm_reaction:
                interviewer_text = f"{llm_reaction} {follow_prompt}"
            elif eval_res.get("incorrect_claims"):
                interviewer_text = f"Let's double-check one detail ({eval_res['incorrect_claims'][0]}). {follow_prompt}"
            else:
                interviewer_text = f"Let's look a bit closer at that. {follow_prompt}"

            # Keep Left Question Card synced with the active follow-up probe
            state["current_question"] = {
                **curr_q,
                "prompt": follow_prompt,
            }

        elif next_state == InterviewState.CODING_Q:
            interview.question_count = (interview.question_count or 0) + 1
            curr_topics = curr_q.get("topics") or []
            coding_prob = InterviewQuestionBank.pick_coding_problem(
                company_id=interview.company_id,
                topics=list(dict.fromkeys([*round_topics, *((state.get("company_intel") or {}).get("top_topics") or []), *curr_topics])),
                difficulty=interview.difficulty_level,
                exclude_ids=list(dict.fromkeys([*(state.get("recently_seen_ids") or []), *(state.get("asked_question_ids") or [])])),
                bkt_mastery=state.get("bkt_mastery") or {},
            )
            state["current_coding_problem"] = coding_prob
            state["parent_question_state"] = InterviewState.CODING_Q.value
            state["current_question"] = {
                "id": coding_prob["id"],
                "round_type": "coding",
                "topics": coding_prob.get("topics", ["Coding", "Algorithms"]),
                "difficulty": coding_prob.get("difficulty", interview.difficulty_level),
                "criteria_tags": ["Correctness", "Time Complexity", "Space Complexity", "Edge Cases"],
                "prompt": f"{coding_prob['title']}\n\n{coding_prob['description']}",
                "key_points": ["Optimal algorithm", "Boundary edge cases", "Complexity"],
                "follow_up_tree": {},
            }
            reaction = (eval_res.get("interviewer_reaction") or "Good discussion so far.").strip()
            interviewer_text = (
                f"{reaction} Now I've opened the code editor on the right for a live coding problem: "
                f"{coding_prob['title']} ({coding_prob['difficulty']}). "
                "Write your solution, test it against the sample cases, and talk through your approach anytime."
            )

        else:
            # New CONCEPT_Q, PROJECT_Q, or BEHAVIORAL_Q -> generated via Groq LLM using role, title, focus & candidate's reply
            interview.question_count = (interview.question_count or 0) + 1
            bkt_map, weak_topics, elo_diff = await cls._load_effective_skill_context(db, user_id)
            comp_topics = list(dict.fromkeys([
                *(round_topics or []),
                *((state.get("company_intel") or {}).get("top_topics") or []),
            ]))
            target_diff = (
                elo_diff
                if (state.get("config") or {}).get("difficulty_mode", "Adaptive") == "Adaptive"
                else (interview.difficulty_level or "Medium")
            )

            seed_q = dict(
                cls._pick_next_question(
                    pool=state.get("question_pool") or [],
                    asked_ids=state.get("asked_question_ids") or [],
                    target_state=next_state,
                    difficulty=target_diff,
                    weak_topics=weak_topics,
                    recently_seen_ids=state.get("recently_seen_ids") or [],
                    bkt_mastery=bkt_map,
                    company_topics=comp_topics,
                )
            )
            asked = list(state.get("asked_question_ids") or [])
            if seed_q["id"] not in asked:
                asked.append(seed_q["id"])
            state["asked_question_ids"] = asked

            bridge_data, bridge_meta = await TieredInterviewEvaluator.generate_interactive_question_transition(
                prev_answer=answer_text,
                prev_reaction=eval_res.get("interviewer_reaction") or eval_res.get("one_line_summary", ""),
                next_seed_question=seed_q,
                next_state_name=next_state.value,
                intro_highlights=state.get("intro_highlights") or [],
                role=interview.role or "Software Development Engineer",
                round_name=interview.round_name or "Technical Interview",
                round_focus=round_focus,
                round_topics=round_topics,
            )
            await cls._log_llm_call(db, interview, "interview_transition", bridge_meta)

            detailed_prompt = (bridge_data.get("detailed_question") or seed_q["prompt"]).strip()
            q_topics = bridge_data.get("topics") or seed_q.get("topics") or round_topics[:3]
            q_criteria = bridge_data.get("criteria_tags") or cls._default_criteria_for_state(next_state.value, interview.round_type)
            q_kps = bridge_data.get("expected_key_points") or seed_q.get("key_points") or []

            # Auto-open Coding Screen whenever CODING_Q or a coding problem is posed in a technical/coding/mixed round
            if interview.round_type in ("coding", "mixed") and not state.get("coding_completed") and (
                next_state == InterviewState.CODING_Q or bridge_data.get("requires_coding")
            ):
                next_state = InterviewState.CODING_Q
                interview.current_state = InterviewState.CODING_Q.value
                coding_prob = InterviewQuestionBank.pick_coding_problem(
                    company_id=interview.company_id,
                    topics=list(dict.fromkeys([*comp_topics, *q_topics])),
                    difficulty=interview.difficulty_level,
                    exclude_ids=list(dict.fromkeys([*(state.get("recently_seen_ids") or []), *(state.get("asked_question_ids") or [])])),
                    bkt_mastery=bkt_map,
                )
                state["current_coding_problem"] = coding_prob
                detailed_prompt = f"{coding_prob['title']}\n\n{coding_prob['description']}"
                q_topics = coding_prob.get("topics", q_topics)
                q_criteria = ["Correctness", "Time Complexity", "Space Complexity", "Edge Cases"]
            else:
                state["current_coding_problem"] = None

            synced_q = {
                "id": seed_q["id"],
                "round_type": seed_q.get("round_type", interview.round_type),
                "topics": q_topics,
                "difficulty": seed_q.get("difficulty", interview.difficulty_level),
                "criteria_tags": q_criteria,
                "prompt": detailed_prompt,
                "key_points": q_kps,
                "follow_up_tree": seed_q.get("follow_up_tree") or {},
            }
            state["current_question"] = synced_q
            state["parent_question_state"] = next_state.value

            reaction = (bridge_data.get("reaction_and_transition") or "Got it, thank you.").strip()
            interviewer_text = f"{reaction}\n\n{detailed_prompt}"

        iv_msg = InterviewMessage(
            interview_id=interview.id,
            turn_index=next_turn_idx,
            sender="interviewer",
            state=next_state.value,
            question_id=(state.get("current_question") or {}).get("id"),
            content=interviewer_text,
            input_mode="text",
            evaluation={"transition_from": curr_state_enum.value, "outcome": outcome.value},
        )
        db.add(iv_msg)

        interview.session_state = state
        flag_modified(interview, "session_state")
        await db.commit()
        await db.refresh(interview)

        return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

    @classmethod
    async def submit_coding_turn(
        cls,
        db: AsyncSession,
        session_id: str,
        user_id: str,
        problem_id: str,
        code: str,
        language: str = "python",
        voice_explanation: str = "",
    ) -> dict[str, Any]:
        interview = await db.get(TechnicalInterview, session_id)
        if not interview or interview.user_id != user_id:
            raise ValueError("Interview session not found")
        if interview.status == "completed":
            return await cls.get_session(db, session_id, user_id)

        state = dict(interview.session_state or {})
        msgs = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == interview.id)
                .order_by(InterviewMessage.turn_index)
            )
        ).scalars().all()
        next_turn_idx = (msgs[-1].turn_index + 1) if msgs else 0

        code_eval, meta = await TieredInterviewEvaluator.evaluate_coding_submission(
            problem_id=problem_id,
            code=code,
            language=language,
        )
        await cls._log_llm_call(db, interview, "interview_code_feedback", meta)

        coding_prob = state.get("current_coding_problem") or {}
        topics = coding_prob.get("topics") or ["Algorithms", "Coding"]
        code_score_pct = round(float(code_eval["partial_score"]) * 100.0, 1)

        topic_scores = dict(state.get("topic_scores") or {})
        for t in topics:
            topic_scores.setdefault(t, []).append(code_score_pct)

        bkt_deltas = await cls._update_bkt_skill(db, user_id, topics, float(code_eval["partial_score"]))
        bkt_mastery = dict(state.get("bkt_mastery") or {})
        for b_topic, b_info in bkt_deltas.items():
            bkt_mastery[b_topic] = b_info["posterior"]
        state["bkt_mastery"] = bkt_mastery

        code_topic_id = cls._map_topic_to_taxonomy(topics[0])[0][0] if topics else "top-algorithms"
        await EloCalibrationService.record_attempt_elo(
            db=db,
            user_id=user_id,
            question_id=str(problem_id),
            observed_score=max(0.0, min(1.0, float(code_eval["partial_score"]))),
            attempt_id=f"iv:{interview.id}:code:{next_turn_idx}",
            topic_id=code_topic_id,
            difficulty=str(coding_prob.get("difficulty") or interview.difficulty_level or "Medium"),
        )
        if float(code_eval["partial_score"]) < 0.6:
            await SkillAnalyticsService.log_error_tags(
                db=db,
                user_id=user_id,
                attempt_id=f"iv:{interview.id}:code:{next_turn_idx}",
                question_id=str(problem_id),
                topic_id=code_topic_id,
                tags=[str(code_eval.get("status") or "wrong_answer")],
            )
        code_score_val = max(0.0, min(1.0, float(code_eval["partial_score"])))
        await record_attempt_event(
            db,
            user_id=user_id,
            item_id=str(problem_id),
            item_type="coding",
            source="interview",
            session_id=interview.id,
            verdict=str(code_eval.get("status") or "evaluated"),
            score=code_score_val,
            partial=code_score_val,
            n_submissions=1,
            error_tags=[str(code_eval.get("status") or "wrong_answer")] if code_score_val < 0.6 else [],
            topic_id=code_topic_id,
            difficulty=str(coding_prob.get("difficulty") or interview.difficulty_level or "Medium"),
            company_id=interview.company_id,
            source_event_key=f"iv:{interview.id}:code:{next_turn_idx}",
        )

        bkt_updates_log = list(state.get("bkt_updates") or [])
        if bkt_deltas:
            bkt_updates_log.append(bkt_deltas)
        state["bkt_updates"] = bkt_updates_log

        cand_summary = (
            f"[Submitted {language} solution for {coding_prob.get('title', problem_id)} — "
            f"{code_eval['status']} ({code_eval['test_cases_passed']}/{code_eval['total_test_cases']} test cases)]"
            + (f"\nApproach notes: {voice_explanation}" if voice_explanation.strip() else "")
        )
        db.add(
            InterviewMessage(
                interview_id=interview.id,
                turn_index=next_turn_idx,
                sender="candidate",
                state=InterviewState.CODING_Q.value,
                question_id=problem_id,
                content=cand_summary,
                input_mode="code",
                evaluation={
                    "tier_used": "judge0_plus_llm_style",
                    "score": code_score_pct,
                    "status": code_eval["status"],
                    "test_cases_passed": code_eval["test_cases_passed"],
                    "total_test_cases": code_eval["total_test_cases"],
                    "time_complexity": code_eval["time_complexity"],
                    "space_complexity": code_eval["space_complexity"],
                    "feedback": code_eval["feedback"],
                },
            )
        )
        next_turn_idx += 1

        state["topic_scores"] = topic_scores
        turn_evidence = list(state.get("turn_evidence") or [])
        turn_evidence.append({
            "state": InterviewState.CODING_Q.value,
            "topics": topics,
            "score_pct": code_score_pct,
            "candidate_reply": (
                f"Submitted {language} code: {code_eval['status']} "
                f"({code_eval['test_cases_passed']}/{code_eval['total_test_cases']} tests). "
                + (f"Notes: {voice_explanation[:200]}" if voice_explanation.strip() else "")
            ),
            "assessment": code_eval.get("feedback", ""),
            "missing": [code_eval["improvement"]] if code_eval.get("improvement") else [],
            "incorrect_claims": [],
        })
        state["turn_evidence"] = turn_evidence
        state["coding_completed"] = True
        state["current_coding_problem"] = None
        state["last_summary"] = (
            f"Coding {coding_prob.get('title', problem_id)}: {code_eval['status']}, "
            f"{code_eval['time_complexity']} time, {code_eval['space_complexity']} space."
        )

        # Advance state machine after CODE_EVAL
        outcome = code_eval["outcome"]
        if not isinstance(outcome, InterviewOutcome):
            outcome = InterviewOutcome(str(outcome))

        now = datetime.now(timezone.utc)
        deadline = interview.deadline.replace(tzinfo=timezone.utc) if interview.deadline.tzinfo is None else interview.deadline
        time_remaining = max(0, int((deadline - now).total_seconds()))

        next_state, new_depth = compute_next_state(
            current_state=InterviewState.CODING_Q,
            outcome=InterviewOutcome.STRONG,  # advance to project/final after coding eval
            round_type=interview.round_type,
            depth=0,
            question_count=interview.question_count or 2,
            max_questions=interview.max_questions or 5,
            time_remaining_sec=time_remaining,
            coding_completed=True,
            parent_question_state=InterviewState.CODING_Q,
        )
        diff_mode = (state.get("config") or {}).get("difficulty_mode", "Adaptive")
        if diff_mode == "Adaptive":
            interview.difficulty_level = adjust_difficulty(interview.difficulty_level or "Medium", outcome)
        interview.depth = new_depth
        interview.current_state = next_state.value

        if next_state == InterviewState.FINAL:
            db.add(
                InterviewMessage(
                    interview_id=interview.id,
                    turn_index=next_turn_idx,
                    sender="interviewer",
                    state=InterviewState.CODE_EVAL.value,
                    question_id=problem_id,
                    content="Good, thank you for submitting your implementation. That concludes our questions—I'll now compile your evaluation report.",
                    input_mode="text",
                    evaluation=code_eval,
                )
            )
            interview.session_state = state
            flag_modified(interview, "session_state")
            await db.commit()
            return await cls.finish_session(db=db, session_id=interview.id, user_id=user_id)

        # Pick next question (typically PROJECT_Q or BEHAVIORAL_Q) aligned with Company + Effective BKT
        interview.question_count = (interview.question_count or 0) + 1
        bkt_map, weak_topics, elo_diff = await cls._load_effective_skill_context(db, user_id)
        round_info = state.get("round_info") or {}
        comp_topics = list(dict.fromkeys([
            *(round_info.get("topics") or []),
            *((state.get("company_intel") or {}).get("top_topics") or []),
        ]))
        target_diff = (
            elo_diff
            if (state.get("config") or {}).get("difficulty_mode", "Adaptive") == "Adaptive"
            else (interview.difficulty_level or "Medium")
        )
        seed_q = dict(
            cls._pick_next_question(
                pool=state.get("question_pool") or [],
                asked_ids=state.get("asked_question_ids") or [],
                target_state=next_state,
                difficulty=target_diff,
                weak_topics=weak_topics,
                recently_seen_ids=state.get("recently_seen_ids") or [],
                bkt_mastery=bkt_map,
                company_topics=comp_topics,
            )
        )
        asked = list(state.get("asked_question_ids") or [])
        if seed_q["id"] not in asked:
            asked.append(seed_q["id"])
        state["asked_question_ids"] = asked

        bridge_data, bridge_meta = await TieredInterviewEvaluator.generate_interactive_question_transition(
            prev_answer="Candidate submitted code implementation.",
            prev_reaction="Thank you, I've recorded your code implementation. Good work putting that together—let's move on to the next question.",
            next_seed_question=seed_q,
            next_state_name=next_state.value,
            intro_highlights=state.get("intro_highlights") or [],
            role=interview.role or "Software Development Engineer",
            round_name=interview.round_name or "Technical Interview",
            round_focus=round_info.get("what_is_asked") or "",
            round_topics=round_info.get("topics") or [],
        )
        await cls._log_llm_call(db, interview, "interview_transition", bridge_meta)

        detailed_prompt = (bridge_data.get("detailed_question") or seed_q["prompt"]).strip()
        synced_q = {
            "id": seed_q["id"],
            "round_type": seed_q.get("round_type", interview.round_type),
            "topics": bridge_data.get("topics") or seed_q.get("topics") or ["Architecture"],
            "difficulty": seed_q.get("difficulty", interview.difficulty_level),
            "criteria_tags": bridge_data.get("criteria_tags") or cls._default_criteria_for_state(next_state.value, interview.round_type),
            "prompt": detailed_prompt,
            "key_points": bridge_data.get("expected_key_points") or seed_q.get("key_points") or [],
            "follow_up_tree": seed_q.get("follow_up_tree") or {},
        }
        state["current_question"] = synced_q
        state["parent_question_state"] = next_state.value

        # Keep live interviewer transition natural without reciting test-case pass counts
        reaction = (bridge_data.get("reaction_and_transition") or "Good, I've saved your code implementation.").strip()
        review_and_next = f"{reaction}\n\n{detailed_prompt}"
        db.add(
            InterviewMessage(
                interview_id=interview.id,
                turn_index=next_turn_idx,
                sender="interviewer",
                state=next_state.value,
                question_id=synced_q["id"],
                content=review_and_next,
                input_mode="text",
                evaluation={},
            )
        )
        interview.session_state = state
        flag_modified(interview, "session_state")
        await db.commit()

        return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

    @classmethod
    async def get_hint(
        cls,
        db: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> dict[str, Any]:
        """Provides a realistic interviewer nudge without spoiling the full solution."""
        interview = await db.get(TechnicalInterview, session_id)
        if not interview or interview.user_id != user_id:
            raise ValueError("Interview session not found")
        if interview.status == "completed":
            return await cls.get_session(db, session_id, user_id)

        state = dict(interview.session_state or {})
        curr_q = state.get("current_question") or {}
        coding_prob = state.get("current_coding_problem")

        if interview.current_state == InterviewState.INTRO.value:
            hint_text = (
                "Hint: Structure your introduction in 3 quick parts — "
                "1) your degree/role background, 2) your core tech stack, and 3) one project with the challenge you solved."
            )
        elif interview.current_state == InterviewState.CODING_Q.value and coding_prob:
            topics = ", ".join((coding_prob.get("topics") or ["Arrays"])[:2])
            hint_text = (
                f"Hint: Think about how {topics} can avoid nested loops. "
                "Focus on reading stdin line by line cleanly and handling empty or edge inputs first."
            )
        else:
            missing = state.get("missing_concepts") or curr_q.get("key_points") or []
            if missing:
                first_point = str(missing[0])
                hint_text = f"Hint: Consider addressing how this handles: {first_point}."
            else:
                criteria = curr_q.get("criteria_tags") or cls._default_criteria_for_state(
                    interview.current_state, interview.round_type
                )
                hint_text = f"Hint: Structure your explanation around {', '.join(criteria[:3])}."

        msgs = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == interview.id)
                .order_by(InterviewMessage.turn_index)
            )
        ).scalars().all()
        next_turn_idx = (msgs[-1].turn_index + 1) if msgs else 0

        db.add(
            InterviewMessage(
                interview_id=interview.id,
                turn_index=next_turn_idx,
                sender="interviewer",
                state=interview.current_state,
                question_id=curr_q.get("id"),
                content=hint_text,
                input_mode="text",
                evaluation={"is_hint": True},
            )
        )
        await db.commit()
        return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

    @classmethod
    async def finish_session(
        cls,
        db: AsyncSession,
        session_id: str,
        user_id: str,
    ) -> dict[str, Any]:
        interview = await db.get(TechnicalInterview, session_id)
        if not interview or interview.user_id != user_id:
            raise ValueError("Interview session not found")

        if interview.status == "completed" and interview.final_report:
            return await cls.get_session(db, session_id, user_id)

        state = dict(interview.session_state or {})
        raw_topic_scores: dict[str, list[float]] = state.get("topic_scores") or {}
        avg_topic_scores = {
            t: round(sum(vals) / len(vals), 1)
            for t, vals in raw_topic_scores.items()
            if vals
        }
        turn_evidence: list[dict[str, Any]] = state.get("turn_evidence") or []
        if turn_evidence:
            technical_score = round(
                sum(float(e.get("score_pct", 0.0)) for e in turn_evidence) / len(turn_evidence),
                1,
            )
        else:
            all_scores = [v for vals in raw_topic_scores.values() for v in vals]
            technical_score = round(sum(all_scores) / len(all_scores), 1) if all_scores else 0.0

        missing_concepts = list(state.get("missing_concepts") or [])
        delivery = dict(interview.delivery_metrics or {})
        dim_avgs = cls._score_dimensions_averages(turn_evidence)

        report_body, meta = await TieredInterviewEvaluator.generate_final_report(
            company_name=interview.company_name or "Company",
            round_name=interview.round_name or "Technical Interview",
            technical_score=technical_score,
            topic_scores=avg_topic_scores,
            missing_concepts=missing_concepts,
            delivery_metrics=delivery,
            turn_evidence=turn_evidence,
            dimension_averages=dim_avgs,
            difficulty_handled=interview.difficulty_level or "Medium",
        )
        await cls._log_llm_call(db, interview, "interview_final_report", meta)

        total_turns = (interview.tier1_only_turns or 0) + (interview.tier2_llm_turns or 0)
        llm_saved_pct = (
            round((interview.tier1_only_turns / total_turns) * 100.0, 1)
            if total_turns > 0
            else 100.0
        )

        now = datetime.now(timezone.utc)
        start_ts = interview.start_ts.replace(tzinfo=timezone.utc) if interview.start_ts.tzinfo is None else interview.start_ts
        time_spent_sec = max(1, int((now - start_ts).total_seconds()))

        interview.technical_score = technical_score
        interview.overall_score = technical_score
        interview.current_state = InterviewState.FINAL.value
        interview.status = "completed"
        interview.completed_at = now
        interview.final_report = {
            **report_body,
            "technical_score": technical_score,
            "topic_scores": avg_topic_scores,
            "bkt_mastery": state.get("bkt_mastery") or {},
            "dimension_averages": dim_avgs,
            "question_evaluations": turn_evidence,
            "difficulty_handled": interview.difficulty_level or "Medium",
            "missing_concepts": missing_concepts[:10],
            "incorrect_claims": list(state.get("incorrect_claims") or [])[:6],
            "delivery_metrics": delivery,
            "token_efficiency": {
                "total_turns": total_turns,
                "tier1_only_turns": interview.tier1_only_turns or 0,
                "tier2_llm_turns": interview.tier2_llm_turns or 0,
                "llm_calls_count": interview.llm_calls_count or 0,
                "tokens_used": interview.tokens_used or 0,
                "llm_calls_saved_percent": llm_saved_pct,
            },
            "time_spent_seconds": time_spent_sec,
        }

        msgs = (
            await db.execute(
                select(InterviewMessage)
                .where(InterviewMessage.interview_id == interview.id)
                .order_by(InterviewMessage.turn_index)
            )
        ).scalars().all()
        next_turn_idx = (msgs[-1].turn_index + 1) if msgs else 0
        db.add(
            InterviewMessage(
                interview_id=interview.id,
                turn_index=next_turn_idx,
                sender="interviewer",
                state=InterviewState.FINAL.value,
                content=f"That wraps up our {interview.company_name} {interview.round_name}. {report_body.get('summary', '')}",
                input_mode="text",
                evaluation={},
            )
        )

        # Record in PerformanceHistory
        db.add(
            PerformanceHistory(
                user_id=user_id,
                event_type="interview_mock",
                reference_id=interview.id,
                company_id=interview.company_id,
                topic_id=",".join(list(avg_topic_scores.keys())[:3]) or interview.round_type,
                score=technical_score,
                accuracy=technical_score,
                time_spent_seconds=time_spent_sec,
                details={
                    "round_number": interview.round_number,
                    "round_name": interview.round_name,
                    "llm_calls": interview.llm_calls_count or 0,
                    "tokens_used": interview.tokens_used or 0,
                },
            )
        )

        # Refresh CandidateProfile mastery & attempt stats from interview performance
        prof = (
            await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
        ).scalars().first()
        if not prof:
            prof = CandidateProfile(user_id=user_id)
            db.add(prof)
            await db.flush()

        skills = (
            await db.execute(select(SkillProfile).where(SkillProfile.user_id == user_id))
        ).scalars().all()
        if skills:
            prof.overall_mastery = round(
                sum(float(s.mastery_probability or 0.3) for s in skills) / len(skills),
                3,
            )
        if turn_evidence:
            prev_attempted = int(prof.questions_attempted or 0)
            prev_solved = int(prof.questions_solved or 0)
            new_attempted = len(turn_evidence)
            new_solved = sum(1 for e in turn_evidence if float(e.get("score_pct", 0.0)) >= 65.0)
            prof.questions_attempted = prev_attempted + new_attempted
            prof.questions_solved = prev_solved + new_solved
            if prof.questions_attempted > 0:
                prof.accuracy = round((prof.questions_solved / prof.questions_attempted) * 100.0, 1)

        from app.config.settings import get_settings
        if get_settings().resolved_recommender_policy != "baseline":
            from app.services.hybrid.recommender import refresh_user_proficiencies
            await refresh_user_proficiencies(db, user_id, company_id=interview.company_id)

        await db.commit()
        return await cls.get_session(db=db, session_id=interview.id, user_id=user_id)

