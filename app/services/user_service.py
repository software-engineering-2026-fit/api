from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import Session, select

from app.auth.lockout import (
    ensure_not_locked,
    register_failed_attempt,
    register_successful_attempt,
)
from app.auth.security import hash_password, verify_password
from app.models import (
    ContentReport,
    Exercise,
    ExercisePreference,
    RefreshToken,
    User,
    UserCreate,
    UserFollow,
    Workout,
    WorkoutRating,
    WorkoutShare,
)


def list_users(session: Session) -> list[User]:
    return list(session.exec(select(User).where(User.is_banned == False)).all())


def get_user(session: Session, user_id: UUID) -> User | None:
    return session.get(User, user_id)


def create_user(session: Session, user: UserCreate) -> User:
    db_user = User(
        email=user.email.strip().lower(),
        name=user.name.strip(),
        hashed_password=hash_password(user.password),
    )
    session.add(db_user)
    session.commit()
    session.refresh(db_user)
    return db_user


def authenticate_user(
    session: Session, email: str, password: str
) -> User | None:
    normalized_email = email.strip().lower()
    user = session.exec(
        select(User).where(func.lower(User.email) == normalized_email)
    ).first()
    if user is None or not user.hashed_password:
        return None
    ensure_not_locked(user)
    if not verify_password(password, user.hashed_password):
        register_failed_attempt(user)
        session.add(user)
        session.commit()
        return None
    if register_successful_attempt(user):
        session.add(user)
        session.commit()
        session.refresh(user)
    return user


def update_user_name(session: Session, user_id: UUID, new_name: str) -> User | None:
    user = session.get(User, user_id)
    if user is None:
        return None
    user.name = new_name
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def update_user_password(session: Session, user: User, new_password: str) -> User:
    stored_user = session.get(User, user.id)
    target = stored_user if stored_user is not None else user
    target.hashed_password = hash_password(new_password)
    session.add(target)
    session.commit()
    session.refresh(target)
    return target


def delete_user_account(session: Session, user: User) -> None:
    target = session.get(User, user.id)
    if target is None:
        return
    user = target
    workouts = session.exec(
        select(Workout).where(Workout.created_by_id == user.id)
    ).all()
    for workout in workouts:
        if workout.is_official:
            workout.created_by_id = None
            session.add(workout)
        else:
            session.delete(workout)

    exercises = session.exec(
        select(Exercise).where(Exercise.created_by_id == user.id)
    ).all()
    for exercise in exercises:
        exercise.created_by_id = None
        session.add(exercise)

    follows = session.exec(
        select(UserFollow).where(
            or_(
                UserFollow.follower_id == user.id,
                UserFollow.followed_id == user.id,
            )
        )
    ).all()
    for follow in follows:
        session.delete(follow)

    ratings = session.exec(
        select(WorkoutRating).where(WorkoutRating.user_id == user.id)
    ).all()
    for rating in ratings:
        session.delete(rating)

    shares = session.exec(
        select(WorkoutShare).where(
            or_(
                WorkoutShare.owner_id == user.id,
                WorkoutShare.shared_with_id == user.id,
            )
        )
    ).all()
    for share in shares:
        session.delete(share)

    for model in (ExercisePreference,):
        rows = session.exec(
            select(model).where(model.user_id == user.id)
        ).all()
        for row in rows:
            session.delete(row)

    reports = session.exec(
        select(ContentReport).where(ContentReport.reporter_id == user.id)
    ).all()
    for report in reports:
        session.delete(report)

    refresh_tokens = session.exec(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
    ).all()
    for refresh_token in refresh_tokens:
        session.delete(refresh_token)

    session.delete(user)
    session.commit()