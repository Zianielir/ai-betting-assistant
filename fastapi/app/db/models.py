from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    """Храним время в UTC и восстанавливаем часовой пояс, который теряет SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("Укажите часовой пояс для даты и времени")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(default=False, server_default=false())


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (Index("ix_predictions_user_created", "user_id", "created_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    season: Mapped[str]
    fixture_id: Mapped[int]
    model_version: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
    kickoff_utc: Mapped[datetime] = mapped_column(UTCDateTime())
    home_team: Mapped[str]
    away_team: Mapped[str]
    players: Mapped[list[PlayerPrediction]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by=lambda: PlayerPrediction.id
    )


class PlayerPrediction(Base):
    __tablename__ = "player_predictions"
    __table_args__ = (
        UniqueConstraint("prediction_id", "player_code", name="uq_prediction_player"),
        CheckConstraint("start_probability BETWEEN 0 AND 1", name="ck_start_probability"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"))
    team_name: Mapped[str]
    player_code: Mapped[int]
    player_name: Mapped[str]
    position: Mapped[str]
    start_probability: Mapped[float]
    predicted_starter: Mapped[bool]


class RequestLog(Base):
    __tablename__ = "request_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    method: Mapped[str]
    path: Mapped[str]
    status_code: Mapped[int]
    duration_ms: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
