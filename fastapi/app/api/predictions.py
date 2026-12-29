from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import Database, Model
from app.core.security import get_current_user, get_optional_user, require_admin
from app.db.models import User
from app.repositories import clear_history
from app.schemas.common import VALIDATION_ERROR, ErrorResponse, Page
from app.schemas.predictions import (
    DeletedResponse,
    FixtureKey,
    FixtureResponse,
    PredictionResponse,
    Season,
)
from app.services.predictions import get_history, list_fixtures, predict_and_save

router = APIRouter()
Offset = Annotated[int, Query(ge=0, le=2_147_483_647, description="Сколько записей пропустить")]
UNAUTHORIZED = {"model": ErrorResponse, "description": "JWT отсутствует или недействителен"}


@router.get(
    "/fixtures",
    tags=["Прогнозы"],
    summary="Выбрать матч из календаря АПЛ",
    responses={422: VALIDATION_ERROR},
)
def fixtures(
    predictor: Model,
    season: Annotated[Season | None, Query(description="Сезон, например 2024-25")] = None,
    team: Annotated[str | None, Query(min_length=1, max_length=80, examples=["West Ham"])] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Offset = 0,
) -> Page[FixtureResponse]:
    """Поиск по части названия клуба без учёта регистра. Порядок по времени начала матча."""
    return list_fixtures(predictor, season, team, limit, offset)


@router.post(
    "/forward",
    tags=["Прогнозы"],
    summary="Спрогнозировать стартовые составы обеих команд",
    responses={
        401: {"model": ErrorResponse, "description": "Передан недействительный JWT"},
        404: {"model": ErrorResponse, "description": "Матч не найден"},
        422: VALIDATION_ERROR,
    },
    openapi_extra={"security": [{}]},
)
def forward(
    key: FixtureKey,
    session: Database,
    predictor: Model,
    user: Annotated[User | None, Depends(get_optional_user)],
) -> PredictionResponse:
    """Выберите season и fixture_id из GET /fixtures.

    Модель оценивает кандидатов за сутки до игры. В каждой команде выбираются
    один вратарь и десять полевых. Для добавления прогноза в личную историю
    войдите через Authorize. Анонимные прогнозы видны только администратору.
    """
    result = predict_and_save(session, predictor, key, user.id if user else None)
    if result is None:
        raise HTTPException(404, "Матч не найден. Проверьте сезон и номер в /fixtures.")
    return result


@router.get(
    "/history",
    tags=["История"],
    summary="Посмотреть сохранённые прогнозы",
    responses={401: UNAUTHORIZED, 422: VALIDATION_ERROR},
)
def history(
    session: Database,
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    offset: Offset = 0,
) -> Page[PredictionResponse]:
    """От новых к старым. Пользователь видит свои записи, администратор видит все."""
    return get_history(session, None if user.is_admin else user.id, limit, offset)


@router.delete(
    "/history",
    tags=["История"],
    summary="Удалить все прогнозы и оценки игроков",
    dependencies=[Depends(require_admin)],
    responses={
        401: UNAUTHORIZED,
        403: {"model": ErrorResponse, "description": "Требуются права администратора"},
    },
)
def delete_history(session: Database) -> DeletedResponse:
    """Только для администратора. Удаляет историю всех пользователей. Статистика сохраняется."""
    return DeletedResponse(deleted=clear_history(session))
