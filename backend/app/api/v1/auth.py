"""Authentication & RBAC endpoints (Part 3)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    VALID_ROLES,
    create_access_token,
    get_current_user_claims,
    hash_password,
    verify_password,
)
from app.database.connection import get_db
from app.models.governance import UserAccount

router = APIRouter(prefix="/auth", tags=["Auth & RBAC"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="citizen", max_length=30)
    department_id: str | None = Field(default=None, max_length=20)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    role: str
    department_id: str | None = None
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    role = payload.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role: {role!r}.")
    # Public registration can only create citizen accounts unless seeded via admin script.
    if role != "citizen":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is restricted to 'citizen' accounts.",
        )
    email = payload.email.strip().lower()
    existing = db.scalar(select(UserAccount).where(UserAccount.email == email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email is already registered.")
    user = UserAccount(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
        department_id=payload.department_id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        subject=str(user.id), role=user.role, department_id=user.department_id
    )
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(UserAccount).where(UserAccount.email == email))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = create_access_token(
        subject=str(user.id), role=user.role, department_id=user.department_id
    )
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.get("/me", response_model=dict)
def me(claims: dict = Depends(get_current_user_claims)) -> dict:
    return {
        "user_id": claims.get("sub"),
        "role": claims.get("role"),
        "department_id": claims.get("department_id"),
    }
