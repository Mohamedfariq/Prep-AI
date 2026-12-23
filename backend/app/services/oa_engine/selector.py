"""
Module 4: OA Blueprint & Question Selection Engine.
Adhering to Implementation_Plan.md Module 4:
- Dynamic blueprint from company hiring stages
- Question selection scoring formula:
  score(q) = alpha * weakness + beta * freq * Conf + gamma * difficultyMatch - delta * recentlySeen
- Maximal Marginal Relevance (MMR) for topic diversity
"""

import logging
from typing import Any
from sqlalchemy import cast, select, String
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate import SkillProfile
from app.models.company import Company
from app.models.oa import OAAttempt
from app.models.question import Question
from app.services.hybrid.evidence import canonical_topic_id
from app.services.oa_engine.aptitude_bank import AptitudeBank, AptitudeQuestion
from app.services.oa_engine.coding_bank import CodingBank, CodingProblem
from app.services.oa_engine.cs_mcq_bank import CSMCQBank, CSQuestion
from app.services.skill_model.elo import recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService

logger = logging.getLogger("uvicorn")


# Weights for the candidate selection formula (Module 4)
ALPHA_WEAKNESS = 0.35
BETA_FREQ_CONF = 0.30
GAMMA_DIFF_MATCH = 0.20
DELTA_RECENT = 0.15


class OASelector:
    """
    Selects balanced questions and compiles an OA assessment bundle.
    """

    @classmethod
    async def get_company_blueprint(
        cls,
        db: AsyncSession,
        company_slug: str | None,
    ) -> dict[str, Any]:
        """
        Determines the OA blueprint for the target company.
        Defaults to standard 60-minute realistic hiring profile (2 Coding, 5 Aptitude, 5 CS MCQ).
        """
        default_blueprint = {
            "coding_count": 2,
            "aptitude_count": 5,
            "cs_mcq_count": 5,
            "duration_minutes": 60,
            "total_marks": 100,
        }

        if not company_slug:
            return default_blueprint

        comp = await db.get(Company, company_slug)
        if not comp:
            return default_blueprint

        # Check hiring stages: e.g. Amazon has longer OA with Aptitude & Work Style
        stages = comp.hiring_stages or []
        stage_names = " ".join([str(s) for s in stages]).lower()

        if "amazon" in company_slug:
            return {
                "coding_count": 2,
                "aptitude_count": 6,
                "cs_mcq_count": 6,
                "duration_minutes": 70,
                "total_marks": 100,
            }
        elif "google" in company_slug or "uber" in company_slug:
            return {
                "coding_count": 2,
                "aptitude_count": 4,
                "cs_mcq_count": 6,
                "duration_minutes": 60,
                "total_marks": 100,
            }
        elif "hacker" in stage_names or "codility" in stage_names:
            return {
                "coding_count": 2,
                "aptitude_count": 5,
                "cs_mcq_count": 5,
                "duration_minutes": 60,
                "total_marks": 100,
            }

        return default_blueprint

    @classmethod
    async def select_assessment_questions(
        cls,
        db: AsyncSession,
        user_id: str | None,
        company_slug: str | None,
        blueprint: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Selects coding, aptitude, and CS MCQ questions using scoring formula and MMR.
        """
        # 1. Fetch user topic weakness from enhanced skill model (decayed + prereq-capped mastery + Elo target difficulty)
        user_mastery_map: dict[str, float] = {}
        target_difficulty = "Medium"
        if user_id:
            try:
                enhanced = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
                for sk in enhanced.get("skills", []):
                    t_name = str(sk.get("topic") or sk.get("topic_name") or "").lower()
                    t_slug = str(sk.get("topic_id") or "")
                    val = float(
                        sk.get("prerequisite_adjusted_mastery", sk.get("mastery_probability", 0.35))
                    )
                    if t_name:
                        user_mastery_map[t_name] = val
                        user_mastery_map[canonical_topic_id(t_name)] = val
                    if t_slug:
                        user_mastery_map[canonical_topic_id(t_slug)] = val
                overall_rating = float(enhanced.get("profile", {}).get("elo_rating") or 1200.0)
                target_difficulty = recommend_target_difficulty(overall_rating)
            except Exception as exc:
                logger.warning("Fallback to raw SkillProfile in OASelector for %s: %s", user_id, exc)
                skills_res = await db.execute(
                    select(SkillProfile).where(SkillProfile.user_id == user_id)
                )
                for sp in skills_res.scalars().all():
                    user_mastery_map[sp.topic_name.lower()] = sp.mastery_probability
                    user_mastery_map[canonical_topic_id(sp.topic_name)] = sp.mastery_probability

        # 2. Fetch recently seen question IDs in user's previous OA attempts
        recently_seen_ids: set[str] = set()
        if user_id:
            recent_attempts_res = await db.execute(
                select(OAAttempt)
                .where(OAAttempt.user_id == user_id)
                .order_by(OAAttempt.created_at.desc())
                .limit(5)
            )
            for att in recent_attempts_res.scalars().all():
                if att.question_ids:
                    recently_seen_ids.update(att.question_ids)

        # 3. Select Coding Problems
        coding_problems = cls._select_coding_problems(
            company_slug=company_slug,
            count=blueprint.get("coding_count", 2),
            user_mastery_map=user_mastery_map,
            recently_seen_ids=recently_seen_ids,
            target_difficulty=target_difficulty,
        )

        # 4. Select Aptitude Questions (templated & guaranteed correct)
        aptitude_questions = AptitudeBank.sample_aptitude_set(
            count=blueprint.get("aptitude_count", 5)
        )

        # 5. Select CS MCQ Questions (curated)
        cs_mcqs = CSMCQBank.sample_questions(
            count=blueprint.get("cs_mcq_count", 5)
        )

        # Assemble list of all question IDs
        all_q_ids = (
            [p.id for p in coding_problems]
            + [a.id for a in aptitude_questions]
            + [c.id for c in cs_mcqs]
        )

        return {
            "blueprint": blueprint,
            "coding_problems": coding_problems,
            "aptitude_questions": aptitude_questions,
            "cs_mcqs": cs_mcqs,
            "all_question_ids": all_q_ids,
        }

    @classmethod
    def _select_coding_problems(
        cls,
        company_slug: str | None,
        count: int,
        user_mastery_map: dict[str, float],
        recently_seen_ids: set[str],
        target_difficulty: str = "Medium",
    ) -> list[CodingProblem]:
        all_problems = CodingBank.get_all()
        scored_problems: list[tuple[float, CodingProblem]] = []

        for p in all_problems:
            # 1. Weakness score: 1 - average mastery across problem topics
            topic_masteries = [
                user_mastery_map.get(canonical_topic_id(t), user_mastery_map.get(t.lower(), 0.35))
                for t in p.topics
            ]
            avg_mastery = sum(topic_masteries) / len(topic_masteries) if topic_masteries else 0.35
            weakness = 1.0 - avg_mastery

            # 2. Company frequency & confidence match
            is_company_match = 1.0 if (company_slug and company_slug in p.companies) else 0.4
            freq_conf = is_company_match * 0.95

            # 3. Difficulty match using candidate Elo-calibrated target difficulty
            diff_score = 0.85 if p.difficulty == target_difficulty else (0.65 if p.difficulty == "Medium" else 0.45)

            # 4. Recently seen penalty
            recent_penalty = 1.0 if p.id in recently_seen_ids else 0.0

            # Unified score formula
            score = (
                ALPHA_WEAKNESS * weakness
                + BETA_FREQ_CONF * freq_conf
                + GAMMA_DIFF_MATCH * diff_score
                - DELTA_RECENT * recent_penalty
            )
            scored_problems.append((score, p))

        # Sort by score descending
        scored_problems.sort(key=lambda x: x[0], reverse=True)

        # Maximal Marginal Relevance (MMR) for topic diversity
        selected: list[CodingProblem] = []
        selected_topics: set[str] = set()

        for score, problem in scored_problems:
            if len(selected) >= count:
                break
            # Topic overlap check
            overlap = any(t in selected_topics for t in problem.topics)
            if not overlap or len(selected) + (len(scored_problems) - scored_problems.index((score, problem))) <= count:
                selected.append(problem)
                selected_topics.update(problem.topics)

        # If diversity constraint left us under count, fill up
        if len(selected) < count:
            for _, problem in scored_problems:
                if problem not in selected:
                    selected.append(problem)
                    if len(selected) >= count:
                        break

        return selected
