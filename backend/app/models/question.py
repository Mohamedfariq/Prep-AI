from datetime import datetime, timezone
import uuid
from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Column, DateTime, Float, JSON, String
from sqlalchemy.types import TypeDecorator

from app.database.postgres import Base


class EmbeddingVector(TypeDecorator):
    """Stores 384-dim pgvector `VECTOR(384)` on PostgreSQL and JSON array fallback on SQLite."""

    impl = JSON
    cache_ok = True
    comparator_factory = Vector.comparator_factory

    def __init__(self, dim: int = 384) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())


class Question(Base):
    __tablename__ = "questions"

    id = Column(String(255), primary_key=True, default=lambda: str(uuid.uuid4()))
    question_id = Column(String(255), unique=True, index=True, nullable=False)
    question_key = Column(String(255), index=True, nullable=False)
    title = Column(String(500), index=True, nullable=False)
    leetcode_url = Column(String(1000), nullable=True)
    difficulty = Column(String(100), index=True, nullable=False)
    topics = Column(JSON, default=list)  # List of topic strings
    frequency_percent = Column(Float, default=0.0)
    acceptance_rate_percent = Column(Float, default=0.0)
    companies = Column(JSON, default=list)  # List of company IDs/slugs

    recency_buckets = Column(String(255), nullable=True)
    has_thirty_days = Column(Boolean, default=False)
    has_three_months = Column(Boolean, default=False)
    has_six_months = Column(Boolean, default=False)
    has_more_than_six_months = Column(Boolean, default=False)
    has_all = Column(Boolean, default=False)

    # Module 19 Provenance & Knowledge Fields
    source_id = Column(String(100), nullable=True, index=True)
    raw_document_id = Column(String(255), nullable=True, index=True)
    confidence = Column(Float, default=1.0)
    key_points = Column(JSON, default=list)
    follow_up_tree = Column(JSON, default=dict)
    embedding = Column(EmbeddingVector(384), nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
