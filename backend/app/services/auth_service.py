from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.services.token_revocation import TokenRevocationService

AUTH_FAIL_MSG = "Invalid credentials"
REGISTER_FAIL_MSG = "Registration could not be completed"
# Pre-computed bcrypt hash of a random value: lets login do constant work even when
# the user does not exist, defeating account-enumeration timing attacks.
DUMMY_BCRYPT_HASH = "$2b$12$KbQiNfJ9U0Qy8mK5Q2mM8eW3L7iGm0B9O6KQm2q8aLx4d5q1nJt7a"
MAX_PASSWORD_BYTES = 1024


def _as_utc(dt: datetime) -> datetime:
    """Treat naive datetimes (e.g. read back from SQLite) as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class AuditPort(Protocol):
    async def record(self, *, action: str, metadata: dict) -> None: ...


@dataclass(slots=True)
class AuthTokens:
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


class AuthService:
    def __init__(self, db: AsyncSession, audit: AuditPort | None = None):
        self.db = db
        self.audit = audit

    async def register(self, *, email: str, password: str, full_name: str) -> User:
        self._validate_password_size(password)
        normalized_email = email.strip().lower()
        existing = await self.db.scalar(select(User).where(User.email == normalized_email))
        if existing:
            await self._audit("auth.register_failed", {"reason": "duplicate_email"})
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=REGISTER_FAIL_MSG)

        user = User(
            email=normalized_email,
            hashed_password=hash_password(password),
            full_name=full_name.strip(),
            is_active=True,
        )
        self.db.add(user)
        await self.db.flush()
        await self._audit("auth.register_succeeded", {"user_id": str(user.id)})
        return user

    async def login(self, *, email: str, password: str) -> AuthTokens:
        self._validate_password_size(password)
        normalized_email = email.strip().lower()
        user = await self.db.scalar(select(User).where(User.email == normalized_email))

        hashed = user.hashed_password if user and user.hashed_password else DUMMY_BCRYPT_HASH
        password_ok = verify_password(password, hashed)

        if user and user.locked_until and _as_utc(user.locked_until) > datetime.now(UTC):
            await self._audit("auth.login_failed", {"reason": "locked", "email": normalized_email})
            await self.db.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=AUTH_FAIL_MSG)

        if not user or not password_ok or not user.is_active:
            if user:
                await self.db.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(
                        failed_login_attempts=User.failed_login_attempts + 1,
                        locked_until=self._next_lockout_expr(user.failed_login_attempts + 1),
                    )
                )
            await self._audit(
                "auth.login_failed", {"reason": "invalid_credentials", "email": normalized_email}
            )
            # Persist the failed-attempt counter / lockout even though we raise:
            # the request-scoped session would otherwise roll back on the exception.
            await self.db.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=AUTH_FAIL_MSG)

        await self.db.execute(
            update(User)
            .where(User.id == user.id)
            .values(failed_login_attempts=0, locked_until=None, last_login_at=datetime.now(UTC))
        )
        await self.db.flush()

        tokens = AuthTokens(
            access_token=create_access_token(str(user.id)),
            refresh_token=create_refresh_token(str(user.id)),
        )
        await self._audit("auth.login_succeeded", {"user_id": str(user.id)})
        return tokens

    async def refresh(self, *, refresh_token: str, revocations: TokenRevocationService) -> AuthTokens:
        payload = decode_token(refresh_token, expected_type="refresh")
        jti = payload.get("jti")
        if not jti or await revocations.is_revoked(jti):
            await self._audit("auth.refresh_failed", {"reason": "revoked_or_missing_jti"})
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=AUTH_FAIL_MSG)

        user = await self.db.get(User, payload["sub"])
        if not user or not user.is_active:
            await self._audit("auth.refresh_failed", {"reason": "inactive_user"})
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=AUTH_FAIL_MSG)

        # Rotate: the presented refresh token is revoked so it cannot be replayed.
        await revocations.revoke(jti=jti, ttl_seconds=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400)

        tokens = AuthTokens(
            access_token=create_access_token(str(user.id)),
            refresh_token=create_refresh_token(str(user.id)),
        )
        await self._audit("auth.refresh_succeeded", {"user_id": str(user.id)})
        return tokens

    def _validate_password_size(self, password: str) -> None:
        if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Password too long")

    def _next_lockout_expr(self, next_fail_count: int):
        if next_fail_count >= settings.MAX_LOGIN_ATTEMPTS:
            return datetime.now(UTC) + timedelta(minutes=settings.LOCKOUT_MINUTES)
        return None

    async def _audit(self, action: str, metadata: dict) -> None:
        if self.audit:
            await self.audit.record(action=action, metadata=metadata)
