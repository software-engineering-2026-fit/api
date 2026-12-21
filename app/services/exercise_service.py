from uuid import UUID

from sqlmodel import Session

from app.models import Exercise, ExerciseCreate, ExerciseRead
from app.services.exercise_query_builder import ExerciseQueryBuilder


def is_exercise_visible_to_user(exercise: Exercise, user_id: UUID) -> bool:
    return exercise.is_official or exercise.created_by_id == user_id


def build_exercise_read(
    exercise: Exercise, user_id: UUID | None = None
) -> ExerciseRead:
    show_creator = exercise.is_official or (
        user_id is not None and exercise.created_by_id == user_id
    )
    return ExerciseRead(
        id=exercise.id,
        name=exercise.name,
        description=exercise.description,
        muscle_group=exercise.muscle_group,
        equipment=exercise.equipment,
        created_by_id=exercise.created_by_id if show_creator else None,
        is_official=exercise.is_official,
        is_flagged=None,
    )


def search_exercises(
    session: Session,
    query: str | None = None,
    muscle_group: str | None = None,
    equipment: str | None = None,
    limit: int = 50,
    offset: int = 0,
    user_id: UUID | None = None,
) -> list[Exercise]:
    statement = (
        ExerciseQueryBuilder()
        .visible_to(user_id)
        .search(query)
        .with_muscle_group(muscle_group)
        .with_equipment(equipment)
        .paginate(limit, offset)
        .build()
    )
    return list(session.exec(statement).all())


def get_exercise(session: Session, exercise_id: UUID) -> Exercise | None:
    return session.get(Exercise, exercise_id)


def get_visible_exercise(
    session: Session, exercise_id: UUID, user_id: UUID
) -> Exercise | None:
    exercise = session.get(Exercise, exercise_id)
    if exercise is None or not is_exercise_visible_to_user(exercise, user_id):
        return None
    return exercise


def create_exercise(session: Session, exercise: ExerciseCreate) -> Exercise:
    db_exercise = Exercise.model_validate(exercise)
    session.add(db_exercise)
    session.commit()
    session.refresh(db_exercise)
    return db_exercise
