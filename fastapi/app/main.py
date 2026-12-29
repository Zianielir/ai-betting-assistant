from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.base import RequestResponseEndpoint

from app.api import auth, predictions, service
from app.core.config import Settings, get_settings
from app.db.models import RequestLog
from app.db.session import make_session_factory
from app.ml.inference import Predictor
from app.schemas.common import ValidationIssue, ValidationResponse
from app.services.auth import ensure_admin
from app.services.stats import record_request


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Не возвращаем введённые значения, в частности пароли, в сообщениях об ошибках.
    issues = [ValidationIssue.model_validate(error) for error in exc.errors()]
    return JSONResponse(status_code=422, content=ValidationResponse(detail=issues).model_dump())


async def measure_requests(request: Request, call_next: RequestResponseEndpoint) -> Response:
    start = perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        if route is not None and route.path not in {
            "/docs",
            "/openapi.json",
            "/redoc",
            "/docs/oauth2-redirect",
        }:
            record = RequestLog(
                method=request.method,
                path=route.path,
                status_code=status_code,
                duration_ms=(perf_counter() - start) * 1000,
            )
            await run_in_threadpool(record_request, request.app.state.session_factory, record)


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    predictor: Predictor | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings or get_settings()
        app.state.settings = config
        app.state.predictor = predictor or Predictor.load(config.artifacts_dir)
        factory = session_factory or make_session_factory(config.database_url)
        app.state.session_factory = factory
        try:
            with factory() as session:
                ensure_admin(session, config)
            yield
        finally:
            if session_factory is None:
                factory.kw["bind"].dispose()

    app = FastAPI(
        title="Стартовые составы АПЛ",
        version="1.0.0",
        description=(
            "Выберите матч сезона 2024/25 в **GET /fixtures** и передайте его сезон "
            "и номер в **POST /forward**. Модель использует сведения за сутки до игры.\n\n"
            "Для личной истории зарегистрируйтесь в **POST /auth/register**, затем "
            "нажмите **Authorize** и введите логин и пароль. Очистка истории доступна "
            "только администратору."
        ),
        lifespan=lifespan,
    )
    app.middleware("http")(measure_requests)
    app.exception_handler(RequestValidationError)(validation_error)
    app.include_router(service.router)
    app.include_router(auth.router)
    app.include_router(predictions.router)
    return app


app = create_app()
