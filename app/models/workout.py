from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    from app.models.workout_exercise import WorkoutExercise
    from app.models.user_workout import UserWorkout


class WorkoutCreate(SQLModel):
    name: str
    description: str | None = None


class WorkoutRead(SQLModel):
    id: UUID
    name: str
    description: str | None
    created_by_id: UUID | None = None
    imported_from_id: UUID | None = None
    is_imported: bool = False
    is_published: bool
    is_official: bool
    is_flagged: bool | None = None
    share_enabled: bool
    published_at: datetime | None
    is_owner: bool
    is_member: bool = False
    creator_name: str | None
    exercise_names: list[str]


class WorkoutShareCodeImport(SQLModel):
    share_code: str


class WorkoutShareCodeRead(SQLModel):
    enabled: bool
    share_code: str | None


class WorkoutShareCodeUpdate(SQLModel):
    enabled: bool


class Workout(SQLModel, table=True):
    __tablename__ = "workouts"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str
    description: str | None = None
    created_by_id: UUID | None = Field(default=None, foreign_key="users.id", index=True)
    imported_from_id: UUID | None = Field(default=None, index=True)
    is_published: bool = Field(default=False, nullable=False)
    is_official: bool = Field(default=False, nullable=False)
    is_flagged: bool = Field(default=False, nullable=False)
    share_code: str | None = Field(default=None, max_length=6, unique=True, index=True)
    published_at: datetime | None = Field(
        default=None,
        nullable=True,
        sa_type=DateTime(timezone=True),
    )

    user_links: list["UserWorkout"] = Relationship(
        back_populates="workout",
        sa_relationship_kwargs={"passive_deletes": True},
    )
    exercise_links: list["WorkoutExercise"] = Relationship(
        back_populates="workout",
        sa_relationship_kwargs={"cascade": "all, delete-orphan", "passive_deletes": True},
    )
