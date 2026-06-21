import logging
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from backend.db.session import get_db
from backend.models.user import User
from backend.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    TokenResponse,
    RefreshRequest,
    UserResponse,
)
from backend.services.auth_service import (
    hash_password,
    verify_password,
    generate_api_key,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from backend.core.exceptions import DuplicateResource, AuthenticationError
from backend.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])

_RATE_LIMIT_ATTEMPTS = 10
_RATE_LIMIT_WINDOW = 60  # seconds


def _check_rate_limit(request: Request, key_suffix: str) -> None:
    if settings.APP_ENV == "test":
        return
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return
    client_ip = request.client.host if request.client else "unknown"
    redis_key = f"ratelimit:{key_suffix}:{client_ip}"
    try:
        count = redis.incr(redis_key)
        if count == 1:
            redis.expire(redis_key, _RATE_LIMIT_WINDOW)
        if count > _RATE_LIMIT_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": f"Too many attempts. Try again in {_RATE_LIMIT_WINDOW} seconds.",
                },
                headers={"Retry-After": str(_RATE_LIMIT_WINDOW)},
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Redis rate limit check failed (skipping): %s", exc)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(data: RegisterRequest, db: Session = Depends(get_db)) -> User:
    existing = db.query(User).filter(User.email == data.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_TAKEN", "message": "An account with this email already exists"},
        )
    user = User(
        email=data.email,
        hashed_password=hash_password(data.password),
        api_key=generate_api_key(),
    )
    db.add(user)
    db.flush()
    db.refresh(user)
    logger.info("New user registered: %s", data.email)
    return user


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login and receive JWT tokens",
)
def login(data: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    _check_rate_limit(request, "login")

    user = db.query(User).filter(User.email == data.email, User.is_active == True).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password"},
        )

    token_data = {"sub": str(user.id), "role": user.role}
    return {
        "access_token": create_access_token(token_data),
        "refresh_token": create_refresh_token(token_data),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post(
    "/token/refresh",
    response_model=TokenResponse,
    summary="Exchange a refresh token for a new access token",
)
def refresh_token(data: RefreshRequest, db: Session = Depends(get_db)) -> dict:
    try:
        payload = decode_token(data.refresh_token)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": str(exc)},
        )

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN_TYPE", "message": "Not a refresh token"},
        )

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_NOT_FOUND", "message": "User not found or inactive"},
        )

    token_data = {"sub": str(user.id), "role": user.role}
    return {
        "access_token": create_access_token(token_data),
        "refresh_token": create_refresh_token(token_data),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }
