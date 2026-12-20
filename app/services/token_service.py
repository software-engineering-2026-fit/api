import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import update
from sqlmodel import Session, select

from app.models import RefreshToken, User

REFRESH_TOKEN_EXPIRE_DAYS = int(
    os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30")
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_refresh_token(session: Session, user_id: UUID) -> str:
    raw_token = secrets.token_urlsafe(48)
    now = _utcnow()
    session.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_refresh_token(raw_token),
            expires_at=now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
            created_at=now,
        )
    )
    session.commit()
    return raw_token


def revoke_refresh_token(session: Session, raw_token: str) -> bool:
    record = session.exec(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(raw_token)
        )
    ).first()
    if record is None or record.revoked_at is not None:
        return False
    record.revoked_at = _utcnow()
    session.add(record)
    session.commit()
    return True


def revoke_all_refresh_tokens(session: Session, user_id: UUID) -> None:
    session.exec(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=_utcnow())
    )
    session.commit()


def rotate_refresh_token(
    session: Session, raw_token: str
) -> tuple[User, str] | None:
    record = session.exec(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(raw_token)
        )
    ).first()
    if record is None or record.revoked_at is not None:
        return None
    now = _utcnow()
    if _as_utc(record.expires_at) <= now:
        return None

    result = session.exec(
        update(RefreshToken)
        .where(
            RefreshToken.id == record.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    if result.rowcount != 1:
        session.rollback()
        return None

    user = session.get(User, record.user_id)
    if user is None or user.is_banned:
        if user is not None:
            session.exec(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == user.id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        session.commit()
        return None

    new_raw_token = secrets.token_urlsafe(48)
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(new_raw_token),
            expires_at=now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
            created_at=now,
        )
    )
    session.commit()
    return user, new_raw_token
