from uuid import UUID

from sqlmodel import col, or_, select
from sqlmodel.sql.expression import SelectOfScalar

from app.models import Exercise


class ExerciseQueryBuilder:
    """Build an exercise catalog query from optional search criteria."""

    def __init__(self) -> None:
        self._statement: SelectOfScalar[Exercise] = select(Exercise)
        self._limit = 50
        self._offset = 0

    def search(self, query: str | None) -> "ExerciseQueryBuilder":
        if query:
            pattern = f"%{query.strip()}%"
            self._statement = self._statement.where(
                or_(
                    col(Exercise.name).ilike(pattern),
                    col(Exercise.description).ilike(pattern),
                    col(Exercise.muscle_group).ilike(pattern),
                    col(Exercise.equipment).ilike(pattern),
                )
            )
        return self

    def with_muscle_group(self, muscle_group: str | None) -> "ExerciseQueryBuilder":
        if muscle_group:
            self._statement = self._statement.where(
                col(Exercise.muscle_group).ilike(muscle_group.strip())
            )
        return self

    def with_equipment(self, equipment: str | None) -> "ExerciseQueryBuilder":
        if equipment:
            self._statement = self._statement.where(
                col(Exercise.equipment).ilike(equipment.strip())
            )
        return self

    def visible_to(self, user_id: UUID | None) -> "ExerciseQueryBuilder":
        if user_id is None:
            self._statement = self._statement.where(Exercise.is_official == True)
        else:
            self._statement = self._statement.where(
                or_(
                    Exercise.is_official == True,
                    Exercise.created_by_id == user_id,
                )
            )
        return self

    def paginate(self, limit: int = 50, offset: int = 0) -> "ExerciseQueryBuilder":
        self._limit = limit
        self._offset = offset
        return self

    def build(self) -> SelectOfScalar[Exercise]:
        return self._statement.order_by(Exercise.name).offset(self._offset).limit(
            self._limit
        )
