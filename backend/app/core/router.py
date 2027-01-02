"""Sign in, sign out and "who am I", once per website.

Website 1 (campus): POST /auth/campus/login   Student, Professor, Therapist
Website 2 (safety): POST /auth/safety/login   Security, Clinic
Shared sign-in page: POST /auth/login          everybody; the role decides the website of the session
There is no sign-up route: accounts are created by the seed script.
"""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.core import service
from app.core.dependencies import AuthContext, require
from app.core.models import Website
from app.database import get_db

LOGIN_ERROR = "Invalid email or password"


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    role: str
    theme: str = "light"
    language: str = "en"


class PreferencesIn(BaseModel):
    """One choice for all of Nexora: it follows the account to every website."""
    theme: Literal["light", "dark"] | None = None
    language: Literal["en", "ar"] | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    idle_timeout_minutes: int
    user: UserOut


def _user_out(user) -> UserOut:
    return UserOut(user_id=user.user_id, name=user.name, email=user.email, role=user.role,
                   theme=user.theme or "light", language=user.language or "en")


def _login(body: LoginRequest, request: Request, db: Session, website: Website | None) -> LoginResponse:
    ip = request.client.host if request.client else "unknown"
    try:
        token, user = service.login(db, email=body.email, password=body.password, website=website, ip=ip)
    except service.TooManyAttempts:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Please try again later.")
    except service.LoginFailed:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOGIN_ERROR)
    return LoginResponse(access_token=token, idle_timeout_minutes=settings.session_idle_minutes,
                         user=_user_out(user))


shared_router = APIRouter(prefix="/auth", tags=["auth"])


@shared_router.post("/login", response_model=LoginResponse)
def shared_login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    return _login(body, request, db, website=None)


def make_router(website: Website) -> APIRouter:
    router = APIRouter(prefix=f"/auth/{website.value}", tags=[f"auth ({website.value})"])
    signed_in = require(website)

    @router.post("/login", response_model=LoginResponse)
    def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
        return _login(body, request, db, website)

    @router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(auth: AuthContext = Depends(signed_in), db: Session = Depends(get_db)):
        service.logout(db, auth.session)

    @router.get("/me", response_model=UserOut)
    def me(auth: AuthContext = Depends(signed_in)):
        return _user_out(auth.user)

    @router.put("/preferences", response_model=UserOut)
    def preferences(body: PreferencesIn, auth: AuthContext = Depends(signed_in), db: Session = Depends(get_db)):
        user = db.merge(auth.user)
        if body.theme is not None:
            user.theme = body.theme
        if body.language is not None:
            user.language = body.language
        db.commit()
        return _user_out(user)

    return router


campus_router = make_router(Website.CAMPUS)
safety_router = make_router(Website.SAFETY)
