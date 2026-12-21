from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_
from sqlmodel import Session, select

from app.auth.security import get_current_user
from app.db.database import get_session
from app.models import (
    ContentReport,
    Exercise,
    ExerciseCreate,
    ExercisePreference,
    User,
    UserFollow,
    UserWorkout,
    Workout,
    WorkoutExercise,
    WorkoutRating,
    WorkoutSessionLog,
)
from app.services.exercise_service import get_visible_exercise
from app.services.token_service import revoke_all_refresh_tokens
from app.services.workout_service import (
    delete_workout,
    list_workout_exercises,
    workout_share_code,
)

router = APIRouter(prefix="/social", tags=["social"])

class AdminReportStatusUpdate(BaseModel):
    status: Literal["new", "in_review", "resolved"]


class AdminBanUpdate(BaseModel):
    banned: bool
    reason: str | None = None


class AdminWorkoutPayload(BaseModel):
    name: str
    description: str | None = None
    exercise_ids: list[UUID] = Field(default_factory=list)


def _require_admin(user: User) -> None:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required")


@router.get("/admin/reports")
def admin_reports(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[dict]:
    _require_admin(current_user)
    reports = session.exec(
        select(ContentReport).order_by(ContentReport.created_at.desc())
    ).all()
    result = []
    for report in reports:
        reporter = session.get(User, report.reporter_id)
        if report.content_type == "workout":
            content = session.get(Workout, report.content_id)
        elif report.content_type == "exercise":
            content = session.get(Exercise, report.content_id)
        elif report.content_type == "user":
            content = session.get(User, report.content_id)
        else:
            content = None
        result.append({
            "id": str(report.id),
            "reporter_id": str(report.reporter_id),
            "reporter_name": reporter.name if reporter else "Deleted user",
            "content_type": report.content_type,
            "content_id": str(report.content_id),
            "content_title": getattr(content, "name", None) or "Unavailable content",
            "reason": report.reason,
            "resolved": report.resolved,
            "status": report.status,
            "created_at": report.created_at,
        })
    return result


@router.put("/admin/reports/{report_id}/status")
def admin_update_report_status(
    report_id: UUID,
    payload: AdminReportStatusUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    report = session.get(ContentReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    report.status = payload.status
    report.resolved = payload.status == "resolved"
    session.add(report)
    session.commit()
    return {"id": str(report.id), "status": report.status, "resolved": report.resolved}


@router.get("/admin/users")
def admin_users(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[dict]:
    _require_admin(current_user)
    statement = select(User).order_by(User.name)
    if q and q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(User.name.ilike(term), User.email.ilike(term)))
    users = session.exec(statement).all()
    counts = session.exec(
        select(ContentReport.content_id, func.count(ContentReport.id))
        .where(
            ContentReport.content_type == "user",
            ContentReport.resolved == False,
        )
        .group_by(ContentReport.content_id)
    ).all()
    report_count_by_user = {str(user_id): count for user_id, count in counts}
    return [
        {
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "is_admin": user.is_admin,
            "is_banned": user.is_banned,
            "ban_reason": user.ban_reason,
            "report_count": report_count_by_user.get(str(user.id), 0),
        }
        for user in users
    ]


def _admin_workout_data(session: Session, workout: Workout) -> dict:
    exercises = list_workout_exercises(session, workout.id)
    return {
        "id": str(workout.id),
        "name": workout.name,
        "description": workout.description,
        "is_published": workout.is_published,
        "is_official": workout.is_official,
        "is_flagged": workout.is_flagged,
        "published_at": workout.published_at,
        "exercise_ids": [str(item.exercise.id) for item in exercises],
        "exercise_names": [item.exercise.name for item in exercises],
    }


def _validate_admin_exercise_ids(session: Session, exercise_ids: list[UUID]) -> list[UUID]:
    unique_ids = list(dict.fromkeys(exercise_ids))
    if not unique_ids:
        return []
    found_ids = set(session.exec(
        select(Exercise.id).where(Exercise.id.in_(unique_ids))
    ).all())
    if len(found_ids) != len(unique_ids):
        raise HTTPException(status_code=422, detail="One or more exercises were not found")
    return unique_ids


@router.get("/admin/workouts")
def admin_workouts(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[dict]:
    _require_admin(current_user)
    workouts = session.exec(
        select(Workout).order_by(Workout.name)
    ).all()
    return [_admin_workout_data(session, workout) for workout in workouts]


@router.post("/admin/workouts", status_code=status.HTTP_201_CREATED)
def admin_create_workout(
    payload: AdminWorkoutPayload,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Workout name is required")
    exercise_ids = _validate_admin_exercise_ids(session, payload.exercise_ids)
    workout = Workout(
        name=name,
        description=payload.description,
        created_by_id=current_user.id,
        is_official=True,
        is_published=True,
        published_at=datetime.now(timezone.utc),
    )
    session.add(workout)
    session.flush()
    code = workout_share_code(workout.id, name)
    collision = session.exec(
        select(Workout.id).where(
            Workout.share_code == code,
            Workout.id != workout.id,
        )
    ).first()
    if collision is not None:
        raise HTTPException(status_code=409, detail="Workout share code collision")
    workout.share_code = code
    session.add(UserWorkout(user_id=current_user.id, workout_id=workout.id, owner=True))
    for exercise_id in exercise_ids:
        session.add(WorkoutExercise(workout_id=workout.id, exercise_id=exercise_id))
    session.commit()
    session.refresh(workout)
    return _admin_workout_data(session, workout)


@router.patch("/admin/workouts/{workout_id}")
def admin_update_workout(
    workout_id: UUID,
    payload: AdminWorkoutPayload,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    workout = session.get(Workout, workout_id)
    if workout is None or not workout.is_official:
        raise HTTPException(status_code=404, detail="Official workout not found")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Workout name is required")
    exercise_ids = set(_validate_admin_exercise_ids(session, payload.exercise_ids))
    if workout.share_code is not None:
        updated_code = workout_share_code(workout.id, name)
        collision = session.exec(
            select(Workout.id).where(
                Workout.share_code == updated_code,
                Workout.id != workout.id,
            )
        ).first()
        if collision is not None:
            raise HTTPException(status_code=409, detail="Workout share code collision")
        workout.share_code = updated_code
    workout.name = name
    workout.description = payload.description
    existing_links = session.exec(
        select(WorkoutExercise).where(WorkoutExercise.workout_id == workout.id)
    ).all()
    existing_ids = {link.exercise_id for link in existing_links}
    for link in existing_links:
        if link.exercise_id not in exercise_ids:
            session.delete(link)
    for exercise_id in exercise_ids - existing_ids:
        session.add(WorkoutExercise(workout_id=workout.id, exercise_id=exercise_id))
    session.add(workout)
    session.commit()
    session.refresh(workout)
    return _admin_workout_data(session, workout)


@router.delete("/admin/workouts/{workout_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    _require_admin(current_user)
    workout = session.get(Workout, workout_id)
    if workout is None:
        raise HTTPException(status_code=404, detail="Workout not found")
    delete_workout(session, workout)


@router.get("/admin/exercises")
def admin_exercises(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[Exercise]:
    _require_admin(current_user)
    return list(session.exec(
        select(Exercise).order_by(Exercise.name)
    ).all())


@router.post("/admin/exercises", status_code=status.HTTP_201_CREATED)
def admin_create_exercise(
    payload: ExerciseCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Exercise:
    _require_admin(current_user)
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="Exercise name is required")
    exercise = Exercise(
        name=payload.name.strip(),
        description=payload.description,
        muscle_group=payload.muscle_group,
        equipment=payload.equipment,
        created_by_id=current_user.id,
        is_official=True,
    )
    session.add(exercise)
    session.commit()
    session.refresh(exercise)
    return exercise


@router.patch("/admin/exercises/{exercise_id}")
def admin_update_exercise(
    exercise_id: UUID,
    payload: ExerciseCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Exercise:
    _require_admin(current_user)
    exercise = session.get(Exercise, exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="Exercise name is required")
    exercise.name = payload.name.strip()
    exercise.description = payload.description
    exercise.muscle_group = payload.muscle_group
    exercise.equipment = payload.equipment
    session.add(exercise)
    session.commit()
    session.refresh(exercise)
    return exercise


@router.delete("/admin/exercises/{exercise_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_exercise(
    exercise_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    _require_admin(current_user)
    exercise = session.get(Exercise, exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    session.exec(delete(WorkoutSessionLog).where(WorkoutSessionLog.exercise_id == exercise_id))
    session.exec(delete(WorkoutExercise).where(WorkoutExercise.exercise_id == exercise_id))
    session.exec(delete(ExercisePreference).where(ExercisePreference.exercise_id == exercise_id))
    session.delete(exercise)
    session.commit()


@router.post("/admin/users/{user_id}/ban")
def admin_ban_user(
    user_id: UUID,
    payload: AdminBanUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    banned = payload.banned
    if banned and user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot ban your own account")
    reason = payload.reason.strip() if payload.reason else ""
    if banned and not reason:
        raise HTTPException(status_code=422, detail="A reason is required to ban a user")
    user.is_banned = banned
    user.ban_reason = reason if banned else None
    session.add(user)
    session.commit()
    if banned:
        revoke_all_refresh_tokens(session, user.id)
    return {
        "user_id": str(user_id),
        "is_banned": banned,
        "ban_reason": user.ban_reason,
    }


@router.post("/admin/exercises/{exercise_id}/official")
def promote_exercise(
    exercise_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    exercise = session.get(Exercise, exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    exercise.is_official = True
    exercise.is_flagged = False
    session.add(exercise)
    session.commit()
    return {"id": str(exercise.id), "is_official": True}


@router.post("/admin/workouts/{workout_id}/official")
def promote_workout(
    workout_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    _require_admin(current_user)
    workout = session.get(Workout, workout_id)
    if workout is None:
        raise HTTPException(status_code=404, detail="Workout not found")
    workout.is_official = True
    workout.is_published = True
    workout.is_flagged = False
    if workout.share_code is None:
        code = workout_share_code(workout.id, workout.name)
        collision = session.exec(
            select(Workout.id).where(
                Workout.share_code == code,
                Workout.id != workout.id,
            )
        ).first()
        if collision is not None:
            raise HTTPException(status_code=409, detail="Workout share code collision")
        workout.share_code = code
    if workout.published_at is None:
        workout.published_at = datetime.now(timezone.utc)
    session.add(workout)
    session.commit()
    return {"id": str(workout.id), "is_official": True}


@router.post("/follow/{user_id}", status_code=status.HTTP_201_CREATED)
def follow_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    if user_id == current_user.id:
        raise HTTPException(status_code=422, detail="You cannot follow yourself")
    if session.get(User, user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    existing = session.exec(
        select(UserFollow).where(
            UserFollow.follower_id == current_user.id,
            UserFollow.followed_id == user_id,
        )
    ).first()
    if existing is None:
        session.add(UserFollow(follower_id=current_user.id, followed_id=user_id))
        session.commit()
    return {"followed": True}


@router.delete("/follow/{user_id}")
def unfollow_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    link = session.exec(
        select(UserFollow).where(
            UserFollow.follower_id == current_user.id,
            UserFollow.followed_id == user_id,
        )
    ).first()
    if link:
        session.delete(link)
        session.commit()
    return {"followed": False}


@router.post("/workouts/{workout_id}/rate")
def rate_workout(
    workout_id: UUID,
    payload: dict,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    rating = payload.get("rating")
    if isinstance(rating, bool) or not isinstance(rating, int) or rating < 1 or rating > 5:
        raise HTTPException(status_code=422, detail="Rating must be between 1 and 5")
    workout = session.get(Workout, workout_id)
    if workout is None or (not workout.is_published and not workout.is_official):
        raise HTTPException(status_code=404, detail="Workout not found")
    existing = session.exec(
        select(WorkoutRating).where(
            WorkoutRating.user_id == current_user.id,
            WorkoutRating.workout_id == workout_id,
        )
    ).first()
    if existing:
        existing.rating = rating
        session.add(existing)
    else:
        session.add(WorkoutRating(user_id=current_user.id, workout_id=workout_id, rating=rating))
    session.commit()
    rows = session.exec(select(WorkoutRating.rating).where(WorkoutRating.workout_id == workout_id)).all()
    average = sum(rows) / len(rows) if rows else 0
    return {"rating": rating, "average": average, "count": len(rows)}


@router.post("/report")
def report_content(
    payload: dict,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    content_type = payload.get("content_type")
    content_id = payload.get("content_id")
    reason = str(payload.get("reason", "")).strip()
    if content_type not in {"exercise", "workout", "user"} or not isinstance(content_id, str) or not reason:
        raise HTTPException(status_code=422, detail="content_type, content_id, and reason are required")
    try:
        content_uuid = UUID(content_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid content_id") from None

    if content_type == "exercise":
        item = get_visible_exercise(session, content_uuid, current_user.id)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exercise not found")
        if item.is_official:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Official exercises cannot be reported",
            )
        item.is_flagged = True
        session.add(item)
    elif content_type == "workout":
        item = session.get(Workout, content_uuid)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")
        membership = session.exec(
            select(UserWorkout).where(
                UserWorkout.workout_id == content_uuid,
                UserWorkout.user_id == current_user.id,
            )
        ).first()
        if item.created_by_id == current_user.id or (membership is not None and membership.owner):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot report your own workout",
            )
        if not item.is_published and not item.is_official and membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workout not found")
        if item.is_official:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Official workouts cannot be reported",
            )
        item.is_flagged = True
        session.add(item)
    elif content_type == "user":
        if content_uuid == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot report your own account",
            )
        target_user = session.get(User, content_uuid)
        if target_user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    report = ContentReport(
        reporter_id=current_user.id,
        content_type=content_type,
        content_id=content_uuid,
        reason=reason,
    )
    session.add(report)
    session.commit()
    session.refresh(report)
    return {"id": str(report.id), "resolved": False}


@router.put("/exercises/{exercise_id}/availability")
def set_exercise_availability(
    exercise_id: UUID,
    payload: dict,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    if get_visible_exercise(session, exercise_id, current_user.id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    is_available = payload.get("is_available")
    if not isinstance(is_available, bool):
        raise HTTPException(status_code=422, detail="is_available must be a boolean")
    preference = session.exec(
        select(ExercisePreference).where(
            ExercisePreference.user_id == current_user.id,
            ExercisePreference.exercise_id == exercise_id,
        )
    ).first()
    if preference:
        preference.is_available = is_available
        session.add(preference)
    else:
        session.add(ExercisePreference(
            user_id=current_user.id,
            exercise_id=exercise_id,
            is_available=is_available,
        ))
    session.commit()
    return {"exercise_id": str(exercise_id), "is_available": is_available}
