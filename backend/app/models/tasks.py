import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TaskTemplate(Base):
    __tablename__ = "task_templates"

    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verification_type: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)
    base_points: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    min_age: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    max_age: Mapped[int] = mapped_column(Integer, default=16, nullable=False)


class Task(Base):
    __tablename__ = "tasks"

    child_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("children.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("task_templates.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="learning", nullable=False)
    verification_type: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)
    points: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="parent", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="approved", index=True, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"

    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    correct_answer: Mapped[str] = mapped_column(String(255), nullable=False)
    hint: Mapped[str] = mapped_column(Text, default="", nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class TaskSubmission(Base):
    __tablename__ = "task_submissions"

    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    client_uuid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    evidence_ref: Mapped[str] = mapped_column(Text, default="", nullable=False)
    auto_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    parent_decision: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    question_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    submitted_answer: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hints_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PointLedger(Base):
    __tablename__ = "point_ledger"

    child_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("children.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tasks.id"), nullable=True)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
