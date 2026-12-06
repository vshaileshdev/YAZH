import uuid
from datetime import date, datetime, time

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RewardRule(Base):
    __tablename__ = "reward_rules"

    child_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("children.id", ondelete="CASCADE"), unique=True, index=True
    )
    points_per_minute: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    daily_max_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    bedtime_start: Mapped[time] = mapped_column(Time, default=time(21, 0), nullable=False)
    bedtime_end: Mapped[time] = mapped_column(Time, default=time(7, 0), nullable=False)
    school_hours: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {"enabled": True, "start": "08:30", "end": "15:00", "days": [1, 2, 3, 4, 5]},
        nullable=False,
    )
    approval_threshold_points: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    offline_daily_cap_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)


class RestrictedApp(Base):
    __tablename__ = "restricted_apps"

    child_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("children.id", ondelete="CASCADE"), index=True)
    package_name: Mapped[str] = mapped_column(String(255), nullable=False)
    app_label: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    app_group: Mapped[str] = mapped_column(String(64), default="entertainment", nullable=False)
    policy: Mapped[str] = mapped_column(String(24), default="earn_to_unlock", nullable=False)


class UnlockGrant(Base):
    __tablename__ = "unlock_grants"

    child_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("children.id", ondelete="CASCADE"), index=True)
    app_group: Mapped[str] = mapped_column(String(64), default="all_restricted", nullable=False)
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    granted_by: Mapped[str] = mapped_column(String(32), default="earned", nullable=False)


class Device(Base):
    __tablename__ = "devices"

    child_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("children.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(16), default="android", nullable=False)
    device_name: Mapped[str] = mapped_column(String(128), default="Android Phone", nullable=False)
    device_token: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    agent_version: Mapped[str] = mapped_column(String(32), default="0.1.0", nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tamper_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    force_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_device_owner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    installed_apps: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)


class DeviceCommand(Base):
    """Remote control commands issued by the parent mobile app (lock now, bonus unlock, sync rules)."""

    __tablename__ = "device_commands"

    device_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    issued_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    command_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UsageSummary(Base):
    __tablename__ = "usage_summaries"

    device_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    package_or_group: Mapped[str] = mapped_column(String(255), nullable=False)
    foreground_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
