from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.auth.security import get_current_user
from app.db.database import get_session
from app.models import (
    User,
    UserNewUsername,
    UserProfileRead,
    UserPublicRead,
    UserRatingRead,
    Workout,
    WorkoutRating,
)
from app.services.user_service import get_user, list_users, update_user_name
from app.services.workout_service import (
    build_workout_read,
    get_workout_creator_id,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/", response_model=list[UserPublicRead])
def read_users(
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[User]:
    return list_users(session)


@router.get("/{user_id}", response_model=UserPublicRead)
def read_user(
    user_id: UUID,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> User:
    user = get_user(session, user_id)
    if user is None or user.is_banned:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return user


@router.get("/{user_id}/profile", response_model=UserProfileRead)
def read_user_profile(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> UserProfileRead:
    user = get_user(session, user_id)
    if user is None or user.is_banned:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    published_workouts = []
    workouts = session.exec(
        select(Workout)
        .where((Workout.is_published == True) | (Workout.is_official == True))
        .order_by(Workout.name)
    ).all()
    for workout in workouts:
        if get_workout_creator_id(session, workout) == user_id:
            published_workouts.append(
                build_workout_read(session, workout, current_user.id)
            )

    rating_rows = session.exec(
        select(WorkoutRating, Workout)
        .join(Workout, Workout.id == WorkoutRating.workout_id)
        .where(
            WorkoutRating.user_id == user_id,
            (Workout.is_published == True) | (Workout.is_official == True),
        )
        .order_by(Workout.name)
    ).all()
    ratings = []
    for workout_rating, workout in rating_rows:
        creator_id = get_workout_creator_id(session, workout)
        creator = session.get(User, creator_id) if creator_id else None
        ratings.append(
            UserRatingRead(
                workout_id=workout.id,
                workout_name=workout.name,
                rating=workout_rating.rating,
                creator_name=creator.name if creator else None,
            )
        )

    return UserProfileRead(
        id=user.id,
        name=user.name,
        published_workouts=published_workouts,
        ratings=ratings,
    )


@router.put("/edit/username", response_model=UserNewUsername)
def update_username(
    new_username: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> UserNewUsername:
    user = update_user_name(session, current_user.id, new_username)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return UserNewUsername(new_username=user.name)