from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.auth.security import (
    create_access_token,
    get_current_user,
    verify_password,
)
from app.db.database import get_session
from app.models import User, UserCreate, UserPasswordChange, UserRead
from app.services.user_service import (
    authenticate_user,
    create_user,
    delete_user_account,
    update_user_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _is_duplicate_email_error(error: IntegrityError) -> bool:
    constraint_name = getattr(
        getattr(error.orig, "diag", None), "constraint_name", None
    )
    if constraint_name == "users_email_key":
        return True
    return "UNIQUE constraint failed: users.email" in str(error.orig)


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(
    user: UserCreate,
    session: Annotated[Session, Depends(get_session)],
) -> User:
    try:
        return create_user(session, user)
    except IntegrityError as error:
        session.rollback()
        if _is_duplicate_email_error(error):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists",
            ) from None
        raise


@router.post("/token")
def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    user = authenticate_user(session, form_data.username, form_data.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.get("/me", response_model=UserRead)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    return current_user


@router.put("/password")
def change_password(
    payload: UserPasswordChange,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, bool]:
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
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
    return {"changed": True}


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    delete_user_account(session, current_user)
