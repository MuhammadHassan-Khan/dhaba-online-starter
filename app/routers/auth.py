"""Register, log in, and who am I. (Milestone 4)

Docs: https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import select

from app.database import SessionDep
from app.errors import UsernameTaken
from app.models import User
from app.schemas import Token, UserCreate, UserPublic
from app.security import CurrentUser, authenticate, create_access_token, hash_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, session: SessionDep) -> UserPublic:
    """A new customer. The username is already cleaned by UserCreate."""
    taken = session.exec(select(User).where(User.username == data.username)).first()
    if taken is not None:
        raise UsernameTaken()  # the handler in main.py answers 409

    user = User(
        username=data.username,
        password_hash=hash_password(data.password),  # Argon2, never the password
        role="customer",
    )
    session.add(user)
    session.commit()
    session.refresh(user)  # now user.id is set
    return user  # the return type UserPublic removes the hash


@router.post("/token")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],  # form data, not JSON: OAuth2 says so
    session: SessionDep,
) -> Token:
    """Give me your name and password once, and take a signed token back."""
    user = authenticate(session, form.username, form.password)
    if user is None:
        # The SAME answer for a wrong name and a wrong password: no information for attackers.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.username))


@router.get("/me")
def read_me(user: CurrentUser) -> UserPublic:
    """Who am I? The token decides, never the request body."""
    return user
