from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.api.dependencies import Database, get_config
from app.core.config import Settings
from app.db.models import User
from app.repositories import get_user

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="auth/login",
    auto_error=False,
    description="Войдите с логином и паролем. Swagger UI подставит JWT в запросы.",
)


def create_access_token(username: str, settings: Settings) -> str:
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode(
        {"sub": username, "iat": now, "exp": expires},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_optional_user(
    request: Request,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    session: Database,
    settings: Annotated[Settings, Depends(get_config)],
) -> User | None:
    if "authorization" not in request.headers:
        return None
    if not token:
        raise unauthorized("Ожидается заголовок Authorization с токеном Bearer")
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError as exc:
        raise unauthorized("Токен недействителен или просрочен") from exc
    user = get_user(session, payload["sub"])
    if user is None:
        raise unauthorized("Пользователь не найден")
    return user


def get_current_user(user: Annotated[User | None, Depends(get_optional_user)]) -> User:
    if user is None:
        raise unauthorized("Требуется авторизация")
    return user


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Требуются права администратора",
        )
    return user
