"""Modelos del Módulo 05: control de calidad, banco de pruebas y mejora continua del agente."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantOwned, Timestamps, UUIDPrimaryKey


class QATestCase(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Caso de prueba reutilizable para evaluar el comportamiento del agente sin efectos reales."""

    __tablename__ = "qa_test_cases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index("uq_qa_test_cases_tenant_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint("channel IN ('whatsapp', 'instagram')", name="channel"),
    )

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    input_messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    expected_behavior: Mapped[str | None] = mapped_column(Text)
    expected_keywords: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    forbidden_keywords: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    allowed_actions: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    forbidden_actions: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    channel: Mapped[str] = mapped_column(Text, server_default="whatsapp")
    simulation_context: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    is_active: Mapped[bool] = mapped_column(server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class QAEvaluationRun(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Corrida de evaluación (individual o por lotes) sobre una versión concreta del agente."""

    __tablename__ = "qa_evaluation_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index("ix_qa_evaluation_runs_tenant_version", "tenant_id", "agent_version", "created_at"),
        CheckConstraint("mode IN ('single', 'batch')", name="mode"),
        CheckConstraint(
            "judge_mode IN ('deterministic_only', 'deterministic_and_llm')",
            name="judge_mode",
        ),
        CheckConstraint("status IN ('completed', 'failed')", name="status"),
    )

    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    agent_version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(Text)
    judge_mode: Mapped[str] = mapped_column(Text, server_default="deterministic_only")
    status: Mapped[str] = mapped_column(Text, server_default="completed")
    total_cases: Mapped[int] = mapped_column(Integer, server_default="0")
    passed_cases: Mapped[int] = mapped_column(Integer, server_default="0")
    failed_cases: Mapped[int] = mapped_column(Integer, server_default="0")
    total_input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    total_output_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    avg_latency_ms: Mapped[int] = mapped_column(Integer, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class QAEvaluationResult(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Resultado individual de un caso, separando checks deterministas de evaluación por IA."""

    __tablename__ = "qa_evaluation_results"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["qa_evaluation_runs.tenant_id", "qa_evaluation_runs.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "test_case_id"],
            ["qa_test_cases.tenant_id", "qa_test_cases.id"],
            ondelete="SET NULL",
        ),
        Index("ix_qa_evaluation_results_tenant_run", "tenant_id", "run_id"),
    )

    run_id: Mapped[uuid.UUID]
    test_case_id: Mapped[uuid.UUID | None]
    case_name: Mapped[str] = mapped_column(Text)
    agent_reply: Mapped[str] = mapped_column(Text)
    handoff_triggered: Mapped[bool] = mapped_column(server_default="false")
    handoff_note: Mapped[str | None] = mapped_column(Text)
    sources_used: Mapped[int] = mapped_column(Integer, server_default="0")
    simulated_rule_actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    deterministic_checks: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    llm_evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    passed: Mapped[bool] = mapped_column(server_default="false")
    input_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, server_default="0")


class QAFeedback(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Calificación y observaciones de asesores sobre respuestas reales o simuladas."""

    __tablename__ = "qa_feedback"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "evaluation_result_id"],
            ["qa_evaluation_results.tenant_id", "qa_evaluation_results.id"],
            ondelete="SET NULL",
        ),
        CheckConstraint("rating IN ('good', 'needs_work', 'bad')", name="rating"),
        Index("ix_qa_feedback_tenant_created", "tenant_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    evaluation_result_id: Mapped[uuid.UUID | None]
    agent_version: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[str] = mapped_column(Text)
    issue_category: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    missing_knowledge_topic: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class QAImprovementProposal(UUIDPrimaryKey, TenantOwned, Timestamps, Base):
    """Propuesta de mejora de instrucciones o conocimiento (siempre requiere aprobación humana)."""

    __tablename__ = "qa_improvement_proposals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "source_run_id"],
            ["qa_evaluation_runs.tenant_id", "qa_evaluation_runs.id"],
            ondelete="SET NULL",
        ),
        CheckConstraint("kind IN ('instructions', 'rules', 'knowledge_gap')", name="kind"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        Index("ix_qa_proposals_tenant_status", "tenant_id", "status", "created_at"),
    )

    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    proposed_content: Mapped[str] = mapped_column(Text)
    source_run_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_agent_version: Mapped[int | None] = mapped_column(Integer)
