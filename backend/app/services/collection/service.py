from datetime import datetime, timezone
import hashlib
import logging
from typing import Any
import uuid
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.collection import InterviewExperience, RawDocument, SourceRegistry
from app.models.question import Question
from app.services.collection.collectors.csv_collector import CSVPlacementCollector
from app.services.collection.collectors.github_collector import GitHubCollector
from app.services.collection.collectors.web_collector import WebScraperCollector
from app.services.collection.extractor import ExperienceExtractor
from app.services.collection.pii_scrubber import scrub_pii

logger = logging.getLogger("uvicorn")

DEFAULT_SOURCES = [
    {
        "id": "college_placement_seniors",
        "name": "College Senior Placement Feedback",
        "base_url": "internal://placement-cell",
        "access_method": "csv_import",
        "licence_or_terms": "Verified College Placement Feedback / Educational Use",
        "robots_status": "not_applicable",
        "reliability_score": 1.0,
        "rate_limit_per_minute": 60,
        "enabled": True,
    },
    {
        "id": "github_priti_experiences",
        "name": "FAANG & Top Tech Placement Debriefs (Amazon, Google, Microsoft, Oracle, IBM)",
        "base_url": "https://github.com/PRITI24/Interview-Experiences",
        "access_method": "github_api",
        "licence_or_terms": "Open Source / Permitted Interview Experiences Archive",
        "robots_status": "allowed",
        "reliability_score": 0.90,
        "rate_limit_per_minute": 30,
        "enabled": True,
    },
    {
        "id": "github_iitd_placement_experiences",
        "name": "Campus Placement Experiences (Uber, Atlassian, Adobe, Goldman Sachs, Rubrik, Samsung)",
        "base_url": "https://github.com/ChinmayMittal/IITD-CSE",
        "access_method": "github_api",
        "licence_or_terms": "Open Educational Placement Experiences Archive",
        "robots_status": "allowed",
        "reliability_score": 0.95,
        "rate_limit_per_minute": 30,
        "enabled": True,
    },
    {
        "id": "web_interview_university",
        "name": "Technical Interview Preparation Curriculum",
        "base_url": "https://raw.githubusercontent.com/jwasham/coding-interview-university/main/README.md",
        "access_method": "web_scrape",
        "licence_or_terms": "Creative Commons Attribution-ShareAlike",
        "robots_status": "allowed",
        "reliability_score": 0.80,
        "rate_limit_per_minute": 10,
        "enabled": True,
    },
]


class CollectionService:
    @staticmethod
    async def seed_default_sources(session: AsyncSession) -> None:
        """Seed initial approved source registry entries if empty."""
        for src in DEFAULT_SOURCES:
            existing = await session.get(SourceRegistry, src["id"])
            if not existing:
                source = SourceRegistry(
                    id=src["id"],
                    name=src["name"],
                    base_url=src["base_url"],
                    access_method=src["access_method"],
                    licence_or_terms=src["licence_or_terms"],
                    robots_status=src["robots_status"],
                    reliability_score=src["reliability_score"],
                    rate_limit_per_minute=src["rate_limit_per_minute"],
                    enabled=src["enabled"],
                )
                session.add(source)
            else:
                # Update details if existing
                existing.base_url = src["base_url"]
                existing.name = src["name"]
        await session.commit()

    @staticmethod
    async def list_sources(session: AsyncSession) -> list[SourceRegistry]:
        res = await session.execute(select(SourceRegistry).order_by(SourceRegistry.reliability_score.desc()))
        return list(res.scalars().all())

    @staticmethod
    async def toggle_source(session: AsyncSession, source_id: str, enabled: bool) -> SourceRegistry | None:
        source = await session.get(SourceRegistry, source_id)
        if not source:
            return None
        source.enabled = enabled
        await session.commit()
        await session.refresh(source)
        return source

    @classmethod
    async def run_collection(
        cls,
        session: AsyncSession,
        source_id: str,
        custom_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Execute collection for a registered source, deduplicate with SHA-256,
        scrub PII, extract structured experiences/questions, and link provenance.
        """
        source = await session.get(SourceRegistry, source_id)
        if not source:
            raise ValueError(f"Source with id '{source_id}' not found in registry.")

        if not source.enabled:
            raise ValueError(f"Source '{source.name}' is currently disabled in source_registry.")

        # Pick appropriate collector
        if source.access_method == "github_api":
            if "chinmay" in (source.base_url or "").lower() or source.id == "github_iitd_placement_experiences":
                collector = GitHubCollector(source_id=source.id, default_repo="ChinmayMittal/IITD-CSE", default_branch="main")
            elif "priti" in (source.base_url or "").lower() or source.id == "github_priti_experiences" or source.id == "github_curated_oa":
                collector = GitHubCollector(source_id=source.id, default_repo="PRITI24/Interview-Experiences", default_branch="master")
            else:
                repo_slug = source.base_url.replace("https://github.com/", "").strip("/") if source.base_url else "PRITI24/Interview-Experiences"
                collector = GitHubCollector(source_id=source.id, default_repo=repo_slug)
        elif source.access_method == "web_scrape":
            collector = WebScraperCollector(source_id=source.id, urls=[source.base_url] if source.base_url else None)
        elif source.access_method == "csv_import":
            collector = CSVPlacementCollector(source_id=source.id)
        else:
            raise ValueError(f"Unsupported access method: {source.access_method}")

        payloads = await collector.collect(custom_config)

        docs_saved = 0
        docs_skipped = 0
        experiences_extracted = 0
        questions_added = 0

        seen_q_ids: set[str] = set()
        seen_titles: set[str] = set()

        for payload in payloads:
            # 1. Compute SHA-256 content hash for deduplication
            content_hash = hashlib.sha256(payload.raw_text.encode("utf-8")).hexdigest()

            # Check if this exact content already exists for this source
            dup_query = await session.execute(
                select(RawDocument).where(
                    RawDocument.source_id == source.id,
                    RawDocument.content_hash == content_hash,
                )
            )
            existing_doc = dup_query.scalars().first()
            if existing_doc:
                docs_skipped += 1
                continue

            # 2. PII Scrubbing
            clean_text = scrub_pii(payload.raw_text)

            # 3. Store Immutable Raw Document
            raw_doc = RawDocument(
                source_id=source.id,
                url=payload.url,
                fetched_at=datetime.now(timezone.utc),
                content_hash=content_hash,
                http_status=payload.http_status,
                raw_text=clean_text,
                raw_html=payload.raw_html,
                licence_note=payload.licence_note,
                status="extracted",
            )
            session.add(raw_doc)
            await session.flush()  # to populate raw_doc.id
            docs_saved += 1

            # 4. Extract Structured Experience and Questions
            extracted = ExperienceExtractor.extract_from_raw_payload(clean_text, payload.metadata)
            if extracted:
                exp = InterviewExperience(
                    company_id=extracted.company_id,
                    company_name=extracted.company_name,
                    role=extracted.role,
                    batch_or_year=extracted.batch_or_year,
                    rounds=[r.model_dump() for r in extracted.rounds],
                    experience_summary=extracted.experience_summary,
                    difficulty_rating=extracted.difficulty_rating,
                    offer_status=extracted.offer_status,
                    source_id=source.id,
                    raw_document_id=raw_doc.id,
                    status="approved",
                )
                session.add(exp)
                await session.flush()
                experiences_extracted += 1

                # 5. Add extracted questions with provenance
                for q in extracted.questions:
                    clean_title = (q.title or "").strip()
                    if not clean_title or clean_title in seen_titles:
                        continue

                    # Check if question title already exists in DB
                    q_dup = await session.execute(
                        select(Question).where(Question.title == clean_title)
                    )
                    existing_q = q_dup.scalars().first()
                    if existing_q:
                        seen_titles.add(clean_title)
                        # Ensure company is associated if not present
                        if extracted.company_id and extracted.company_id not in (existing_q.companies or []):
                            existing_q.companies = list(set((existing_q.companies or []) + [extracted.company_id]))
                        continue

                    # Generate collision-safe question_id
                    title_hash = hashlib.md5(f"{extracted.company_id}_{clean_title}".encode()).hexdigest()[:10]
                    q_id = f"col_{title_hash}"

                    # Guard against in-memory collision
                    if q_id in seen_q_ids:
                        q_id = f"col_{title_hash}_{uuid.uuid4().hex[:4]}"
                    else:
                        # Guard against DB question_id collision
                        id_dup = await session.execute(
                            select(Question).where(Question.question_id == q_id)
                        )
                        if id_dup.scalars().first():
                            q_id = f"col_{title_hash}_{uuid.uuid4().hex[:4]}"

                    seen_q_ids.add(q_id)
                    seen_titles.add(clean_title)

                    new_q = Question(
                        question_id=q_id,
                        question_key=q_id,
                        title=clean_title,
                        difficulty=q.difficulty or "Medium",
                        topics=q.topics or ["General Problem Solving"],
                        companies=[extracted.company_id],
                        source_id=source.id,
                        raw_document_id=raw_doc.id,
                        confidence=source.reliability_score,
                        key_points=q.key_points or [f"Asked in {extracted.company_name} Technical Rounds"],
                    )
                    session.add(new_q)
                    questions_added += 1

            # Flush batch changes to database cleanly
            await session.flush()

        # Update source metadata
        source.last_scraped_at = datetime.now(timezone.utc)
        source.total_documents_collected += docs_saved
        await session.commit()

        return {
            "source_id": source.id,
            "source_name": source.name,
            "documents_collected": docs_saved,
            "documents_skipped_duplicate": docs_skipped,
            "experiences_extracted": experiences_extracted,
            "new_questions_indexed": questions_added,
        }

    @classmethod
    async def import_csv_feedback(
        cls,
        session: AsyncSession,
        csv_content: str,
        filename: str = "placement_feedback.csv",
    ) -> dict[str, Any]:
        """Import college placement feedback CSV into the collection pipeline."""
        return await cls.run_collection(
            session=session,
            source_id="college_placement_seniors",
            custom_config={"csv_content": csv_content, "filename": filename},
        )

    @classmethod
    async def collect_all_enabled_sources(cls, session: AsyncSession) -> list[dict[str, Any]]:
        """Trigger collection across all enabled sources in source_registry."""
        sources = await session.execute(select(SourceRegistry).where(SourceRegistry.enabled == True))
        enabled_sources = list(sources.scalars().all())
        results = []
        for src in enabled_sources:
            if src.access_method == "csv_import":
                continue  # CSV is uploaded on demand
            try:
                res = await cls.run_collection(session, src.id)
                results.append(res)
            except Exception as e:
                logger.error(f"Failed collection for source {src.id}: {e}")
                results.append({"source_id": src.id, "error": str(e)})
        return results

    @staticmethod
    async def get_raw_documents(
        session: AsyncSession,
        limit: int = 50,
        offset: int = 0,
        source_id: str | None = None,
    ) -> list[RawDocument]:
        query = select(RawDocument).order_by(RawDocument.fetched_at.desc())
        if source_id:
            query = query.where(RawDocument.source_id == source_id)
        res = await session.execute(query.limit(limit).offset(offset))
        return list(res.scalars().all())

    @staticmethod
    async def get_experiences(
        session: AsyncSession,
        limit: int = 100,
        offset: int = 0,
        company_id: str | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> list[InterviewExperience]:
        query = select(InterviewExperience).order_by(InterviewExperience.created_at.desc())
        if status:
            query = query.where(InterviewExperience.status == status)
        if company_id:
            query = query.where(InterviewExperience.company_id == company_id)
        if search:
            query = query.where(
                or_(
                    InterviewExperience.company_name.ilike(f"%{search}%"),
                    InterviewExperience.role.ilike(f"%{search}%"),
                    InterviewExperience.experience_summary.ilike(f"%{search}%"),
                )
            )
        res = await session.execute(query.limit(limit).offset(offset))
        return list(res.scalars().all())

    @staticmethod
    async def get_stats(session: AsyncSession) -> dict[str, Any]:
        sources_cnt = await session.execute(select(func.count(SourceRegistry.id)))
        active_sources_cnt = await session.execute(
            select(func.count(SourceRegistry.id)).where(SourceRegistry.enabled == True)
        )
        docs_cnt = await session.execute(select(func.count(RawDocument.id)))
        exp_cnt = await session.execute(select(func.count(InterviewExperience.id)))
        q_collected_cnt = await session.execute(
            select(func.count(Question.id)).where(Question.source_id.isnot(None))
        )

        return {
            "total_sources": sources_cnt.scalar_one() or 0,
            "active_sources": active_sources_cnt.scalar_one() or 0,
            "raw_documents_stored": docs_cnt.scalar_one() or 0,
            "interview_experiences_extracted": exp_cnt.scalar_one() or 0,
            "questions_from_collection": q_collected_cnt.scalar_one() or 0,
        }
