import logging
from typing import Generator
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from backend.db.session import get_db
from backend.models.user import User
from backend.core.exceptions import AuthenticationError
from backend.core.prompt_library.loader import PackRegistry

logger = logging.getLogger(__name__)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)

_CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail={"code": "INVALID_CREDENTIALS", "message": "Could not validate credentials"},
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise _CREDENTIALS_EXCEPTION
    from backend.services.auth_service import decode_token
    try:
        payload = decode_token(token)
    except AuthenticationError:
        raise _CREDENTIALS_EXCEPTION

    if payload.get("type") == "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN_TYPE", "message": "Cannot use refresh token as access token"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise _CREDENTIALS_EXCEPTION

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise _CREDENTIALS_EXCEPTION

    return user


def get_pack_registry(request: Request) -> PackRegistry:
    return request.app.state.pack_registry


def get_redis(request: Request):
    return getattr(request.app.state, "redis", None)
