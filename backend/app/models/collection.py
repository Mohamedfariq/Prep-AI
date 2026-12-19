from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, JSON, String, Text

from app.database.postgres import Base


class SourceRegistry(Base):
    __tablename__ = "source_registry"

    id = Column(String(100), primary_key=True)  # unique identifier, e.g. "college_seniors_2024", "github_curated_oa"
    name = Column(String(255), nullable=False)
    base_url = Column(String(1000), nullable=True)
    access_method = Column(String(50), nullable=False)  # "csv_import", "github_api", "web_scrape", "manual"
    licence_or_terms = Column(String(500), default="Permitted / Educational Fair Use")
    robots_status = Column(String(50), default="allowed")  # "allowed", "restricted", "not_applicable"
    reliability_score = Column(Float, default=0.85)  # Prior s_src (e.g. 1.0 for verified college seniors)
    rate_limit_per_minute = Column(Integer, default=15)
    enabled = Column(Boolean, default=True)
    last_scraped_at = Column(DateTime(timezone=True), nullable=True)
    total_documents_collected = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RawDocument(Base):
    __tablename__ = "raw_documents"

    id = Column(String(255), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_id = Column(String(100), index=True, nullable=False)
    url = Column(String(1000), index=True, nullable=False)
    fetched_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    content_hash = Column(String(64), index=True, nullable=False)  # SHA-256 for change detection & deduplication
    http_status = Column(Integer, default=200)
    raw_text = Column(Text, nullable=False)  # PII-scrubbed clean text
    raw_html = Column(Text, nullable=True)
    licence_note = Column(String(500), nullable=True)
    status = Column(String(50), default="raw", index=True)  # "raw", "extracted", "approved", "quarantined"
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class InterviewExperience(Base):
    __tablename__ = "interview_experiences"

    id = Column(String(255), primary_key=True, default=lambda: str(uuid.uuid4()))
    company_id = Column(String(100), index=True, nullable=False)
    company_name = Column(String(255), index=True, nullable=False)
    role = Column(String(255), default="Software Development Engineer")
    batch_or_year = Column(String(50), nullable=True)
    rounds = Column(JSON, default=list)  # List of rounds with names, formats, questions asked
    experience_summary = Column(Text, nullable=False)
    difficulty_rating = Column(String(50), default="Medium")  # Easy, Medium, Hard
    offer_status = Column(String(50), default="Offered")  # Offered, Rejected, Unknown
    
    # Provenance linkage back to Source and Raw Document
    source_id = Column(String(100), index=True, nullable=False)
    raw_document_id = Column(String(255), index=True, nullable=False)
    user_id = Column(String(36), nullable=True, index=True)
    user_trust_score = Column(Float, default=0.75)
    matched_question_ids = Column(JSON, default=list)
    status = Column(String(50), default="approved", index=True)  # "pending", "approved"
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
