from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.models.candidate import CandidateProfile
from app.models.company import Company
from app.routers.dependencies import get_current_user
from app.services.oa_engine.selector import OASelector

from app.services.collection.curated_companies_data import ALL_100_COMPANIES

CURATED_COMPANY_IDS = [c["company_id"] for c in ALL_100_COMPANIES]
CURATED_ID_ORDER = {cid: idx for idx, cid in enumerate(CURATED_COMPANY_IDS)}

router = APIRouter(prefix="/api/companies", tags=["companies"])


@router.get("")
async def get_companies(
    search: str | None = None,
    letter: str | None = None,
    curated_only: bool = True,
    limit: int = 1000,
    user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    stmt = select(Company)
    if curated_only:
        stmt = stmt.where(Company.company_id.in_(CURATED_COMPANY_IDS))

    if search:
        stmt = stmt.where(Company.name.ilike(f"%{search}%"))
    if letter and letter.upper() != "ALL":
        if letter == "#":
            stmt = stmt.where(Company.name.regexp_match(r"^[0-9]"))
        else:
            stmt = stmt.where(Company.name.ilike(f"{letter}%"))

    rows = (await session.execute(stmt)).scalars().all()

    # Sort curated companies by defined priority (user target companies first)
    if curated_only and not search and (not letter or letter.upper() == "ALL"):
        rows = sorted(rows, key=lambda c: CURATED_ID_ORDER.get(c.company_id, 999))
    else:
        rows = sorted(rows, key=lambda c: c.name.lower())

    prof = (
        await session.execute(
            select(CandidateProfile).where(CandidateProfile.user_id == user.id)
        )
    ).scalars().first()
    target_company = prof.target_company if prof else None

    companies_list = []
    for c in rows[:limit]:
        role = "Software Development Engineer"
        if c.description and "Target Role: " in c.description:
            role = c.description.split("Target Role: ")[-1].rstrip(")")
        elif c.hiring_stages and isinstance(c.hiring_stages, list) and len(c.hiring_stages) > 0:
            role = c.hiring_stages[0].get("role", "Software Development Engineer")

        total_rounds = len(c.hiring_stages) if c.hiring_stages and isinstance(c.hiring_stages, list) else 4

        companies_list.append({
            "id": c.id,
            "company_id": c.company_id,
            "name": c.name,
            "logo": c.logo or c.name[:2].upper(),
            "description": c.description,
            "tier": c.tier or "Tier-1 Tech",
            "role": role,
            "total_rounds": total_rounds,
            "hiring_stages": c.hiring_stages or [],
            "total_questions": c.total_questions or 12,
            "unique_questions": c.unique_questions or 12,
        })

    return {"target_company": target_company, "companies": companies_list, "total_curated": len(companies_list)}


@router.get("/{company_id}")
async def get_company_detail(
    company_id: str,
    user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    stmt = select(Company).where(Company.company_id == company_id)
    c = (await session.execute(stmt)).scalars().first()
    if not c:
        # Try fallback match by name
        stmt_fallback = select(Company).where(Company.name.ilike(company_id))
        c = (await session.execute(stmt_fallback)).scalars().first()
        if not c:
            raise HTTPException(status_code=404, detail="Company not found")

    prof = (
        await session.execute(
            select(CandidateProfile).where(CandidateProfile.user_id == user.id)
        )
    ).scalars().first()
    candidate_data = {
        "user_id": user.id,
        "target_company": prof.target_company if prof else None,
        "overall_mastery": prof.overall_mastery if prof else 0.0,
    }

    oa_profile = {
        "company_id": c.company_id,
        "total_questions": c.total_questions,
        "unique_questions": c.unique_questions,
        "topic_profile": c.topic_profile or {},
        "difficulty_profile": c.difficulty_profile or {},
        "frequency_profile": c.frequency_profile or {},
        "acceptance_profile": c.acceptance_profile or {},
        "recency_profile": c.recency_profile or {},
        "cluster_profile": c.cluster_profile or {},
    }

    role = "Software Development Engineer"
    if c.description and "Target Role: " in c.description:
        role = c.description.split("Target Role: ")[-1].rstrip(")")
    elif c.hiring_stages and isinstance(c.hiring_stages, list) and len(c.hiring_stages) > 0:
        role = c.hiring_stages[0].get("role", "Software Development Engineer")

    company_data = {
        "id": c.id,
        "company_id": c.company_id,
        "name": c.name,
        "logo": c.logo or c.name[:2].upper(),
        "description": c.description,
        "tier": c.tier or "Tier-1 Tech",
        "role": role,
        "total_rounds": len(c.hiring_stages) if c.hiring_stages and isinstance(c.hiring_stages, list) else 4,
        "hiring_stages": c.hiring_stages or [],
    }

    oa_blueprint = await OASelector.get_company_blueprint(session, c.company_id)

    return {
        "company": company_data,
        "oa_profile": oa_profile,
        "candidate_profile": candidate_data,
        "oa_blueprint": oa_blueprint,
    }


@router.get("/{company_id}/profile")
async def get_company_profile(
    company_id: str,
    user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    stmt = select(Company).where(Company.company_id == company_id)
    c = (await session.execute(stmt)).scalars().first()
    if not c:
        raise HTTPException(status_code=404, detail="Company not found")
    return {
        "company_id": c.company_id,
        "total_questions": c.total_questions,
        "unique_questions": c.unique_questions,
        "topic_profile": c.topic_profile or {},
        "difficulty_profile": c.difficulty_profile or {},
        "frequency_profile": c.frequency_profile or {},
        "acceptance_profile": c.acceptance_profile or {},
        "recency_profile": c.recency_profile or {},
        "cluster_profile": c.cluster_profile or {},
    }
