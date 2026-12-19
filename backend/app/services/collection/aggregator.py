"""
Module 20: Aggregation & Bayesian Shrinkage Service.
Fuses static prior and crowd/collected experiences adhering to AGENTS.md Section 5.5.
Formulas:
- Report weight: w_i = s_src * tau_user * 2^(-age/h) * q_i, with h = 180 days.
- Topic Bayesian Shrinkage: freq(t) = (n_t + alpha * p0(t)) / (N + alpha), with alpha = 10.
- Question Confidence: Conf(q) = (1 - exp(-lambda * sum(w_i))) * A(q).
"""

from datetime import datetime, timezone
import math
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.collection import InterviewExperience
from app.models.company import Company
from app.models.question import Question


class CompanyIntelligenceAggregator:
    """Computes Bayesian shrinkage, recency trends, and topic profiles per company."""

    HALF_LIFE_DAYS = 180.0
    SHRINKAGE_ALPHA = 10.0
    LAMBDA_CONFIDENCE = 0.50

    @classmethod
    def calculate_report_weight(
        cls,
        created_at: datetime | None,
        source_reliability: float = 0.90,
        user_trust: float = 1.0,
        quality_score: float = 1.0,
    ) -> float:
        """w_i = s_src * tau_user * 2^(-age/h) * q_i"""
        if not created_at:
            age_days = 0.0
        else:
            now = datetime.now(timezone.utc)
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - created_at).total_seconds() / 86400.0)

        recency_decay = math.pow(2.0, -age_days / cls.HALF_LIFE_DAYS)
        return source_reliability * user_trust * recency_decay * quality_score

    @classmethod
    def _compute_profiles(
        cls,
        comp: Company,
        experiences: list[InterviewExperience],
        company_questions: list[Question],
    ) -> dict[str, Any]:
        """In-memory computation of Bayesian topic frequencies and difficulty profiles."""
        topic_counts: dict[str, int] = {}
        weighted_topic_counts: dict[str, float] = {}

        for exp in experiences:
            w_i = cls.calculate_report_weight(exp.created_at)
            for r in (exp.rounds or []):
                for t in r.get("topics", []):
                    clean_t = t.strip()
                    topic_counts[clean_t] = topic_counts.get(clean_t, 0) + 1
                    weighted_topic_counts[clean_t] = weighted_topic_counts.get(clean_t, 0.0) + w_i

        for q in company_questions:
            for t in (q.topics or []):
                clean_t = t.strip()
                topic_counts[clean_t] = topic_counts.get(clean_t, 0) + 1
                weighted_topic_counts[clean_t] = weighted_topic_counts.get(clean_t, 0.0) + 1.0

        total_topic_mentions = sum(topic_counts.values()) or 1
        num_distinct_topics = max(1, len(topic_counts))
        uniform_prior_p0 = 1.0 / num_distinct_topics

        topic_profile: dict[str, dict[str, Any]] = {}
        for t, n_t in topic_counts.items():
            shrunk_freq = (n_t + cls.SHRINKAGE_ALPHA * uniform_prior_p0) / (
                total_topic_mentions + cls.SHRINKAGE_ALPHA
            )
            raw_freq = n_t / total_topic_mentions
            topic_profile[t] = {
                "count": n_t,
                "raw_frequency": round(raw_freq * 100, 1),
                "frequency": round(shrunk_freq * 100, 1),
                "weighted_score": round(weighted_topic_counts.get(t, 0.0), 2),
            }

        diff_counts: dict[str, int] = {"Easy": 0, "Medium": 0, "Hard": 0}
        for exp in experiences:
            diff = exp.difficulty_rating or "Medium"
            if diff in diff_counts:
                diff_counts[diff] += 1
            for r in (exp.rounds or []):
                rd = r.get("difficulty")
                if rd in diff_counts:
                    diff_counts[rd] += 1

        for q in company_questions:
            qd = q.difficulty or "Medium"
            if qd in diff_counts:
                diff_counts[qd] += 1

        total_diff_votes = sum(diff_counts.values()) or 1
        difficulty_profile = {
            d: {
                "count": cnt,
                "percentage": round((cnt / total_diff_votes) * 100, 1),
            }
            for d, cnt in diff_counts.items()
        }

        now = datetime.now(timezone.utc)
        recent_30d = 0
        recent_90d = 0
        for exp in experiences:
            if exp.created_at:
                c_at = exp.created_at if exp.created_at.tzinfo else exp.created_at.replace(tzinfo=timezone.utc)
                diff_days = (now - c_at).total_seconds() / 86400.0
                if diff_days <= 30:
                    recent_30d += 1
                if diff_days <= 90:
                    recent_90d += 1

        trend = "increasing" if recent_30d >= 2 else ("stable" if recent_90d >= 2 else "baseline")
        recency_profile = {
            "recent_30d_debriefs": recent_30d,
            "recent_90d_debriefs": recent_90d,
            "trend": trend,
            "last_aggregated_at": now.isoformat(),
        }

        sorted_topics = sorted(
            topic_profile.items(),
            key=lambda x: x[1]["frequency"],
            reverse=True,
        )
        mean_frequency = (
            round(sum(t[1]["frequency"] for t in sorted_topics) / len(sorted_topics), 1)
            if sorted_topics else 25.0
        )

        frequency_profile = {
            "mean": mean_frequency,
            "top_topics": [t[0] for t in sorted_topics[:5]],
        }

        acceptance_profile = {
            "mean": round(
                sum(q.acceptance_rate_percent for q in company_questions) / len(company_questions), 1
            ) if company_questions else 52.4,
        }

        comp.topic_profile = topic_profile
        comp.difficulty_profile = difficulty_profile
        comp.frequency_profile = frequency_profile
        comp.acceptance_profile = acceptance_profile
        comp.recency_profile = recency_profile
        if company_questions:
            comp.total_questions = len(company_questions)
            comp.unique_questions = len(company_questions)

        return {
            "company_id": comp.company_id,
            "debriefs_fused": len(experiences),
            "questions_linked": len(company_questions),
            "top_topics": [t[0] for t in sorted_topics[:3]],
            "status": "aggregated",
        }

    @classmethod
    async def aggregate_company(cls, session: AsyncSession, company_id: str) -> dict[str, Any]:
        """Incremental update for a single company."""
        comp = (await session.execute(
            select(Company).where(Company.company_id == company_id)
        )).scalars().first()

        if not comp:
            return {"error": f"Company {company_id} not found"}

        exps_res = await session.execute(
            select(InterviewExperience).where(
                InterviewExperience.company_id == company_id,
                InterviewExperience.status == "approved",
            )
        )
        experiences = list(exps_res.scalars().all())

        # Load questions for this company
        from sqlalchemy import cast, String
        q_res = await session.execute(
            select(Question).where(
                (cast(Question.companies, String).ilike(f"%{company_id}%"))
                | (Question.question_key.ilike(f"%{company_id}%"))
            )
        )
        company_questions = list(q_res.scalars().all())

        res = cls._compute_profiles(comp, experiences, company_questions)
        await session.flush()
        return res

    @classmethod
    async def recompute_company_intelligence(cls, session: AsyncSession, company_id: str) -> dict[str, Any]:
        """Alias for aggregate_company to support incremental recompute."""
        return await cls.aggregate_company(session, company_id)

    @classmethod
    async def aggregate_all(cls, session: AsyncSession) -> dict[str, Any]:
        """High-performance batch aggregation across all companies."""
        # 1. Fetch all approved experiences
        exps_res = await session.execute(
            select(InterviewExperience).where(InterviewExperience.status == "approved")
        )
        all_exps = list(exps_res.scalars().all())
        exps_by_company: dict[str, list[InterviewExperience]] = {}
        for e in all_exps:
            exps_by_company.setdefault(e.company_id, []).append(e)

        # 2. Fetch all questions
        q_res = await session.execute(select(Question))
        all_questions = list(q_res.scalars().all())
        q_by_company: dict[str, list[Question]] = {}
        for q in all_questions:
            if q.companies:
                for cid in q.companies:
                    q_by_company.setdefault(cid, []).append(q)

        # 3. Fetch all companies
        comps = list((await session.execute(select(Company))).scalars().all())

        results = []
        for comp in comps:
            c_exps = exps_by_company.get(comp.company_id, [])
            c_questions = q_by_company.get(comp.company_id, [])
            res = cls._compute_profiles(comp, c_exps, c_questions)
            results.append(res)

        await session.commit()
        return {
            "total_companies_aggregated": len(comps),
            "results": results[:10],
        }
