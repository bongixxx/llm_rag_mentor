"""Авторизация, регистрация студентов и управление пользователями."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import create_access_token, hash_password, verify_password
from ..config import Settings
from ..deps import get_current_user, get_db, get_settings, require_teacher
from ..groups import GROUP_ERROR_MESSAGE, is_valid_group, normalize_group
from ..models import User
from ..schemas import (
    AdminCreateUserRequest,
    GroupStatOut,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    username = body.username.strip()
    if body.role == "teacher":
        if not settings.teacher_invite_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Регистрация преподавателей отключена на сервере. "
                    "Попросите администратора задать TEACHER_INVITE_CODE или создать вам аккаунт."
                ),
            )
        given_teacher = (body.teacher_code or "").strip()
        if not hmac.compare_digest(given_teacher, settings.teacher_invite_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Неверный код преподавателя.",
            )
    elif settings.invite_code:
        given = (body.invite_code or "").strip()
        if not hmac.compare_digest(given, settings.invite_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Неверный код приглашения.",
            )
    if db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Пользователь с таким логином уже существует.",
        )
    full_name = body.full_name.strip()
    if not full_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Укажите имя и фамилию.",
        )
    if body.role == "student":
        group = normalize_group(body.academic_group)
        if not is_valid_group(group):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=GROUP_ERROR_MESSAGE,
            )
    else:
        group = ""
    user = User(
        username=username,
        full_name=full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        academic_group=group,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.role, settings.jwt_secret, settings.jwt_expire_hours)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    username = body.username.strip()
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль.",
        )
    token = create_access_token(user.id, user.role, settings.jwt_secret, settings.jwt_expire_hours)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: AdminCreateUserRequest,
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    username = body.username.strip()
    if db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Пользователь с таким логином уже существует.",
        )
    group = normalize_group(body.academic_group)
    if body.role == "student" and group and not is_valid_group(group):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=GROUP_ERROR_MESSAGE,
        )
    if body.role != "student":
        group = ""
    user = User(
        username=username,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        academic_group=group,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/users", response_model=list[UserOut])
def list_users(
    role: str | None = Query(default=None),
    q: str | None = Query(default=None),
    group: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role.strip())
    if group:
        stmt = stmt.where(User.academic_group == normalize_group(group))
    users = db.scalars(stmt).all()
    if q and q.strip():
        needle = q.strip().casefold()
        users = [
            u for u in users
            if needle in f"{u.username} {u.full_name} {u.academic_group}".casefold()
        ]
    users.sort(key=lambda u: (u.academic_group.casefold(), u.full_name.casefold(), u.username.casefold()))
    return [UserOut.model_validate(u) for u in users[:limit]]


@router.get("/groups", response_model=list[GroupStatOut])
def list_groups(
    db: Session = Depends(get_db),
    _teacher: User = Depends(require_teacher),
):
    rows = db.execute(
        select(User.academic_group, func.count(User.id))
        .where(User.role == "student", User.academic_group != "")
        .group_by(User.academic_group)
        .order_by(User.academic_group.asc())
    ).all()
    return [GroupStatOut(group=g, students_count=int(cnt)) for g, cnt in rows]
