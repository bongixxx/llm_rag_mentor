"""Фабрика FastAPI-приложения центрального сервера."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import Settings, load_settings
from .database import create_engine_for, init_db, make_session_factory
from .deps import get_db
from .errors import format_validation_errors
from .routers import auth, courses, feedback, quiz


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    cfg.storage_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine_for(cfg.database_url)
    init_db(engine, cfg)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        engine.dispose()

    application = FastAPI(
        title="ИИ-наставник — сервер API",
        version="0.2.0",
        lifespan=lifespan,
    )
    application.state.settings = cfg
    application.state.engine = engine
    application.state.session_factory = session_factory

    origins = cfg.cors_origin_list
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=(origins != ["*"]),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(RequestValidationError)
    async def _validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"detail": format_validation_errors(list(exc.errors()))},
        )

    @application.get("/api/health", tags=["system"])
    def health(db: Session = Depends(get_db)):
        db.execute(text("SELECT 1"))
        return {"status": "ok", "db": "ok"}

    application.include_router(auth.router)
    application.include_router(courses.router)
    application.include_router(quiz.router)
    application.include_router(feedback.router)
    return application


app = create_app()
