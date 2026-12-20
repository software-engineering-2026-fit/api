from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


class WeightEntry(SQLModel, table=True):
    __tablename__ = "weight_entries"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    weight: float = Field(nullable=False)
    recorded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        nullable=False,
        sa_type=DateTime(timezone=True),
    )


class UserFollow(SQLModel, table=True):
    __tablename__ = "user_follows"
    __table_args__ = (UniqueConstraint("follower_id", "followed_id", name="uq_user_follows"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    follower_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    followed_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")


class WorkoutRating(SQLModel, table=True):
    __tablename__ = "workout_ratings"
    __table_args__ = (UniqueConstraint("user_id", "workout_id", name="uq_workout_ratings"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    workout_id: UUID = Field(foreign_key="workouts.id", index=True, nullable=False, ondelete="CASCADE")
    rating: int = Field(nullable=False)


class WorkoutShare(SQLModel, table=True):
    __tablename__ = "workout_shares"
    __table_args__ = (UniqueConstraint("owner_id", "workout_id", "shared_with_id", name="uq_workout_shares"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    workout_id: UUID = Field(foreign_key="workouts.id", index=True, nullable=False, ondelete="CASCADE")
    shared_with_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")


class ContentReport(SQLModel, table=True):
    __tablename__ = "content_reports"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    reporter_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    content_type: str = Field(index=True, nullable=False)
    content_id: UUID = Field(index=True, nullable=False)
    reason: str = Field(nullable=False)
    resolved: bool = Field(default=False, nullable=False)
    status: str = Field(default="new", nullable=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        nullable=False,
        sa_type=DateTime(timezone=True),
    )


class ExercisePreference(SQLModel, table=True):
    __tablename__ = "exercise_preferences"
    __table_args__ = (UniqueConstraint("user_id", "exercise_id", name="uq_exercise_preferences"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", index=True, nullable=False, ondelete="CASCADE")
    exercise_id: UUID = Field(foreign_key="exercises.id", index=True, nullable=False, ondelete="CASCADE")
    is_available: bool = Field(default=True, nullable=False)
