from secrets import token_urlsafe

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.repositories import get_user
from app.services.auth import ensure_admin


def test_registration_and_login(
    client: TestClient, settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    credentials = {"username": "new-analyst", "password": token_urlsafe(16)}
    response = client.post("/auth/register", json=credentials)
    assert response.status_code == 201
    assert set(response.json()) == {"id", "username", "is_admin"}
    assert response.json()["is_admin"] is False
    assert client.post("/auth/register", json=credentials).status_code == 400
    with session_factory() as session:
        user = get_user(session, credentials["username"])
        assert user is not None and user.password_hash.startswith("$argon2id$")

    login = client.post("/auth/login", data=credentials)
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    token = login.json()["access_token"]
    claims = jwt.decode(token, settings.jwt_secret.get_secret_value(), algorithms=["HS256"])
    assert claims["sub"] == credentials["username"]
    assert claims["exp"] - claims["iat"] == settings.access_token_expire_minutes * 60
    assert client.get("/history", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    credentials["password"] = token_urlsafe(16)
    failed = client.post("/auth/login", data=credentials)
    assert failed.status_code == 401
    assert failed.headers["www-authenticate"] == "Bearer"


def test_registration_rejects_short_password_and_admin_role(client: TestClient) -> None:
    invalid = {"username": "reader", "password": "short"}
    assert client.post("/auth/register", json=invalid).status_code == 422
    escalation = {"username": "reader", "password": token_urlsafe(16), "is_admin": True}
    assert client.post("/auth/register", json=escalation).status_code == 422


@pytest.mark.parametrize("authorization", [None, "Basic invalid", "Bearer invalid"])
def test_missing_or_invalid_token(client: TestClient, authorization: str | None) -> None:
    headers = {"Authorization": authorization} if authorization else {}
    response = client.delete("/history", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_token(client: TestClient, settings: Settings) -> None:
    expired = jwt.encode(
        {"sub": settings.admin_username, "exp": 1},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    assert client.get("/history", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_only_admin_can_clear_history(client: TestClient, user_headers: dict[str, str]) -> None:
    assert client.delete("/history", headers=user_headers).status_code == 403


def test_admin_bootstrap_keeps_roles(
    client: TestClient, settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    credentials = {"username": "another-user", "password": token_urlsafe(16)}
    assert client.post("/auth/register", json=credentials).status_code == 201
    with session_factory() as session:
        ensure_admin(session, settings)
        conflict = settings.model_copy(update={"admin_username": credentials["username"]})
        with pytest.raises(RuntimeError, match="Логин администратора занят"):
            ensure_admin(session, conflict)
        user = get_user(session, credentials["username"])
        assert user is not None and not user.is_admin
