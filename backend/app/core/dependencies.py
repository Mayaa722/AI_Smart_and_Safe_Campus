"""Checks used by every protected route.

Usage in a route:
    user = Depends(require(Website.CAMPUS, Role.PROFESSOR))
"""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import service
from app.core.models import AuthSession, Role, User, Website
from app.database import get_db

_bearer = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    """Who is calling: the user, their role and the website they signed in on."""
    user: User
    role: Role
    website: Website
    session: AuthSession


def current_auth(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> AuthContext:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        session = service.check_session(db, credentials.credentials)
    except service.SessionInvalid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please sign in again.",
                            headers={"WWW-Authenticate": "Bearer"})
    return AuthContext(user=session.user, role=Role(session.role),
                       website=Website(session.website), session=session)


def require(website: Website, *roles: Role):
    """Allows the request only from a session of this website, and (if roles are
    given) only for those roles. A Website 1 session is refused on Website 2 routes."""

    def check(auth: AuthContext = Depends(current_auth)) -> AuthContext:
        if auth.website != website:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed on this website")
        if roles and auth.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")
        return auth

    return check
