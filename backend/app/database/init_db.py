import json
import os
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import Base, engine, AsyncSessionLocal
from app.models import Company, DiagnosticQuestion
from app.models.candidate import CandidateProfile, SkillProfile, CandidateTargetCompany
from app.models.collection import InterviewExperience, RawDocument, SourceRegistry
from app.models.user import User
from app.services.collection.service import CollectionService


INITIAL_COMPANIES = [
    {
        "company_id": "google",
        "name": "Google",
        "tier": "Tier-1",
        "hiring_stages": ["Online Assessment", "Technical Round 1", "Technical Round 2", "Googliness & Behavioral"]
    },
    {
        "company_id": "amazon",
        "name": "Amazon",
        "tier": "Tier-1",
        "hiring_stages": ["Online Assessment (OA)", "Technical Interview 1", "Technical Interview 2", "Bar Raiser"]
    },
    {
        "company_id": "microsoft",
        "name": "Microsoft",
        "tier": "Tier-1",
        "hiring_stages": ["Codility OA", "DSA Round", "System Design & LLD", "AA Interview"]
    },
    {
        "company_id": "uber",
        "name": "Uber",
        "tier": "Tier-1",
        "hiring_stages": ["HackerRank OA", "Algorithms Round", "Concurrency & Architecture", "Engineering Manager"]
    },
    {
        "company_id": "atlassian",
        "name": "Atlassian",
        "tier": "Tier-1",
        "hiring_stages": ["Karat Interview", "Coding & Data Structures", "System Design", "Values Interview"]
    }
]


from sqlalchemy import select, text

async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Migrate existing questions table for Module 19 provenance fields
        await conn.execute(text("""
            ALTER TABLE questions 
                ADD COLUMN IF NOT EXISTS source_id VARCHAR(100),
                ADD COLUMN IF NOT EXISTS raw_document_id VARCHAR(255),
                ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION DEFAULT 1.0,
                ADD COLUMN IF NOT EXISTS key_points JSON DEFAULT '[]',
                ADD COLUMN IF NOT EXISTS follow_up_tree JSON DEFAULT '{}'
        """))
        
        await conn.execute(text("""
            ALTER TABLE interview_experiences
                ADD COLUMN IF NOT EXISTS user_id VARCHAR(36),
                ADD COLUMN IF NOT EXISTS user_trust_score DOUBLE PRECISION DEFAULT 0.75,
                ADD COLUMN IF NOT EXISTS matched_question_ids JSON DEFAULT '[]'
        """))

        # Ensure every table in `public` has RLS enabled & public Data API roles denied (Supabase security)
        if conn.dialect.name == "postgresql":
            unprotected = [
                r[0]
                for r in (
                    await conn.execute(
                        text(
                            "SELECT tablename FROM pg_tables "
                            "WHERE schemaname = 'public' AND rowsecurity = false"
                        )
                    )
                ).fetchall()
            ]
            if unprotected:
                roles = {
                    r[0]
                    for r in (
                        await conn.execute(
                            text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
                        )
                    ).fetchall()
                }
                for tbl in unprotected:
                    safe_tbl = tbl.replace('"', '""')
                    await conn.execute(text(f'ALTER TABLE public."{safe_tbl}" ENABLE ROW LEVEL SECURITY'))
                    if roles:
                        role_list = ", ".join(sorted(roles))
                        await conn.execute(text(f'REVOKE ALL ON TABLE public."{safe_tbl}" FROM {role_list}'))
                        await conn.execute(text(f'DROP POLICY IF EXISTS "deny_public_api" ON public."{safe_tbl}"'))
                        await conn.execute(
                            text(
                                f'CREATE POLICY "deny_public_api" ON public."{safe_tbl}" '
                                f"AS RESTRICTIVE FOR ALL TO {role_list} USING (false) WITH CHECK (false)"
                            )
                        )

    # Seed diagnostic questions and companies if not present
    async with AsyncSessionLocal() as session:
        # Sync all diagnostic questions by ID so expanded diagnostic banks automatically populate
        existing_diag_ids = set(
            (await session.execute(select(DiagnosticQuestion.id))).scalars().all()
        )
        json_path = Path(__file__).resolve().parent.parent / "config" / "diagnostic_questions.json"
        if json_path.exists():
            with open(json_path, "r", encoding="utf-8") as f:
                questions_data = json.load(f)
                for q in questions_data:
                    if q["id"] not in existing_diag_ids:
                        diag = DiagnosticQuestion(
                            id=q["id"],
                            topic_id=q["topic_id"],
                            topic_name=q["topic_name"],
                            question=q["question"],
                            options=q["options"],
                            correct_index=q["correct_index"],
                            explanation=q.get("explanation", ""),
                        )
                        session.add(diag)

        # Check companies
        comp_res = await session.execute(select(Company).limit(1))
        if not comp_res.scalars().first():
            for c in INITIAL_COMPANIES:
                company = Company(
                    company_id=c["company_id"],
                    name=c["name"],
                    tier=c["tier"],
                    hiring_stages=c["hiring_stages"],
                )
                session.add(company)

        # Seed optional demo user only when explicitly configured via environment variables
        demo_email = (os.getenv("DEMO_USER_EMAIL") or "").strip().lower()
        demo_password = os.getenv("DEMO_USER_PASSWORD") or ""
        if demo_email and demo_password:
            user_res = await session.execute(select(User).where(User.email == demo_email).limit(1))
            if not user_res.scalars().first():
                from app.utils.security import hash_password
                demo_user = User(
                    name=os.getenv("DEMO_USER_NAME", "Demo Candidate"),
                    email=demo_email,
                    password_hash=hash_password(demo_password),
                    graduation_year=2025,
                    branch="Computer Science & Engineering",
                )
                session.add(demo_user)
                await session.flush()
                demo_profile = CandidateProfile(
                    user_id=demo_user.id,
                    bio="Exploring PrepAI placement intelligence.",
                    target_company="Amazon",
                )
                session.add(demo_profile)

        await CollectionService.seed_default_sources(session)
        await session.commit()
