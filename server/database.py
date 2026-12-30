"""Инициализация SQLAlchemy (PostgreSQL или SQLite) и начального аккаунта преподавателя."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .auth import hash_password
from .config import Settings


class Base(DeclarativeBase):
    pass


def _ensure_sqlite_dir(url: str) -> None:
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        raw_path = url[len("sqlite:///"):]
        if raw_path:
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def create_engine_for(url: str) -> Engine:
    """Создаёт SQLAlchemy Engine с настройками для SQLite или PostgreSQL."""
    if url.startswith("sqlite"):
        _ensure_sqlite_dir(url)
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys = ON")
            cur.close()

        return engine

    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine, settings: Settings) -> None:
    """Создаёт таблицы и (если преподавателей ещё нет) начального преподавателя из настроек."""
    from . import models  # noqa: F401 — регистрация всех ORM-моделей в Base.metadata

    Base.metadata.create_all(bind=engine)
    insp = inspect(engine)
    user_cols = {c["name"] for c in insp.get_columns("users")}
    course_cols = {c["name"] for c in insp.get_columns("courses")}
    with engine.begin() as conn:
        if "academic_group" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN academic_group VARCHAR(32) NOT NULL DEFAULT ''"))
        if "index_stale" not in course_cols:
            conn.execute(text("ALTER TABLE courses ADD COLUMN index_stale BOOLEAN NOT NULL DEFAULT FALSE"))
    SessionLocal = make_session_factory(engine)
    with SessionLocal() as db:
        has_teacher = db.scalar(
            select(models.User.id).where(models.User.role == "teacher").limit(1)
        )
        if not has_teacher and settings.default_teacher_user and settings.default_teacher_password:
            exists_login = db.scalar(
                select(models.User.id).where(models.User.username == settings.default_teacher_user)
            )
            if not exists_login:
                db.add(models.User(
                    username=settings.default_teacher_user,
                    full_name=settings.default_teacher_name or "Преподаватель",
                    password_hash=hash_password(settings.default_teacher_password),
                    role="teacher",
                    is_active=True,
                ))
                db.commit()
