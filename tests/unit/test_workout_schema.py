import unittest
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import event, inspect
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models import (
    Exercise,
    User,
    UserWorkout,
    Workout,
    WorkoutExercise,
    WorkoutSession,
    WorkoutSessionLog,
    WorkoutSessionLogUpdate,
)
from app.services.workout_service import (
    delete_workout,
    delete_workout_session_log,
    get_workout_session_log,
    update_workout_session_log,
)


class WorkoutDataIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _) -> None:
            connection.execute("PRAGMA foreign_keys=ON")

        SQLModel.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self) -> None:
        self.session.close()
        self.engine.dispose()

    def test_target_tables_use_uuid_primary_keys_and_index_foreign_keys(self) -> None:
        expected_tables = {
            "users",
            "workouts",
            "user_workouts",
            "workout_session",
            "exercises",
            "workout_exercises",
            "workout_session_log",
            "workout_ratings",
            "workout_shares",
            "content_reports",
            "exercise_preferences",
            "refresh_tokens",
        }
        self.assertEqual(set(SQLModel.metadata.tables), expected_tables)
        expected_columns = {
            "users": {
                "id",
                "email",
                "name",
                "hashed_password",
                "is_admin",
                "is_banned",
                "ban_reason",
                "failed_login_attempts",
                "locked_until",
            },
            "workouts": {
                "id",
                "name",
                "description",
                "created_by_id",
                "imported_from_id",
                "is_published",
                "is_official",
                "is_flagged",
                "share_code",
                "published_at",
            },
            "user_workouts": {"id", "user_id", "workout_id", "owner"},
            "workout_session": {
                "id",
                "user_workout_id",
                "date",
                "ended_at",
                "workout_name_snapshot",
            },
            "exercises": {
                "id",
                "name",
                "description",
                "muscle_group",
                "equipment",
                "created_by_id",
                "is_official",
                "is_flagged",
            },
            "workout_exercises": {
                "id",
                "workout_id",
                "exercise_id",
                "description",
            },
            "workout_session_log": {
                "id",
                "workout_session_id",
                "exercise_id",
                "weight",
                "reps",
                "exhaustion_level",
                "timestamp",
            },
            "workout_ratings": {"id", "user_id", "workout_id", "rating"},
            "workout_shares": {"id", "owner_id", "workout_id", "shared_with_id"},
            "content_reports": {
                "id",
                "reporter_id",
                "content_type",
                "content_id",
                "reason",
                "resolved",
                "status",
                "created_at",
            },
            "exercise_preferences": {"id", "user_id", "exercise_id", "is_available"},
            "refresh_tokens": {
                "id",
                "user_id",
                "token_hash",
                "expires_at",
                "created_at",
                "revoked_at",
            },
        }

        inspector = inspect(self.engine)
        for table_name in expected_tables:
            table = SQLModel.metadata.tables[table_name]
            self.assertEqual(set(table.columns.keys()), expected_columns[table_name])
            primary_key = list(table.primary_key.columns)
            self.assertEqual([column.name for column in primary_key], ["id"])
            self.assertIs(primary_key[0].type.python_type, UUID)

            indexed_columns = {
                column_name
                for index in inspector.get_indexes(table_name)
                for column_name in index["column_names"]
            }
            for foreign_key in inspector.get_foreign_keys(table_name):
                self.assertIn(foreign_key["constrained_columns"][0], indexed_columns)

        expected_foreign_keys = {
            "user_workouts": {
                ("user_id", "users", "id"),
                ("workout_id", "workouts", "id"),
            },
            "workout_session": {
                ("user_workout_id", "user_workouts", "id"),
            },
            "workout_exercises": {
                ("workout_id", "workouts", "id"),
                ("exercise_id", "exercises", "id"),
            },
            "workout_session_log": {
                ("workout_session_id", "workout_session", "id"),
                ("exercise_id", "exercises", "id"),
            },
            "refresh_tokens": {
                ("user_id", "users", "id"),
            },
        }
        for table_name, expected in expected_foreign_keys.items():
            actual = {
                (
                    foreign_key["constrained_columns"][0],
                    foreign_key["referred_table"],
                    foreign_key["referred_columns"][0],
                )
                for foreign_key in inspector.get_foreign_keys(table_name)
            }
            self.assertEqual(actual, expected)

    def test_associations_and_multiple_independent_logs(self) -> None:
        user = User(email="user@example.com", name="User", hashed_password="hash")
        other_user = User(
            email="other@example.com", name="Other User", hashed_password="hash"
        )
        workout = Workout(name="Strength")
        another_workout = Workout(name="Cardio")
        exercise = Exercise(name="Bench Press")
        self.session.add_all([user, other_user, workout, another_workout, exercise])
        self.session.flush()

        owner_link = UserWorkout(
            user_id=user.id, workout_id=workout.id, owner=True
        )
        shared_link = UserWorkout(
            user_id=other_user.id, workout_id=workout.id, owner=False
        )
        another_user_workout = UserWorkout(
            user_id=user.id, workout_id=another_workout.id, owner=True
        )
        exercise_link = WorkoutExercise(
            workout_id=workout.id,
            exercise_id=exercise.id,
            description="Controlled tempo",
        )
        another_exercise_link = WorkoutExercise(
            workout_id=another_workout.id,
            exercise_id=exercise.id,
        )
        workout_session = WorkoutSession(
            user_workout=owner_link,
            date=datetime(2026, 11, 13, tzinfo=timezone.utc),
        )
        first_log = WorkoutSessionLog(
            workout_session=workout_session,
            exercise_id=exercise.id,
            reps=8,
            weight=40,
        )
        second_log = WorkoutSessionLog(
            workout_session=workout_session,
            exercise_id=exercise.id,
            reps=6,
            weight=45,
        )
        self.session.add_all(
            [
                owner_link,
                shared_link,
                another_user_workout,
                exercise_link,
                another_exercise_link,
                workout_session,
                first_log,
                second_log,
            ]
        )
        self.session.commit()

        self.assertNotEqual(first_log.id, second_log.id)
        self.assertEqual(
            len(
                self.session.exec(
                    select(WorkoutSessionLog).where(
                        WorkoutSessionLog.exercise_id == exercise.id
                    )
                ).all()
            ),
            2,
        )
        self.assertEqual(len(workout.user_links), 2)
        self.assertEqual(len(workout.exercise_links), 1)
        self.assertEqual(len(user.workout_links), 2)
        self.assertEqual(len(exercise.workout_links), 2)

    def test_individual_logs_can_be_updated_and_deleted_independently(self) -> None:
        user = User(email="logs@example.com", name="User", hashed_password="hash")
        workout = Workout(name="Strength")
        exercise = Exercise(name="Bench Press")
        self.session.add_all([user, workout, exercise])
        self.session.flush()
        membership = UserWorkout(
            user_id=user.id,
            workout_id=workout.id,
            owner=True,
        )
        workout_session = WorkoutSession(
            user_workout=membership,
            date=datetime(2026, 11, 13, tzinfo=timezone.utc),
        )
        first_log = WorkoutSessionLog(
            workout_session=workout_session,
            exercise_id=exercise.id,
            reps=8,
            weight=40,
        )
        second_log = WorkoutSessionLog(
            workout_session=workout_session,
            exercise_id=exercise.id,
            reps=6,
            weight=45,
        )
        self.session.add_all(
            [membership, workout_session, first_log, second_log]
        )
        self.session.commit()

        log_row = get_workout_session_log(
            self.session, first_log.id, workout_session.id
        )
        self.assertIsNotNone(log_row)
        updated = update_workout_session_log(
            self.session, log_row[0], WorkoutSessionLogUpdate(reps=9)
        )
        self.assertEqual(updated.reps, 9)

        log_row = get_workout_session_log(
            self.session, first_log.id, workout_session.id
        )
        self.assertIsNotNone(log_row)
        delete_workout_session_log(self.session, log_row[0])
        self.assertIsNone(self.session.get(WorkoutSessionLog, first_log.id))
        self.assertIsNotNone(self.session.get(WorkoutSessionLog, second_log.id))
        self.assertIsNotNone(self.session.get(Exercise, exercise.id))

    def test_deleting_workout_preserves_sessions_and_logs(self) -> None:
        user = User(email="user@example.com", name="User", hashed_password="hash")
        workout = Workout(name="Shared")
        exercise = Exercise(name="Squat")
        self.session.add_all([user, workout, exercise])
        self.session.flush()
        membership = UserWorkout(
            user_id=user.id, workout_id=workout.id, owner=True
        )
        session_row = WorkoutSession(
            user_workout=membership,
            date=datetime.now(timezone.utc),
            ended_at=datetime.now(timezone.utc),
        )
        active_session_row = WorkoutSession(
            user_workout=membership,
            date=datetime.now(timezone.utc),
        )
        self.session.add_all(
            [
                membership,
                WorkoutExercise(workout_id=workout.id, exercise_id=exercise.id),
                session_row,
                active_session_row,
                WorkoutSessionLog(
                    workout_session=session_row,
                    exercise_id=exercise.id,
                ),
                WorkoutSessionLog(
                    workout_session=active_session_row,
                    exercise_id=exercise.id,
                ),
            ]
        )
        self.session.commit()
        workout_id = workout.id
        exercise_id = exercise.id
        user_id = user.id
        membership_id = membership.id
        session_id = session_row.id
        active_session_id = active_session_row.id

        delete_workout(self.session, workout)

        self.assertIsNone(self.session.get(Workout, workout_id))
        self.assertIsNotNone(self.session.get(Exercise, exercise_id))
        self.assertIsNotNone(self.session.get(User, user_id))
        self.assertEqual(self.session.exec(select(WorkoutExercise)).all(), [])
        preserved_membership = self.session.get(UserWorkout, membership_id)
        self.assertIsNotNone(preserved_membership)
        self.assertIsNone(preserved_membership.workout_id)
        preserved_session = self.session.get(WorkoutSession, session_id)
        self.assertIsNotNone(preserved_session)
        self.assertEqual(preserved_session.workout_name_snapshot, "Shared")
        self.assertIsNone(self.session.get(WorkoutSession, active_session_id))
        self.assertEqual(len(self.session.exec(select(WorkoutSessionLog)).all()), 1)

    def test_db_delete_workout_nullifies_user_workout_and_preserves_sessions(self) -> None:
        user = User(email="dbdel@example.com", name="User", hashed_password="hash")
        workout = Workout(name="DB Deleted")
        exercise = Exercise(name="Deadlift")
        self.session.add_all([user, workout, exercise])
        self.session.flush()
        membership = UserWorkout(
            user_id=user.id, workout_id=workout.id, owner=True
        )
        session_row = WorkoutSession(
            user_workout=membership,
            date=datetime.now(timezone.utc),
        )
        self.session.add_all(
            [
                membership,
                WorkoutExercise(workout_id=workout.id, exercise_id=exercise.id),
                session_row,
                WorkoutSessionLog(
                    workout_session=session_row,
                    exercise_id=exercise.id,
                ),
            ]
        )
        self.session.commit()
        workout_id = workout.id
        membership_id = membership.id
        session_id = session_row.id

        self.session.delete(workout)
        self.session.commit()
        self.session.expire_all()

        self.assertIsNone(self.session.get(Workout, workout_id))
        self.assertEqual(self.session.exec(select(WorkoutExercise)).all(), [])
        preserved_membership = self.session.get(UserWorkout, membership_id)
        self.assertIsNotNone(preserved_membership)
        self.assertIsNone(preserved_membership.workout_id)
        self.assertIsNotNone(self.session.get(WorkoutSession, session_id))
        self.assertEqual(len(self.session.exec(select(WorkoutSessionLog)).all()), 1)

if __name__ == "__main__":
    unittest.main()
