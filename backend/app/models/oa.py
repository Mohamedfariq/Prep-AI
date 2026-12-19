from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship

from app.database.postgres import Base


class OAAttempt(Base):
    """
    Module 4: Realistic OA Simulation Attempt.
    Enforces server-authoritative timer, dynamic blueprint, and SQL-computed metrics.
    """
    __tablename__ = "oa_attempts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(String(100), nullable=True, index=True)
    company_name = Column(String(255), nullable=True)

    # Dynamic Blueprint configuration (e.g. {"coding": 2, "aptitude": 5, "cs_mcq": 5, "duration_minutes": 60})
    blueprint = Column(JSON, default=dict)

    # Server-Authoritative Timer (AGENTS.md Section 5.6)
    start_ts = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    deadline = Column(DateTime(timezone=True), nullable=False)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    
    # Status: 'in_progress', 'submitted', 'timed_out'
    status = Column(String(50), default="in_progress", index=True, nullable=False)

    # Scores and Telemetry (computed deterministically in SQL/Python)
    score = Column(Float, default=0.0)
    total_possible_score = Column(Float, default=100.0)
    accuracy = Column(Float, default=0.0)
    time_spent_seconds = Column(Integer, default=0)

    # Question sequence IDs stored for reproducibility
    question_ids = Column(JSON, default=list)

    # Integrity Monitoring (tab switches, paste events)
    integrity_log = Column(JSON, default=list)

    # SQL-derived analytics summary (section breakdown, topic mastery)
    metrics_summary = Column(JSON, default=dict)
    
    # Optional LLM qualitative feedback summary (Module 4)
    llm_summary = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    results = relationship("OAQuestionResult", back_populates="attempt", cascade="all, delete-orphan")


class OAQuestionResult(Base):
    """
    Stores individual question attempts and partial test-case scores for an OA attempt.
    """
    __tablename__ = "oa_question_results"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    attempt_id = Column(String(36), ForeignKey("oa_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(String(255), nullable=False, index=True)
    
    # Section: 'coding', 'aptitude', 'cs_mcq'
    section = Column(String(50), nullable=False, index=True)
    title = Column(String(500), nullable=False)
    topic = Column(String(100), nullable=False, index=True)
    difficulty = Column(String(50), default="Medium")

    # Candidate submission: code string or selected option index
    user_answer = Column(Text, nullable=True)
    
    # Scoring
    is_correct = Column(Boolean, default=False)
    partial_score = Column(Float, default=0.0)  # 0.0 to 1.0
    score_awarded = Column(Float, default=0.0)
    max_score = Column(Float, default=10.0)
    time_spent_seconds = Column(Integer, default=0)

    # Coding specific test cases
    test_cases_passed = Column(Integer, default=0)
    total_test_cases = Column(Integer, default=0)
    verdict = Column(String(100), default="Pending")  # Accepted, Wrong Answer, TLE, Partial, Completed

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    attempt = relationship("OAAttempt", back_populates="results")


class PerformanceHistory(Base):
    """
    Unified performance tracking adhering to AGENTS.md Section 7 & Module 4/8/21.
    Required index: (user_id, ts)
    """
    __tablename__ = "performance_history"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(50), nullable=False)  # 'oa_attempt', 'interview_mock', 'practice_question'
    reference_id = Column(String(100), nullable=True)
    company_id = Column(String(100), nullable=True)
    topic_id = Column(String(100), nullable=True)
    
    score = Column(Float, default=0.0)
    accuracy = Column(Float, default=0.0)
    time_spent_seconds = Column(Integer, default=0)
    details = Column(JSON, default=dict)

    ts = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
