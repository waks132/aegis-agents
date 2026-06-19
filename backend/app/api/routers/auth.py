from __future__ import annotations

import re
from dataclasses import asdict

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_redis
from app.core.db import get_db
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.token_revocation import TokenRevocationService

router = APIRouter(prefix="/auth", tags=["auth"])

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", value.lower()).strip("-") or "workspace"


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> User:
    audit = AuditService(db)
    service = AuthService(db, audit=audit)
    user = await service.register(
        email=payload.email, password=payload.password, full_name=payload.full_name
    )

    # Provision a personal workspace + owner membership so the user can act immediately.
    base_slug = _slugify(payload.full_name)
    workspace = Workspace(name=f"{payload.full_name}'s Workspace", slug=f"{base_slug}-{user.id.hex[:8]}")
    db.add(workspace)
    await db.flush()
    db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    await db.flush()
    return user


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    service = AuthService(db, audit=AuditService(db))
    tokens = await service.login(email=payload.email, password=payload.password)
    return TokenResponse(**asdict(tokens))


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest, db: AsyncSession = Depends(get_db), redis=Depends(get_redis)
) -> TokenResponse:
    service = AuthService(db, audit=AuditService(db))
    revocations = TokenRevocationService(redis)
    tokens = await service.refresh(refresh_token=payload.refresh_token, revocations=revocations)
    return TokenResponse(**asdict(tokens))


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
