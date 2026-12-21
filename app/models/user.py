from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlmodel import Field, Relationship, SQLModel

from app.models.workout import WorkoutRead

if TYPE_CHECKING:
    from app.models.user_workout import UserWorkout

#Creating a end user table in the database
class User(SQLModel, table=True):
    __tablename__ = "users"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    email: str = Field(index=True, unique=True)
    name: str
    hashed_password: str
    is_admin: bool = Field(default=False, nullable=False)
    is_banned: bool = Field(default=False, nullable=False)
    ban_reason: str | None = Field(default=None, nullable=True)
    # Login lockout state (internal only; never expose in response models).
    failed_login_attempts: int = Field(
        default=0, nullable=False, sa_column_kwargs={"server_default": "0"}
    )
    locked_until: datetime | None = Field(
        default=None, nullable=True, sa_type=DateTime(timezone=True)
    )

    workout_links: list["UserWorkout"] = Relationship(
        back_populates="user",
        sa_relationship_kwargs={"cascade": "all, delete-orphan", "passive_deletes": True},
    )

#End user way to create a account
class UserCreate(SQLModel):
    email: str
    name: str
    password: str

#Api reply reading end user 
class UserRead(SQLModel):
    id: UUID
    email: str
    name: str
    is_admin: bool
    is_banned: bool = False


class UserPublicRead(SQLModel):
    id: UUID
    name: str

class UserNewUsername(SQLModel):
    new_username: str


class UserPasswordChange(SQLModel):
    current_password: str
    new_password: str


class UserRatingRead(SQLModel):
    workout_id: UUID
    workout_name: str
    rating: int
    creator_name: str | None = None


class UserProfileRead(SQLModel):
    id: UUID
    name: str
    published_workouts: list[WorkoutRead]
    ratings: list[UserRatingRead]
