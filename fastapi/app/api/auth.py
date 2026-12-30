from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import ValidationError

from app.api.dependencies import Database, get_config
from app.core.config import Settings
from app.core.security import create_access_token, unauthorized
from app.schemas.auth import Credentials, TokenResponse, UserResponse
from app.schemas.common import VALIDATION_ERROR, ErrorResponse
from app.services.auth import UsernameTakenError, authenticate, register_user

router = APIRouter(prefix="/auth", tags=["Авторизация"])


@router.post(
    "/register",
    summary="Зарегистрировать пользователя",
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "Логин уже занят"},
        422: VALIDATION_ERROR,
    },
)
def register(credentials: Credentials, session: Database) -> UserResponse:
    """Создаёт учётную запись с доступом к собственной истории прогнозов."""
    try:
        user = register_user(session, credentials)
    except UsernameTakenError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Логин уже занят") from exc
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    summary="Получить токен доступа",
    responses={
        401: {"model": ErrorResponse, "description": "Неверный логин или пароль"},
        422: VALIDATION_ERROR,
    },
)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Database,
    settings: Annotated[Settings, Depends(get_config)],
) -> TokenResponse:
    """Передайте username и password в форме OAuth2. Для входа в Swagger UI нажмите Authorize."""
    try:
        credentials = Credentials.model_validate(form, from_attributes=True)
    except ValidationError as exc:
        raise unauthorized("Неверный логин или пароль") from exc
    user = authenticate(session, credentials)
    if user is None:
        raise unauthorized("Неверный логин или пароль")
    return TokenResponse(access_token=create_access_token(user.username, settings))
