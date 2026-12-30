from datetime import datetime, timedelta, timezone
import uuid

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.modules.auth.models import RefreshToken
from app.modules.auth.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.modules.users.models import User, UserAchievement, UserProfile, UserReward
from app.modules.users.service import ensure_default_achievements


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _issue_token_pair(db: Session, user_id: uuid.UUID) -> tuple[TokenResponse, str]:
    jti = str(uuid.uuid4())
    expires_at = utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    db.add(RefreshToken(jti=jti, user_id=user_id, expires_at=expires_at))
    db.commit()
    tokens = TokenResponse(
        access_token=create_access_token(str(user_id)),
        refresh_token=create_refresh_token(str(user_id), jti=jti),
    )
    return tokens, jti


def register_user(db: Session, payload: RegisterRequest) -> tuple[User, TokenResponse]:
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
    )
    user.profile = UserProfile(
        target_role=payload.target_role,
        experience_level=payload.experience_level,
    )
    user.rewards = UserReward(xp=20, level="Beginner", current_streak=1, longest_streak=1)

    db.add(user)
    db.flush()

    achievements = ensure_default_achievements(db)
    welcome = next((a for a in achievements if a.code == "welcome_arena"), None)
    if welcome:
        db.add(UserAchievement(user_id=user.id, achievement_id=welcome.id))

    db.commit()
    db.refresh(user)

    tokens, _ = _issue_token_pair(db, user.id)
    return user, tokens


def authenticate_user(db: Session, payload: LoginRequest) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    tokens, _ = _issue_token_pair(db, user.id)
    return tokens


def refresh_user_tokens(db: Session, refresh_token: str) -> TokenResponse:
    try:
        payload = decode_token(refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from exc

    if payload.get("type") != "refresh" or not payload.get("sub") or not payload.get("jti"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )

    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        ) from exc

    jti = str(payload["jti"])
    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == jti))
    if not stored:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not recognized.",
        )

    # Reuse detection: if a rotated/revoked refresh token is replayed, revoke all user tokens
    if stored.revoked_at is not None:
        logger.warning("Refresh token reuse detected for user %s (jti=%s); revoking active tokens", user_id, jti)
        active_tokens = db.scalars(
            select(RefreshToken).where(
                RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
            )
        ).all()
        now = utcnow()
        for t in active_tokens:
            t.revoked_at = now
            db.add(t)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked or already rotated.",
        )

    user = db.scalar(select(User).where(User.id == user_id))
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )

    # Rotate: revoke current token and issue a fresh pair
    new_jti = str(uuid.uuid4())
    stored.revoked_at = utcnow()
    stored.replaced_by_jti = new_jti
    db.add(stored)
    db.add(
        RefreshToken(
            jti=new_jti,
            user_id=user.id,
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    db.commit()

    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id), jti=new_jti),
    )


def revoke_refresh_token(db: Session, refresh_token: str) -> None:
    """Revoke a refresh token on logout (idempotent)."""
    try:
        payload = decode_token(refresh_token)
    except jwt.PyJWTError:
        return

    jti = payload.get("jti")
    if not jti:
        return
    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == str(jti)))
    if stored and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        db.add(stored)
        db.commit()
