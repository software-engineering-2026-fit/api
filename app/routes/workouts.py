import re
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.auth.rate_limit import rate_limit
from app.auth.security import get_current_user
from app.db.database import get_session
from app.models import (
    User,
    Workout,
    WorkoutCreate,
    WorkoutExerciseCreate,
    WorkoutExerciseRead,
    WorkoutMemberRead,
    WorkoutRead,
    WorkoutShareCodeImport,
    WorkoutShareCodeRead,
    WorkoutShareCodeUpdate,
)
from app.services.exercise_service import get_visible_exercise
from app.services.workout_service import (
    add_exercise_to_workout,
    build_workout_read,
    create_workout,
    delete_workout,
    duplicate_workout_for_user,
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
        build_workout_read(session, workout, current_user.id)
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
        build_workout_read(session, workout, current_user.id)
        for workout in workouts
    ]


@router.post(
    "/import",
    response_model=WorkoutRead,
    dependencies=[Depends(rate_limit("workout_import", max_requests=15, window_seconds=60))],
)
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

    imported = duplicate_workout_for_user(session, workout, current_user.id)
    return build_workout_read(session, imported, current_user.id)


@router.post("/{workout_id}/import", response_model=WorkoutRead)
def import_workout_by_id(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    workout = _get_accessible_workout_or_404(session, workout_id, current_user)
    imported = duplicate_workout_for_user(session, workout, current_user.id)
    return build_workout_read(session, imported, current_user.id)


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
    return build_workout_read(session, workout, current_user.id)


@router.post("/", response_model=WorkoutRead, status_code=status.HTTP_201_CREATED)
def add_workout(
    workout: WorkoutCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    created = create_workout(session, workout, current_user.id)
    return build_workout_read(session, created, current_user.id)


@router.patch("/{workout_id}", response_model=WorkoutRead)
def edit_workout(
    workout_id: UUID,
    workout: WorkoutCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    current = _get_own_workout_or_404(session, workout_id, current_user)
    if not workout.name.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Workout name is required")
    if current.share_code is not None:
        updated_code = workout_share_code(current.id, workout.name.strip())
        _ensure_share_code_available(session, updated_code, current.id)
        current.share_code = updated_code
    updated = update_workout(session, current, workout)
    return build_workout_read(session, updated, current_user.id)


@router.delete("/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    delete_workout(session, workout)

@router.post("/{workout_id}/publish", response_model=WorkoutRead)
def publish_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    _enable_workout_sharing(session, workout)
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return build_workout_read(session, workout, current_user.id)


@router.post("/{workout_id}/unpublish", response_model=WorkoutRead)
def unpublish_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> WorkoutRead:
    workout = _get_own_workout_or_404(session, workout_id, current_user)
    _disable_workout_sharing(workout)
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return build_workout_read(session, workout, current_user.id)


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


def _enable_workout_sharing(session: Session, workout: Workout) -> None:
    if workout.imported_from_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Imported workouts cannot be shared",
        )
    if workout.share_code is None:
        code = workout_share_code(workout.id, workout.name)
        _ensure_share_code_available(session, code, workout.id)
        workout.share_code = code
    if workout.published_at is None:
        workout.published_at = datetime.now(timezone.utc)
    workout.is_published = True


def _disable_workout_sharing(workout: Workout) -> None:
    workout.share_code = None
    workout.is_published = False
    workout.is_official = False
    workout.published_at = None


def _set_workout_share_code(
    session: Session, workout: Workout, enabled: bool
) -> WorkoutShareCodeRead:
    if enabled:
        _enable_workout_sharing(session, workout)
    else:
        _disable_workout_sharing(workout)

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
    return list_workout_exercises(session, workout_id, current_user.id)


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
    if get_visible_exercise(session, data.exercise_id, current_user.id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exercise not found")
    add_exercise_to_workout(session, workout_id, data)
    return list_workout_exercises(session, workout_id, current_user.id)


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
