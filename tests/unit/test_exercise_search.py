import unittest

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.models import Exercise
from app.services.exercise_service import search_exercises


class ExerciseSearchTests(unittest.TestCase):
    def test_search_combines_filters_and_paginates_in_name_order(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(engine)
        try:
            with Session(engine) as session:
                session.add_all(
                    [
                        Exercise(
                            name="Z Press",
                            muscle_group="Shoulders",
                            equipment="Barbell",
                            is_official=True,
                        ),
                        Exercise(
                            name="Arnold Press",
                            muscle_group="Shoulders",
                            equipment="Dumbbell",
                            is_official=True,
                        ),
                        Exercise(
                            name="Bench Press",
                            muscle_group="Chest",
                            equipment="Barbell",
                            is_official=True,
                        ),
                        Exercise(
                            name="Military Press",
                            muscle_group="Shoulders",
                            equipment="Barbell",
                            is_official=True,
                        ),
                    ]
                )
                session.commit()

                results = search_exercises(
                    session,
                    query=" press ",
                    muscle_group=" shoulders ",
                    equipment=" barbell ",
                    limit=1,
                    offset=1,
                )

                self.assertEqual([exercise.name for exercise in results], ["Z Press"])
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
