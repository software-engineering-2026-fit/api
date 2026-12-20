import re
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.auth.security import get_current_user
from app.db.database import get_session
from app.models import (
    User,
    UserWorkout,
    Workout,
    WorkoutCreate,
    WorkoutExerciseCreate,
    WorkoutExerciseRead,
    WorkoutMemberRead,
    WorkoutRead,
    WorkoutShareCodeImport,
    WorkoutShareCodeRead,
    WorkoutShareCodeUpdate,
    WorkoutShare,
)
from app.services.exercise_service import get_exercise
from app.services.workout_service import (
    add_exercise_to_workout,
    create_workout,
    delete_workout,
    get_workout,
    get_workout_membership,
    list_workout_exercises,
    list_workout_members,
    list_workouts,
    remove_exercise_from_workout,
    update_workout,
    workout_share_code,
)

router = APIRouter(prefix="/workouts", tags=["workouts"])


@router.get("/", response_model=list[WorkoutRead])
def read_workouts(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutRead]:
    return [
        _workout_read(session, workout, current_user.id)
        for workout in list_workouts(session, current_user.id)
    ]

@router.get("/published", response_model=list[WorkoutRead])
def read_published_workouts(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutRead]:
    workouts = list(session.exec(
        select(Workout).where(
            (Workout.is_published == True) | (Workout.is_official == True)
        ).order_by(Workout.name)
    ).all())
    return [
        _workout_read(session, workout, current_user.id)
        for workout in workouts
    ]


@router.post("/import", response_model=WorkoutRead)
def import_workout(
    payload: WorkoutShareCodeImport,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    share_code = payload.share_code.strip().upper()
    if re.fullmatch(r"[A-Z0-9]{6}", share_code) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid 6-character share code is required",
        )

    workout = session.exec(
        select(Workout).where(Workout.share_code == share_code)
    ).first()
    if workout is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workout share code not found",
        )

    if get_workout_membership(session, workout.id, current_user.id) is None:
        session.add(UserWorkout(
            user_id=current_user.id,
            workout_id=workout.id,
            owner=False,
        ))
        session.commit()

    return _workout_read(session, workout, current_user.id)


@router.get("/{workout_id}", response_model=WorkoutRead)
def read_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    workout = _get_workout_or_404(session, workout_id)
    if (
        get_workout_membership(session, workout_id, current_user.id) is None
        and not workout.is_published
        and not workout.is_official
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")
    return _workout_read(session, workout, current_user.id)


def _workout_read(session: Session, workout: Workout, user_id: UUID) -> WorkoutRead:
    membership = get_workout_membership(session, workout.id, user_id)
    creator_id = workout.created_by_id
    if creator_id is None:
        owner_membership = session.exec(
            select(UserWorkout).where(
                UserWorkout.workout_id == workout.id,
                UserWorkout.owner == True,
            )
        ).first()
        creator_id = owner_membership.user_id if owner_membership else None
    creator = session.get(User, creator_id) if creator_id else None
    return WorkoutRead(
        id=workout.id,
        name=workout.name,
        description=workout.description,
        created_by_id=workout.created_by_id,
        is_published=workout.is_published,
        is_official=workout.is_official,
        is_flagged=workout.is_flagged,
        share_enabled=workout.share_code is not None,
        published_at=workout.published_at,
        is_owner=membership is not None and membership.owner,
        creator_name=creator.name if creator else None,
        exercise_names=[
            item.exercise.name
            for item in list_workout_exercises(session, workout.id)
        ],
    )


@router.post("/", response_model=Workout, status_code=status.HTTP_201_CREATED)
def add_workout(
    workout: WorkoutCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Workout:
    return create_workout(session, workout, current_user.id)


@router.patch("/{workout_id}", response_model=Workout)
def edit_workout(
    workout_id: UUID,
    workout: WorkoutCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Workout:
    current = _get_own_workout_or_404(session, workout_id, current_user)
    if not workout.name.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Workout name is required")
    if current.share_code is not None:
        updated_code = workout_share_code(current.id, workout.name.strip())
        _ensure_share_code_available(session, updated_code, current.id)
        current.share_code = updated_code
    return update_workout(session, current, workout)


@router.delete("/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    delete_workout(session, workout)

@router.post("/{workout_id}/publish", response_model=Workout)
def publish_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Workout:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    if workout.published_at is None:
        workout.published_at = datetime.now(timezone.utc)
    workout.is_published = True
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return workout


@router.get("/{workout_id}/share-code", response_model=WorkoutShareCodeRead)
def read_workout_share_code(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutShareCodeRead:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    return WorkoutShareCodeRead(
        enabled=workout.share_code is not None,
        share_code=workout.share_code,
    )


@router.put("/{workout_id}/share-code", response_model=WorkoutShareCodeRead)
def update_workout_share_code(
    workout_id: UUID,
    payload: WorkoutShareCodeUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutShareCodeRead:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    return _set_workout_share_code(session, workout, payload.enabled)


@router.post("/{workout_id}/share-code", response_model=WorkoutShareCodeRead)
def create_workout_share_code(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutShareCodeRead:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    return _set_workout_share_code(session, workout, True)


def _set_workout_share_code(
    session: Session, workout: Workout, enabled: bool
) -> WorkoutShareCodeRead:
    if enabled:
        workout.share_code = workout_share_code(workout.id, workout.name)
        _ensure_share_code_available(session, workout.share_code, workout.id)
    else:
        workout.share_code = None

    session.add(workout)
    session.commit()
    session.refresh(workout)
    return WorkoutShareCodeRead(
        enabled=workout.share_code is not None,
        share_code=workout.share_code,
    )


def _ensure_share_code_available(
    session: Session, share_code: str, workout_id: UUID
) -> None:
    existing = session.exec(
        select(Workout.id).where(
            Workout.share_code == share_code,
            Workout.id != workout_id,
        )
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This workout share code conflicts with another workout",
        )


@router.post("/{workout_id}/share", response_model=list[WorkoutMemberRead])
def share_workout(
    workout_id: UUID,
    payload: dict,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutMemberRead]:
    _get_own_workout_or_404(session, workout_id, current_user)
    user_id = payload.get("user_id")
    try:
        shared_with_id = UUID(str(user_id))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="A valid user_id is required") from None
    if session.get(User, shared_with_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    existing = session.exec(
        select(WorkoutShare).where(
            WorkoutShare.owner_id == current_user.id,
            WorkoutShare.workout_id == workout_id,
            WorkoutShare.shared_with_id == shared_with_id,
        )
    ).first()
    if existing is None:
        session.add(WorkoutShare(
            owner_id=current_user.id,
            workout_id=workout_id,
            shared_with_id=shared_with_id,
        ))
    membership = get_workout_membership(session, workout_id, shared_with_id)
    if membership is None:
        from app.models import UserWorkout
        session.add(UserWorkout(user_id=shared_with_id, workout_id=workout_id, owner=False))
    session.commit()
    return list_workout_members(session, workout_id)


@router.get("/{workout_id}/users", response_model=list[WorkoutMemberRead])
def read_workout_users(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutMemberRead]:
    _get_own_workout_or_404(session, workout_id, current_user)
    return list_workout_members(session, workout_id)


def _get_workout_or_404(session: Session, workout_id: UUID) -> Workout:
    workout = get_workout(session, workout_id)
    if workout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")
    return workout


def _get_own_workout_or_404(session: Session, workout_id: UUID, user: User) -> Workout:
    workout = _get_workout_or_404(session, workout_id)
    membership = get_workout_membership(session, workout_id, user.id)
    if membership is None or not membership.owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your workout")
    return workout


def _get_accessible_workout_or_404(
    session: Session, workout_id: UUID, user: User
) -> Workout:
    workout = _get_workout_or_404(session, workout_id)
    if (
        get_workout_membership(session, workout_id, user.id) is None
        and not workout.is_published
        and not workout.is_official
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")
    return workout


@router.get("/{workout_id}/exercises", response_model=list[WorkoutExerciseRead])
def read_workout_exercises(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutExerciseRead]:
    _get_accessible_workout_or_404(session, workout_id, current_user)
    return list_workout_exercises(session, workout_id)


@router.post(
    "/{workout_id}/exercises",
    response_model=list[WorkoutExerciseRead],
    status_code=status.HTTP_201_CREATED,
)
def add_workout_exercise(
    workout_id: UUID,
    data: WorkoutExerciseCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[WorkoutExerciseRead]:
    _get_own_workout_or_404(session, workout_id, current_user)
    if get_exercise(session, data.exercise_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exercise not found")
    add_exercise_to_workout(session, workout_id, data)
    return list_workout_exercises(session, workout_id)


@router.delete("/{workout_id}/exercises/{exercise_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workout_exercise(
    workout_id: UUID,
    exercise_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    _get_own_workout_or_404(session, workout_id, current_user)
    if not remove_exercise_from_workout(session, workout_id, exercise_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exercise not in workout")
