from datetime import datetime, timezone
import uuid
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship

from app.database.postgres import Base


class TechnicalInterview(Base):
    """
    Module 6 & Module 17: Adaptive Technical Interview Simulation Session.
    Stores compact structured session state (never sending full chat history to LLM),
    state machine position, round metadata, delivery proxy metrics, and final report.
    """

    __tablename__ = "technical_interviews"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    company_id = Column(String(100), nullable=True, index=True)
    company_name = Column(String(255), nullable=True)
    role = Column(String(255), default="Software Development Engineer")

    round_number = Column(Integer, default=2)
    round_name = Column(String(255), default="Technical Interview")
    round_type = Column(String(50), default="coding")  # coding, system_design, behavioral, technical
    interaction_mode = Column(String(20), default="voice")  # voice, text

    # Module 17 state machine tracking
    current_state = Column(String(50), default="INTRO", nullable=False)
    status = Column(String(50), default="in_progress", index=True, nullable=False)
    difficulty_level = Column(String(20), default="Medium")
    depth = Column(Integer, default=0)
    question_count = Column(Integer, default=0)
    max_questions = Column(Integer, default=5)
    duration_minutes = Column(Integer, default=30)

    start_ts = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    deadline = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Compact session state per Module 7 & AGENTS.md Section 5.2
    session_state = Column(JSON, default=dict)

    # Deterministic scores & delivery proxy
    overall_score = Column(Float, default=0.0)
    technical_score = Column(Float, default=0.0)
    delivery_metrics = Column(JSON, default=dict)

    # Cost & token telemetry
    llm_calls_count = Column(Integer, default=0)
    tier1_only_turns = Column(Integer, default=0)
    tier2_llm_turns = Column(Integer, default=0)
    tokens_used = Column(Integer, default=0)

    final_report = Column(JSON, default=dict)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    messages = relationship(
        "InterviewMessage",
        back_populates="interview",
        cascade="all, delete-orphan",
        order_by="InterviewMessage.turn_index",
    )


class InterviewMessage(Base):
    """Stores individual interview turns, question IDs, input mode, and tiered evaluation outputs."""

    __tablename__ = "interview_messages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    interview_id = Column(
        String(36),
        ForeignKey("technical_interviews.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    turn_index = Column(Integer, nullable=False, default=0)
    sender = Column(String(30), nullable=False)  # interviewer, candidate, system
    state = Column(String(50), nullable=False)
    question_id = Column(String(255), nullable=True)
    content = Column(Text, nullable=False)
    input_mode = Column(String(20), default="text")  # voice, text, code
    evaluation = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    interview = relationship("TechnicalInterview", back_populates="messages")


class LLMCallLog(Base):
    """Logs LLM invocations, model choices, latency, and estimated token usage per AGENTS.md §5.2."""

    __tablename__ = "llm_calls"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    feature = Column(String(100), nullable=False, index=True)
    reference_id = Column(String(100), nullable=True, index=True)
    provider = Column(String(50), nullable=False)  # ollama, openai, deterministic
    model = Column(String(100), nullable=False)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

