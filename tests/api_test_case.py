import os
import unittest
from collections.abc import Iterator

os.environ.setdefault("SECRET_KEY", "api-tests-only-secret-key-at-least-32-bytes")

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.auth.rate_limit import reset_rate_limits
from app.auth.security import get_current_user
from app.db.database import get_session
from app.main import app
from app.models import User


class ApiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        reset_rate_limits()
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
        self.user = User(
            email="api-test@example.com",
            name="API Test",
            hashed_password="hash",
        )
        self.session.add(self.user)
        self.session.commit()
        self.user_id = self.user.id

        def current_user_override() -> User:
            user = self.session.get(User, self.user_id)
            if user is None:
                raise AssertionError("Test user disappeared from the database")
            return user

        def session_override() -> Iterator[Session]:
            with Session(self.engine) as request_session:
                yield request_session

        app.dependency_overrides[get_current_user] = current_user_override
        app.dependency_overrides[get_session] = session_override

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()

    def client(self) -> TestClient:
        return TestClient(app)
