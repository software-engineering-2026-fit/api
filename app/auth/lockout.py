"""Per-account login lockout after repeated wrong passwords.

State lives on the ``users`` row (``failed_login_attempts`` / ``locked_until``)
so it survives restarts and is shared between replicas.
"""

import math
import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status

from app.models import User

DEFAULT_LOGIN_MAX_ATTEMPTS = 5
DEFAULT_LOGIN_LOCKOUT_SECONDS = 120


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def login_max_attempts() -> int:
    return _env_int("LOGIN_MAX_ATTEMPTS", DEFAULT_LOGIN_MAX_ATTEMPTS)


def login_lockout_seconds() -> int:
    return _env_int("LOGIN_LOCKOUT_SECONDS", DEFAULT_LOGIN_LOCKOUT_SECONDS)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware_utc(value: datetime) -> datetime:
    # SQLite returns naive datetimes even for timezone-aware columns.
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class AccountLockedError(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"Account locked for {retry_after_seconds} seconds")
        self.retry_after_seconds = retry_after_seconds


def lock_remaining_seconds(user: User) -> int:
    """Seconds until the account unlocks (0 if not locked)."""
    if user.locked_until is None:
        return 0
    remaining = (_as_aware_utc(user.locked_until) - _utcnow()).total_seconds()
    return max(0, math.ceil(remaining))


def ensure_not_locked(user: User) -> None:
    remaining = lock_remaining_seconds(user)
    if remaining > 0:
        raise AccountLockedError(remaining)


def register_failed_attempt(user: User) -> int:
    """Record a wrong password. Returns lock seconds if this locked the account."""
    if user.locked_until is not None and lock_remaining_seconds(user) == 0:
        user.locked_until = None
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= login_max_attempts():
        seconds = login_lockout_seconds()
        user.locked_until = _utcnow() + timedelta(seconds=seconds)
        user.failed_login_attempts = 0
        return seconds
    return 0


def register_successful_attempt(user: User) -> bool:
    """Reset lockout state. Returns True if anything changed."""
    changed = bool(user.failed_login_attempts) or user.locked_until is not None
    user.failed_login_attempts = 0
    user.locked_until = None
    return changed


def account_locked_http_exception(retry_after_seconds: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "Too many failed login attempts. "
            f"Try again in {retry_after_seconds} seconds."
        ),
        headers={"Retry-After": str(retry_after_seconds)},
    )
