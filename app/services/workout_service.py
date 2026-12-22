import hashlib
from uuid import UUID

from datetime import datetime, timezone

from sqlmodel import Session, delete, select, update

from app.models import (
    Exercise,
    User,
    UserWorkout,
    Workout,
    WorkoutCreate,
    WorkoutExercise,
    WorkoutExerciseCreate,
    WorkoutExerciseRead,
    WorkoutMemberRead,
    WorkoutRead,
    WorkoutSession,
    WorkoutSessionCreate,
    WorkoutSessionLog,
    WorkoutSessionLogCreate,
    WorkoutSessionLogRead,
    WorkoutSessionLogUpdate,
)

from app.services.exercise_service import build_exercise_read


def workout_share_code(workout_id: UUID, workout_name: str) -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digest = hashlib.sha256(f"{workout_id}:{workout_name}".encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big") % (len(alphabet) ** 6)
    code = []
    for _ in range(6):
        value, remainder = divmod(value, len(alphabet))
        code.append(alphabet[remainder])
    return "".join(reversed(code))


def list_workouts(session: Session, user_id: UUID) -> list[Workout]:
    statement = (
        select(Workout)
        .join(UserWorkout, UserWorkout.workout_id == Workout.id)
        .where(UserWorkout.user_id == user_id, UserWorkout.owner == True)
        .distinct()
    )
    return list(session.exec(statement).all())


def get_workout_creator_id(session: Session, workout: Workout) -> UUID | None:
    if workout.created_by_id is not None:
        return workout.created_by_id
    owner_membership = session.exec(
        select(UserWorkout).where(
            UserWorkout.workout_id == workout.id,
            UserWorkout.owner == True,
        )
    ).first()
    return owner_membership.user_id if owner_membership else None


def build_workout_read(
    session: Session, workout: Workout, user_id: UUID
) -> WorkoutRead:
    membership = get_workout_membership(session, workout.id, user_id)
    creator_id = get_workout_creator_id(session, workout)
    creator = session.get(User, creator_id) if creator_id else None
    imported_from_id: UUID | None = None
    if workout.imported_from_id is not None:
        original = session.get(Workout, workout.imported_from_id)
        if original is not None and (
            original.is_published
            or original.is_official
            or get_workout_membership(session, original.id, user_id) is not None
        ):
            imported_from_id = workout.imported_from_id
    return WorkoutRead(
        id=workout.id,
        name=workout.name,
        description=workout.description,
        created_by_id=creator_id,
        imported_from_id=imported_from_id,
        is_imported=workout.imported_from_id is not None,
        is_published=workout.is_published,
        is_official=workout.is_official,
        is_flagged=None,
        share_enabled=workout.share_code is not None,
        published_at=workout.published_at,
        is_owner=membership is not None and membership.owner,
        is_member=membership is not None,
        creator_name=creator.name if creator else None,
        exercise_names=[
            item.exercise.name
            for item in list_workout_exercises(session, workout.id, user_id)
        ],
    )


def get_workout(session: Session, workout_id: UUID) -> Workout | None:
    return session.get(Workout, workout_id)


def get_workout_membership(
    session: Session, workout_id: UUID, user_id: UUID
) -> UserWorkout | None:
    return session.exec(
        select(UserWorkout).where(
            UserWorkout.user_id == user_id,
            UserWorkout.workout_id == workout_id,
        )
    ).first()


def list_workout_members(
    session: Session, workout_id: UUID
) -> list[WorkoutMemberRead]:
    rows = session.exec(
        select(UserWorkout, User)
        .join(User, User.id == UserWorkout.user_id)
        .where(
            UserWorkout.workout_id == workout_id,
            UserWorkout.owner == True,
        )
        .order_by(User.name)
    ).all()
    return [
        WorkoutMemberRead(
            user_id=user.id,
            name=user.name,
            owner=membership.owner,
        )
        for membership, user in rows
    ]


def duplicate_workout_for_user(
    session: Session, workout: Workout, user_id: UUID
) -> Workout:
    copy = Workout(
        name=workout.name,
        description=workout.description,
        created_by_id=user_id,
        imported_from_id=workout.id,
    )
    session.add(copy)
    session.flush()
    session.add(
        UserWorkout(user_id=user_id, workout_id=copy.id, owner=True)
    )
    exercise_links = session.exec(
        select(WorkoutExercise).where(WorkoutExercise.workout_id == workout.id)
    ).all()
    for link in exercise_links:
        session.add(
            WorkoutExercise(
                workout_id=copy.id,
                exercise_id=link.exercise_id,
                description=link.description,
            )
        )
    session.commit()
    session.refresh(copy)
    return copy


def create_workout(
    session: Session, workout_data: WorkoutCreate, user_id: UUID
) -> Workout:
    workout = Workout(
        name=workout_data.name,
        description=workout_data.description,
        created_by_id=user_id,
    )
    session.add(workout)
    session.flush()
    session.add(
        UserWorkout(user_id=user_id, workout_id=workout.id, owner=True)
    )
    session.commit()
    session.refresh(workout)
    return workout


def update_workout(
    session: Session,
    workout: Workout,
    workout_data: WorkoutCreate,
) -> Workout:
    workout.name = workout_data.name.strip()
    workout.description = workout_data.description
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return workout


def delete_workout(session: Session, workout: Workout) -> None:
    membership_ids = list(
        session.exec(
            select(UserWorkout.id).where(UserWorkout.workout_id == workout.id)
        ).all()
    )
    if membership_ids:
        active_session_ids = list(
            session.exec(
                select(WorkoutSession.id).where(
                    WorkoutSession.user_workout_id.in_(membership_ids),
                    WorkoutSession.ended_at.is_(None),
                )
            ).all()
        )
        if active_session_ids:
            session.exec(
                delete(WorkoutSessionLog).where(
                    WorkoutSessionLog.workout_session_id.in_(active_session_ids)
                )
            )
            session.exec(
                delete(WorkoutSession).where(
                    WorkoutSession.id.in_(active_session_ids)
                )
            )
        session.exec(
            update(WorkoutSession)
            .where(
                WorkoutSession.user_workout_id.in_(membership_ids),
                WorkoutSession.ended_at.is_not(None),
            )
            .values(workout_name_snapshot=workout.name)
        )
        session.exec(
            update(UserWorkout)
            .where(UserWorkout.id.in_(membership_ids))
            .values(workout_id=None)
        )
    session.flush()
    session.delete(workout)
    session.commit()


def list_workout_exercises(
    session: Session, workout_id: UUID, viewer_user_id: UUID | None = None
) -> list[WorkoutExerciseRead]:
    rows = session.exec(
        select(WorkoutExercise, Exercise)
        .join(Exercise, Exercise.id == WorkoutExercise.exercise_id)
        .where(WorkoutExercise.workout_id == workout_id)
        .order_by(Exercise.name)
    ).all()
    return [
        WorkoutExerciseRead(
            exercise=build_exercise_read(exercise, viewer_user_id),
            description=link.description,
        )
        for link, exercise in rows
    ]


def _get_workout_exercise(
    session: Session, workout_id: UUID, exercise_id: UUID
) -> WorkoutExercise | None:
    return session.exec(
        select(WorkoutExercise).where(
            WorkoutExercise.workout_id == workout_id,
            WorkoutExercise.exercise_id == exercise_id,
        )
    ).first()


def add_exercise_to_workout(
    session: Session, workout_id: UUID, data: WorkoutExerciseCreate
) -> WorkoutExercise:
    link = _get_workout_exercise(session, workout_id, data.exercise_id)
    if link is None:
        link = WorkoutExercise(workout_id=workout_id, **data.model_dump())
    else:
        link.description = data.description
    session.add(link)
    session.commit()
    session.refresh(link)
    return link


def remove_exercise_from_workout(
    session: Session, workout_id: UUID, exercise_id: UUID
) -> bool:
    link = _get_workout_exercise(session, workout_id, exercise_id)
    if link is None:
        return False
    session.delete(link)
    session.commit()
    return True


def create_workout_session(
    session: Session,
    user_workout_id: UUID,
    data: WorkoutSessionCreate,
    workout_name: str | None = None,
) -> WorkoutSession:
    workout_session = WorkoutSession(
        user_workout_id=user_workout_id,
        date=data.date,
        workout_name_snapshot=workout_name,
    )
    session.add(workout_session)
    session.commit()
    session.refresh(workout_session)
    return workout_session


def end_workout_session(
    session: Session, workout_session: WorkoutSession
) -> WorkoutSession:
    if workout_session.ended_at is None:
        workout_session.ended_at = datetime.now(timezone.utc)
        session.add(workout_session)
        session.commit()
        session.refresh(workout_session)
    return workout_session


def get_workout_session(
    session: Session, session_id: UUID, user_id: UUID
) -> WorkoutSession | None:
    return session.exec(
        select(WorkoutSession)
        .join(UserWorkout, UserWorkout.id == WorkoutSession.user_workout_id)
        .where(
            WorkoutSession.id == session_id,
            UserWorkout.user_id == user_id,
        )
    ).first()


def list_workout_sessions(session: Session, user_id: UUID) -> list[WorkoutSession]:
    statement = (
        select(WorkoutSession)
        .join(UserWorkout, UserWorkout.id == WorkoutSession.user_workout_id)
        .where(UserWorkout.user_id == user_id)
        .order_by(WorkoutSession.date.desc(), WorkoutSession.id.desc())
    )
    return list(session.exec(statement).all())


def list_workout_session_logs(
    session: Session, workout_session_id: UUID
) -> list[WorkoutSessionLogRead]:
    rows = session.exec(
        select(WorkoutSessionLog, Exercise)
        .join(Exercise, Exercise.id == WorkoutSessionLog.exercise_id)
        .where(WorkoutSessionLog.workout_session_id == workout_session_id)
        .order_by(WorkoutSessionLog.timestamp, WorkoutSessionLog.id)
    ).all()
    return [
        _read_workout_session_log(log, exercise)
        for log, exercise in rows
    ]


def _read_workout_session_log(
    workout_log: WorkoutSessionLog, exercise: Exercise
) -> WorkoutSessionLogRead:
    return WorkoutSessionLogRead(
        id=workout_log.id,
        workout_session_id=workout_log.workout_session_id,
        exercise_id=workout_log.exercise_id,
        exercise_name=exercise.name,
        weight=workout_log.weight,
        reps=workout_log.reps,
        exhaustion_level=workout_log.exhaustion_level,
        timestamp=workout_log.timestamp,
    )


def get_workout_session_log(
    session: Session, log_id: UUID, workout_session_id: UUID
) -> tuple[WorkoutSessionLog, Exercise] | None:
    return session.exec(
        select(WorkoutSessionLog, Exercise)
        .join(Exercise, Exercise.id == WorkoutSessionLog.exercise_id)
        .where(
            WorkoutSessionLog.id == log_id,
            WorkoutSessionLog.workout_session_id == workout_session_id,
        )
    ).first()


def create_workout_session_log(
    session: Session,
    workout_session_id: UUID,
    data: WorkoutSessionLogCreate,
) -> WorkoutSessionLogRead:
    workout_log = WorkoutSessionLog(
        workout_session_id=workout_session_id,
        **data.model_dump(),
    )
    session.add(workout_log)
    session.commit()
    session.refresh(workout_log)
    exercise = session.get(Exercise, workout_log.exercise_id)
    if exercise is None:
        raise RuntimeError("The exercise was deleted while saving its session log.")
    return _read_workout_session_log(workout_log, exercise)


def update_workout_session_log(
    session: Session,
    workout_log: WorkoutSessionLog,
    data: WorkoutSessionLogUpdate,
) -> WorkoutSessionLogRead:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(workout_log, field, value)
    session.add(workout_log)
    session.commit()
    session.refresh(workout_log)
    exercise = session.get(Exercise, workout_log.exercise_id)
    if exercise is None:
        raise RuntimeError("The exercise for this session log no longer exists.")
    return _read_workout_session_log(workout_log, exercise)


def delete_workout_session_log(session: Session, workout_log: WorkoutSessionLog) -> None:
    session.delete(workout_log)
    session.commit()


def get_workout_for_session(
    session: Session, workout_session: WorkoutSession
) -> Workout | None:
    membership = session.get(UserWorkout, workout_session.user_workout_id)
    if membership is None or membership.workout_id is None:
        return None
    return session.get(Workout, membership.workout_id)
