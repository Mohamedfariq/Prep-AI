"""
Topic-Wise Weakness-Driven Recommendations (3 Questions per Topic across DSA, CS Fundamentals, & Languages).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company
from app.models.hybrid import AttemptEvent
from app.models.question import Question
from app.models.skill_intelligence import CandidateAttempt, ErrorTag
from app.services.collection.company_mapper import CompanyMapper
from app.services.hybrid.evidence import canonical_topic_id
from app.services.oa_engine.coding_bank import CodingBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank
from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING, recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService
from app.services.taxonomy_service import load_taxonomy


def _is_noisy_fragment(title: str) -> bool:
    low = (title or "").strip().lower()
    if not low:
        return True
    noisy_prefixes = (
        "approach taken:",
        "key points discussed:",
        "constraints:",
        "interviewer hint:",
        "follow-up:",
    )
    if any(p in low for p in noisy_prefixes):
        return True
    return len(low) < 4


def _difficulty_fit_score(q_diff: str, topic_mastery: float, target_elo_diff: str) -> float:
    d = (q_diff or "Medium").strip().capitalize()
    if d not in ("Easy", "Medium", "Hard"):
        d = "Medium"
    if topic_mastery < 0.40:
        preferred = "Easy"
    elif topic_mastery >= 0.75:
        preferred = "Hard"
    else:
        preferred = target_elo_diff if target_elo_diff in ("Easy", "Medium", "Hard") else "Medium"

    if d == preferred:
        return 1.0
    if (preferred in ("Easy", "Hard") and d == "Medium") or (preferred == "Medium"):
        return 0.65
    return 0.25


async def build_topic_wise_suggestions(
    db: AsyncSession,
    user_id: str,
    *,
    company_id: str | None = None,
    per_topic: int = 3,
    skill_data: dict[str, Any] | None = None,
    solved_ids: set[str] | None = None,
    company_topic_weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """
    Produces non-mock, topic-grouped suggestions (default 3 questions per topic)
    covering DSA, CS Fundamentals, and Languages ordered by the candidate's
    skill profile weakness, forgetting decay, repeated mistakes, and company weights.
    """
    if skill_data is None:
        skill_data = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)

    skills_list = skill_data.get("skills") or []
    elo_rating = float(skill_data.get("overall_elo_rating", DEFAULT_CANDIDATE_RATING))
    target_elo_diff = recommend_target_difficulty(elo_rating)

    is_multi_company = not company_id or str(company_id).strip().lower() in ("all", "__all__", "*")
    target_company_name = None
    target_company_slug = None
    if not is_multi_company:
        target_company_name, target_company_slug = CompanyMapper.map_company_name(str(company_id))
        if company_topic_weights is None and (target_company_slug or target_company_name):
            comp_row = (
                await db.execute(
                    select(Company).where(
                        (Company.company_id == (target_company_slug or ""))
                        | (Company.name.ilike(target_company_name or ""))
                    )
                )
            ).scalars().first()
            if comp_row and isinstance(comp_row.topic_profile, dict):
                company_topic_weights = {
                    canonical_topic_id(k): float(v)
                    for k, v in comp_row.topic_profile.items()
                    if isinstance(v, (int, float))
                }
    company_topic_weights = company_topic_weights or {}
    norm_cw = {canonical_topic_id(k): float(v) for k, v in company_topic_weights.items()}

    if solved_ids is None:
        ca_solved = set(
            (
                await db.execute(
                    select(CandidateAttempt.question_id).where(
                        CandidateAttempt.user_id == user_id,
                        CandidateAttempt.correct.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        ev_solved = set(
            (
                await db.execute(
                    select(AttemptEvent.item_id).where(
                        AttemptEvent.user_id == user_id,
                        AttemptEvent.score >= 0.7,
                    )
                )
            )
            .scalars()
            .all()
        )
        solved_ids = ca_solved | ev_solved

    # Count recent mistakes per canonical topic from ErrorTag
    err_rows = (
        await db.execute(select(ErrorTag.topic_id).where(ErrorTag.user_id == user_id))
    ).scalars().all()
    mistake_counts: dict[str, int] = defaultdict(int)
    for tid in err_rows:
        if tid:
            mistake_counts[canonical_topic_id(tid)] += 1

    # Map candidate skills by canonical taxonomy topic_id
    skills_by_tid: dict[str, dict[str, Any]] = {}
    for sk in skills_list:
        skills_by_tid[canonical_topic_id(sk.get("topic_id") or sk.get("topic"))] = sk

    taxonomy = load_taxonomy()
    if not taxonomy:
        taxonomy = [
            {
                "id": canonical_topic_id(sk.get("topic_id") or sk.get("topic")),
                "name": sk.get("topic"),
                "category": sk.get("category", "DSA"),
            }
            for sk in skills_list
        ]

    # Build candidate pools indexed by canonical topic_id
    by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # 1) Curated 5-language executable CodingBank items
    for cb in CodingBank.get_all():
        if cb.id in solved_ids:
            continue
        prim_t = cb.topics[0] if cb.topics else "Arrays"
        comps = [str(c) for c in (cb.companies or [])]
        entry = {
            "question_id": cb.id,
            "question_key": cb.id,
            "title": cb.title,
            "topic": prim_t,
            "difficulty": cb.difficulty,
            "company": ", ".join(c.title() for c in comps[:2]) if comps else "Multi-Company",
            "companies": comps,
            "question_type": "coding",
            "has_executable_tests": True,
            "leetcode_url": None,
            "frequency_percent": 90.0,
            "confidence": 1.0,
            "estimated_minutes": 20 if cb.difficulty == "Easy" else (40 if cb.difficulty == "Hard" else 30),
        }
        for raw_t in cb.topics or [prim_t]:
            by_topic[canonical_topic_id(raw_t)].append(entry)

    # 2) Curated CS Fundamentals & Languages MCQs (OS, Concurrency, DBMS, Networks, OOP, Python, Java, C++, JS, SQL)
    for mcq in CSMCQBank.get_all_questions():
        if mcq.id in solved_ids:
            continue
        tid = canonical_topic_id(mcq.topic_id or mcq.topic)
        entry = {
            "question_id": mcq.id,
            "question_key": mcq.id,
            "title": mcq.question,
            "topic": mcq.topic,
            "difficulty": mcq.difficulty,
            "company": f"{mcq.category} Concept Check",
            "companies": [],
            "question_type": "mcq",
            "has_executable_tests": False,
            "leetcode_url": None,
            "frequency_percent": 85.0,
            "confidence": 1.0,
            "estimated_minutes": 5,
        }
        by_topic[tid].append(entry)

    # 3) PostgreSQL Question Catalog (DSA + Database/SQL + System Design + OOP + C++/Java)
    db_rows = (
        await db.execute(
            select(
                Question.question_id,
                Question.question_key,
                Question.title,
                Question.topics,
                Question.difficulty,
                Question.companies,
                Question.frequency_percent,
                Question.confidence,
                Question.leetcode_url,
            )
        )
    ).all()

    for qid, qkey, title, q_topics, q_diff, q_comps, freq_p, conf_v, lc_url in db_rows:
        if qid in solved_ids or qkey in solved_ids or _is_noisy_fragment(title):
            continue
        t_list = [str(t).strip() for t in (q_topics or []) if str(t).strip()]
        if not t_list:
            continue
        comps = [str(c) for c in (q_comps or [])]
        prim_t = t_list[0]
        diff_str = str(q_diff or "Medium").strip().capitalize()
        if diff_str not in ("Easy", "Medium", "Hard"):
            diff_str = "Medium"
        entry = {
            "question_id": str(qid),
            "question_key": str(qkey or qid),
            "title": str(title),
            "topic": prim_t,
            "difficulty": diff_str,
            "company": ", ".join(c.title() for c in comps[:2]) if comps else "Multi-Company",
            "companies": comps,
            "question_type": "coding",
            "has_executable_tests": bool(CodingBank.get_by_id(str(qid))),
            "leetcode_url": lc_url,
            "frequency_percent": float(freq_p or 50.0),
            "confidence": float(conf_v or 0.8),
            "estimated_minutes": 15 if diff_str == "Easy" else (45 if diff_str == "Hard" else 30),
        }
        seen_canon: set[str] = set()
        for raw_t in t_list[:3]:
            ct = canonical_topic_id(raw_t)
            if ct not in seen_canon:
                seen_canon.add(ct)
                by_topic[ct].append(entry)

    # Order taxonomy topics strictly by user weakness, mistakes, decay, and company weight
    topic_specs: list[tuple[float, dict[str, Any]]] = []
    for tax_item in taxonomy:
        tid = canonical_topic_id(tax_item["id"])
        sk = skills_by_tid.get(tid) or {}
        eff_m = float(sk.get("prerequisite_adjusted_mastery", sk.get("mastery_probability", 0.35)))
        raw_m = float(sk.get("raw_mastery_probability", sk.get("mastery_probability", 0.35)))
        attempts = int(sk.get("attempts") or 0)
        mistakes = int(mistake_counts.get(tid, 0))
        cw = float(norm_cw.get(tid, 0.0))

        gap = 1.0 - eff_m
        mistake_bonus = min(0.25, mistakes * 0.08)
        priority = gap + mistake_bonus + 0.25 * cw
        # Slightly prioritize topics the user has already surfaced weaknesses on during assessment
        if attempts > 0 and eff_m < 0.65:
            priority += 0.12

        topic_specs.append(
            (
                priority,
                {
                    "topic_id": tid,
                    "topic_name": str(tax_item.get("name") or sk.get("topic") or tid),
                    "category": str(tax_item.get("category") or sk.get("category") or "DSA"),
                    "proficiency": round(eff_m, 4),
                    "raw_mastery": round(raw_m, 4),
                    "attempts": attempts,
                    "mistake_count": mistakes,
                    "company_weight": round(cw, 4),
                    "priority_score": round(priority, 4),
                },
            )
        )

    topic_specs.sort(key=lambda x: (-x[0], x[1]["proficiency"], x[1]["topic_name"]))

    groups: list[dict[str, Any]] = []
    used_global_qids: set[str] = set()

    for _, tmeta in topic_specs:
        tid = tmeta["topic_id"]
        pool = by_topic.get(tid, [])
        if not pool:
            continue

        eff_m = tmeta["proficiency"]
        ranked: list[tuple[float, dict[str, Any]]] = []
        seen_local_keys: set[str] = set()

        for cand in pool:
            qkey = cand["question_key"]
            title_low = cand["title"].strip().lower()
            if qkey in seen_local_keys or title_low in seen_local_keys:
                continue
            seen_local_keys.add(qkey)
            seen_local_keys.add(title_low)

            diff_fit = _difficulty_fit_score(cand["difficulty"], eff_m, target_elo_diff)
            comp_match = 1.0
            if not is_multi_company and (target_company_slug or target_company_name):
                c_low = {c.lower() for c in cand["companies"]}
                matched = (
                    (target_company_slug or "").lower() in c_low
                    or (target_company_name or "").lower() in c_low
                )
                comp_match = 1.25 if matched else (0.75 if cand["question_type"] == "mcq" else 0.55)
            exec_bonus = 0.25 if (cand["has_executable_tests"] or cand["question_type"] == "mcq") else 0.0
            freq_norm = min(1.0, float(cand["frequency_percent"]) / 100.0)
            dup_penalty = -0.35 if cand["question_id"] in used_global_qids else 0.0

            q_score = (0.45 * diff_fit + 0.30 * freq_norm + exec_bonus + dup_penalty) * comp_match
            ranked.append((q_score, cand))

        ranked.sort(key=lambda x: (-x[0], x[1]["question_id"]))
        picked = [item for _, item in ranked[:per_topic]]
        if not picked:
            continue

        for p in picked:
            used_global_qids.add(p["question_id"])

        weakness_label = (
            "Needs Focus"
            if eff_m < 0.50
            else ("Developing" if eff_m < 0.75 else "Strong — Stretch")
        )
        pct_str = f"{round(eff_m * 100)}%"

        formatted_questions: list[dict[str, Any]] = []
        for q_sc, q_item in ranked[:per_topic]:
            reasons = [
                f"{tmeta['topic_name']} proficiency is {pct_str} ({weakness_label})",
                (
                    f"{q_item['difficulty']} difficulty matches your skill profile"
                    if tmeta["attempts"] == 0 or eff_m < 0.75
                    else f"{q_item['difficulty']} stretch challenge for strong mastery"
                ),
            ]
            if tmeta["mistake_count"] > 0:
                reasons.append(f"{tmeta['mistake_count']} logged mistake tag(s) in {tmeta['topic_name']}")
            elif q_item["question_type"] == "mcq":
                reasons.append(f"Targeted {tmeta['category']} concept & reasoning drill")

            formatted_questions.append({
                "question_id": q_item["question_id"],
                "question_key": q_item["question_key"],
                "title": q_item["title"],
                "topic": tmeta["topic_name"],
                "topic_id": tid,
                "category": tmeta["category"],
                "difficulty": q_item["difficulty"],
                "company": q_item["company"],
                "question_type": q_item["question_type"],
                "has_executable_tests": q_item["has_executable_tests"],
                "leetcode_url": q_item["leetcode_url"],
                "estimated_minutes": q_item["estimated_minutes"],
                "score": round(max(0.0, min(1.0, q_sc)), 4),
                "reasons": reasons,
                "reason": reasons[0],
            })

        groups.append({
            **tmeta,
            "status_label": weakness_label,
            "questions": formatted_questions,
        })

    return groups
