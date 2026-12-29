from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import Database, Model
from app.ml.features import TRAIN, VALID
from app.ml.inference import FEATURES, MODEL_VERSION
from app.schemas.service import (
    HealthResponse,
    ModelInfo,
    ServiceInfo,
    StatsResponse,
    ValidationMetrics,
)
from app.services.stats import get_stats

router = APIRouter(tags=["Сервис"])
ALGORITHM = "Logistic Regression"


@router.get("/info", summary="Назначение сервиса")
def info(predictor: Model) -> ServiceInfo:
    return ServiceInfo(
        name="Стартовые составы АПЛ",
        description=(
            "Оценка вероятности выхода в основе и выбор 11 игроков каждого клуба "
            "за 24 часа до матча на архивных данных АПЛ."
        ),
        model=ALGORITHM,
        model_version=MODEL_VERSION,
        available_seasons=sorted({m.season for m in predictor.fixtures}),
    )


@router.get(
    "/health",
    summary="Проверить готовность базы и модели",
    responses={503: {"model": HealthResponse, "description": "Сервис не готов"}},
)
def health(session: Database, predictor: Model, response: Response) -> HealthResponse:
    try:
        database_ready = session.scalar(select(1)) == 1
    except SQLAlchemyError:
        database_ready = False
    model_ready = bool(predictor.fixtures)
    ready = database_ready and model_ready
    if not ready:
        response.status_code = 503
    return HealthResponse(
        status="ok" if ready else "unavailable",
        database_ready=database_ready,
        model_ready=model_ready,
    )


@router.get("/models", summary="Получить версию, признаки и метрики модели")
def models(predictor: Model) -> list[ModelInfo]:
    """Показатели на сезоне подбора параметров. Сезон 2025/26 отложен для итоговой проверки."""
    metrics = predictor.metrics
    return [
        ModelInfo(
            version=MODEL_VERSION,
            algorithm=ALGORITHM,
            training_season=TRAIN,
            features=FEATURES,
            regularization_c=1,
            validation=ValidationMetrics(
                season=VALID,
                brier_score=metrics.brier_score,
                hit_at_11=metrics.correct_starters / metrics.total_starters,
                correct_starters=metrics.correct_starters,
                total_starters=metrics.total_starters,
            ),
        )
    ]


@router.get("/stats", summary="Получить число вызовов и время ответа")
def stats(session: Database) -> StatsResponse:
    """Все завершённые вызовы API до текущего запроса. Исключены Swagger и схема OpenAPI."""
    return get_stats(session)
