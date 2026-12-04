from uuid import UUID

from sqlmodel import Session

from app.models import Exercise, ExerciseCreate
from app.services.exercise_query_builder import ExerciseQueryBuilder


def search_exercises(
    session: Session,
    query: str | None = None,
    muscle_group: str | None = None,
    equipment: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Exercise]:
    statement = (
        ExerciseQueryBuilder()
        .search(query)
        .with_muscle_group(muscle_group)
        .with_equipment(equipment)
        .paginate(limit, offset)
        .build()
    )
    return list(session.exec(statement).all())


def get_exercise(session: Session, exercise_id: UUID) -> Exercise | None:
    return session.get(Exercise, exercise_id)


def create_exercise(session: Session, exercise: ExerciseCreate) -> Exercise:
    db_exercise = Exercise.model_validate(exercise)
    session.add(db_exercise)
    session.commit()
    session.refresh(db_exercise)
    return db_exercise
