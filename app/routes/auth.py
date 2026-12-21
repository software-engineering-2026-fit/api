import os
import re
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.auth.lockout import (
    AccountLockedError,
    account_locked_http_exception,
    ensure_not_locked,
    register_failed_attempt,
    register_successful_attempt,
)
from app.auth.rate_limit import rate_limit
from app.auth.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    get_current_user,
    verify_password,
)
from app.db.database import get_session
from app.models import (
    RefreshTokenRequest,
    User,
    UserCreate,
    UserPasswordChange,
    UserRead,
)
from app.services.token_service import (
    REFRESH_TOKEN_EXPIRE_DAYS,
    create_refresh_token,
    revoke_all_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_token,
)
from app.services.user_service import (
    authenticate_user,
    create_user,
    delete_user_account,
    update_user_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "refresh_token"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_secure_cookie(request: Request) -> bool:
    env_flag = os.getenv("COOKIE_SECURE", "").strip().lower()
    if env_flag in {"1", "true", "yes"}:
        return True
    if env_flag in {"0", "false", "no"}:
        return False
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded_proto == "https"


def _set_refresh_cookie(response: Response, request: Request, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=_is_secure_cookie(request),
        samesite="lax",
        path="/auth",
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _clear_refresh_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        httponly=True,
        secure=_is_secure_cookie(request),
        samesite="lax",
        path="/auth",
    )


def _is_duplicate_email_error(error: IntegrityError) -> bool:
    constraint_name = getattr(
        getattr(error.orig, "diag", None), "constraint_name", None
    )
    if constraint_name == "users_email_key":
        return True
    return "UNIQUE constraint failed: users.email" in str(error.orig)


def _issue_tokens(
    session: Session, user_id, response: Response, request: Request
) -> dict[str, str | int]:
    refresh_token = create_refresh_token(session, user_id)
    _set_refresh_cookie(response, request, refresh_token)
    return {
        "access_token": create_access_token(user_id),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", max_requests=5, window_seconds=60))],
)
def register(
    user: UserCreate,
    session: Annotated[Session, Depends(get_session)],
) -> User:
    normalized_email = user.email.strip().lower()
    normalized_name = user.name.strip()
    if not _EMAIL_RE.fullmatch(normalized_email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid email address is required",
        )
    if not normalized_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Name is required",
        )
    if len(user.password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must be at least 8 characters",
        )

    normalized_user = UserCreate(
        email=normalized_email,
        name=normalized_name,
        password=user.password,
    )
    try:
        return create_user(session, normalized_user)
    except IntegrityError as error:
        session.rollback()
        if _is_duplicate_email_error(error):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists",
            ) from None
        raise


@router.post(
    "/token",
    dependencies=[Depends(rate_limit("auth_login", max_requests=10, window_seconds=60))],
)
def login_for_access_token(
    request: Request,
    response: Response,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str | int]:
    try:
        user = authenticate_user(session, form_data.username, form_data.password)
    except AccountLockedError as error:
        raise account_locked_http_exception(error.retry_after_seconds) from None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.is_banned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been banned",
        )
    return _issue_tokens(session, user.id, response, request)


@router.post(
    "/refresh",
    dependencies=[Depends(rate_limit("auth_refresh", max_requests=30, window_seconds=60))],
)
def refresh_access_token(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    payload: Annotated[RefreshTokenRequest | None, Body()] = None,
) -> dict[str, str | int]:
    raw_token = (
        payload.refresh_token
        if payload is not None and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if not raw_token:
        _clear_refresh_cookie(response, request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rotated = rotate_refresh_token(session, raw_token)
    if rotated is None:
        _clear_refresh_cookie(response, request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user, refresh_token = rotated
    _set_refresh_cookie(response, request, refresh_token)
    return {
        "access_token": create_access_token(user.id),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    payload: Annotated[RefreshTokenRequest | None, Body()] = None,
) -> None:
    raw_token = (
        payload.refresh_token
        if payload is not None and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if raw_token:
        revoke_refresh_token(session, raw_token)
    _clear_refresh_cookie(response, request)


@router.get("/me", response_model=UserRead)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    return current_user


@router.put("/password")
def change_password(
    request: Request,
    response: Response,
    payload: UserPasswordChange,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str | int | bool]:
    db_user = session.get(User, current_user.id)
    target = db_user if db_user is not None else current_user
    try:
        ensure_not_locked(target)
    except AccountLockedError as error:
        raise account_locked_http_exception(error.retry_after_seconds) from None
    if not verify_password(payload.current_password, target.hashed_password):
        register_failed_attempt(target)
        session.add(target)
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if register_successful_attempt(target):
        session.add(target)
        session.commit()
    if len(payload.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must be at least 8 characters",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must be different from the current password",
        )
    update_user_password(session, current_user, payload.new_password)
    revoke_all_refresh_tokens(session, current_user.id)
    tokens = _issue_tokens(session, current_user.id, response, request)
    return {"changed": True, **tokens}


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_current_user(
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    delete_user_account(session, current_user)
    _clear_refresh_cookie(response, request)
